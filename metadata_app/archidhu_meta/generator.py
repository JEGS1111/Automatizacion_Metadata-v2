# -*- coding: utf-8 -*-
"""Orquestador de generación de metadata, QA, SQL y consolidados multi-lote."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from .archidhu import ArchidhuIndex, load_archidhu, person_name_from_archidhu
from .catalog import find_lote, load_catalog
from .config import Settings, load_settings, normalize_index_source
from .dates import parse_date
from .io import ColumnResolver, detect_template_style, read_table, write_with_template
from .models import (
    ArchidhuRecord,
    GenerationRequest,
    GenerationResult,
    GenerationStats,
    LoteInfo,
    ParsedPath,
)
from .pathing import build_ruta_archivo, build_ruta_completa
from .pdfs import PdfRepository, parse_ruta, split_pdf_roots
from .qa import (
    CRC_DIFERENTE,
    CRC_INVALIDO,
    DOCUMENTO_ELIMINADO,
    ESTADO_NO_ESPERADO,
    EXPEDIENTE_ELIMINADO,
    FECHA_DEPURADA,
    FECHA_RELLENADA_OTRO_EXPEDIENTE,
    FOLIO_REPETIDO,
    FUD_DUPLICADO_EN_LOTE,
    FUD_EMPATE,
    FUD_VACIO,
    NO_CRUZA_ARCHIDHU,
    PENDIENTE_EXPORTACION,
    PDF_NO_ENCONTRADO,
    RANGO_INVERTIDO,
    RATIO_FOLIO_PAGINA,
    SECUENCIA_PAGINAS_ROTA,
    SIN_COLUMNA_RUTA,
    SIN_NOMBRE_PERSONA,
    SIN_RUTA_EXPORTADO,
    SUBSERIE_ARCHIDHU_DIFERENTE,
    SUGERENCIA_ARCHIDHU,
    TOTALES_INCOHERENTES,
    QACollector,
)
from .rules import Rules
from .text import (
    as_number,
    clean,
    clean_id,
    file_extension,
    join_nonempty,
    last_number,
    norm,
    short_lote_name,
    to_int,
)


class MetadataGenerator:
    """Genera uno o varios lotes reutilizando catálogo, tablas de entrada, Archidhu y PDFs."""

    def __init__(self, settings: Settings | None = None, log: Callable[[str], None] | None = None):
        self.settings = settings or load_settings()
        self.log = log or (lambda _message: None)
        self._catalog_cache: dict[str, pd.DataFrame] = {}
        self._table_cache: dict[tuple[str, int], pd.DataFrame] = {}
        self._archidhu_cache: dict[tuple[str, int], ArchidhuIndex] = {}
        self._pdf_cache: dict[str, PdfRepository] = {}
        self._template_style_cache: dict[str, str] = {}

    # ------------------------------------------------------------------
    # Recursos compartidos en caché
    # ------------------------------------------------------------------
    def _catalog(self, path: str | None) -> pd.DataFrame:
        key = str(Path(path).resolve()) if path else "default"
        if key not in self._catalog_cache:
            self._catalog_cache[key] = load_catalog(path)
        return self._catalog_cache[key]

    def _table(self, path: str, required: set[str]) -> pd.DataFrame:
        p = Path(path).resolve()
        key = (str(p), p.stat().st_mtime_ns)
        if key not in self._table_cache:
            self._table_cache[key] = read_table(p, required=required)
        return self._table_cache[key]

    def _archidhu(self, path: str | None) -> ArchidhuIndex:
        if not path:
            return ArchidhuIndex({})
        p = Path(path).resolve()
        key = (str(p), p.stat().st_mtime_ns)
        if key not in self._archidhu_cache:
            self._archidhu_cache[key] = load_archidhu(p, self.settings.alias_entrada)
        return self._archidhu_cache[key]

    def _pdfs(self, root: str | list[str] | tuple[str, ...]) -> PdfRepository:
        roots = split_pdf_roots(root)
        key = "|".join(str(p.resolve()) for p in roots)
        if key not in self._pdf_cache:
            self._pdf_cache[key] = PdfRepository(roots, log=self.log)
        return self._pdf_cache[key]

    def _template_style(self, template_path: str, aliases: dict[str, list[str]]) -> str:
        key = str(Path(template_path).resolve())
        if key not in self._template_style_cache:
            self._template_style_cache[key] = detect_template_style(template_path, aliases)
        return self._template_style_cache[key]

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------
    def generate(self, request: GenerationRequest) -> GenerationResult:
        return self.generate_many([request])[0]

    def generate_many(self, requests: list[GenerationRequest]) -> list[GenerationResult]:
        if not requests:
            return []
        self._validate_common(requests)
        return [self._generate_one(request) for request in requests]

    def consolidate(
        self,
        results: list[GenerationResult],
        output_path: str | Path,
        template_path: str | Path | None = None,
        write_sql: bool = False,
    ) -> GenerationResult:
        """Unifica varios lotes ya procesados en un único entregable: Metadata, Observaciones QA y, si se pide, SQL auxiliar."""
        if not results:
            raise ValueError("No hay resultados para consolidar")

        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        chosen_tpl = Path(template_path) if template_path else (results[0].template_path or self.settings.template_for("10", 0))
        if not chosen_tpl.exists():
            raise FileNotFoundError(f"No existe la plantilla para consolidar: {chosen_tpl}")

        exp_rows: list[dict[str, Any]] = []
        doc_rows: list[dict[str, Any]] = []
        qa = QACollector("CONSOLIDADO")
        merged_numbers: dict[str, str] = {}
        seen_by_num: dict[str, list[tuple[int, str]]] = {}

        for res in results:
            exp_rows.extend(res.exp_rows)
            doc_rows.extend(res.doc_rows)
            qa.extend(res.qa_items)
            for exp_id, num in res.numbers.items():
                cleaned = clean(num)
                merged_numbers[f"{res.stats.id_lote}:{exp_id}"] = cleaned
                if cleaned:
                    seen_by_num.setdefault(cleaned, []).append((res.stats.id_lote, exp_id))

        # En lotes de inserciones un mismo FUD puede repetirse entre lotes; solo alertar si no está omitido.
        first_sub = results[0].stats.subserie
        omit_fud_dup = all(
            FUD_DUPLICADO_EN_LOTE in self.settings.merged_rules(
                "10" if "FUD INDIVIDUAL" in clean(first_sub).upper() else "0",
                r.stats.id_lote,
                lote_nombre=r.stats.lote,
            ).get("qa_omitir", ())
            for r in results
        )
        if not omit_fud_dup:
            for num_val, occurrences in seen_by_num.items():
                distinct_lotes = {lid for lid, _ in occurrences}
                if len(occurrences) > 1 and len(distinct_lotes) > 1:
                    detail = ", ".join(f"Lote {lid} (Exp {eid})" for lid, eid in occurrences)
                    for lid, eid in occurrences:
                        qa.items.append(
                            self._make_qa_item(
                                FUD_DUPLICADO_EN_LOTE,
                                lid,
                                eid,
                                "",
                                f"NUMERO_EXPEDIENTE repetido entre lotes del consolidado: {detail}",
                                num_val,
                            )
                        )

        # Garantizar orden final exacto: EXPEDIENTES (LOTE-INT_CAJA-INT_CARPETA) y DOCUMENTOS (LOTE-INT_CAJA-INT_CARPETA-ORDEN_DOCUMENTO)
        exp_rows.sort(
            key=lambda r: (
                last_number(r.get("lote", "")),
                to_int(r.get("int_caja")),
                to_int(r.get("int_carpeta")),
                to_int(r.get("id_expediente")),
            )
        )
        doc_rows.sort(
            key=lambda r: (
                last_number(r.get("lote", "")),
                to_int(r.get("int_caja")),
                to_int(r.get("int_carpeta")),
                to_int(r.get("orden_documento")),
                to_int(r.get("id_documento")),
            )
        )

        write_with_template(chosen_tpl, destination, exp_rows, doc_rows, self.settings.alias_salida)
        qa_path = destination.with_name(destination.stem + "_OBSERVACIONES.xlsx")
        qa.write(qa_path)

        sql_table = results[0].sql_tabla or "uariv_concordia.dbo.fud_individual"
        sql_path: Path | None = None
        if write_sql:
            sql_path = destination.with_name(destination.stem + "_archidhu_ids.sql")
            self._write_sql_table(sql_path, merged_numbers, sql_table)

        cajas = sorted({to_int(r.get("int_caja")) for r in exp_rows if to_int(r.get("int_caja"))})
        lotes_str = ", ".join(str(r.stats.id_lote) for r in results)
        stats = GenerationStats(
            id_lote=results[0].stats.id_lote,
            lote=f"CONSOLIDADO ({lotes_str})",
            serie=results[0].stats.serie,
            subserie=results[0].stats.subserie,
            caja_inicial=cajas[0] if cajas else "",
            caja_final=cajas[-1] if cajas else "",
            total_cajas=sum(r.stats.total_cajas for r in results),
            carpetas=sum(r.stats.carpetas for r in results),
            expedientes=len(exp_rows),
            imagenes=sum(int(r.get("total_paginas", 0)) for r in doc_rows),
            exportacion=f"{len(exp_rows)}/{len(exp_rows)}",
            ocr_pdf=(
                "PRELIMINAR"
                if all(r.stats.preliminar for r in results)
                else f"{sum(r.stats.crc_size for r in results)}/{len(doc_rows)}"
            ),
            crc_size=sum(r.stats.crc_size for r in results),
            metadata=destination.name,
            qa=len(qa.items),
            archidhu_no_cruzados=sum(r.stats.archidhu_no_cruzados for r in results),
            fechas_rellenadas=sum(r.stats.fechas_rellenadas for r in results),
            preliminar=all(r.stats.preliminar for r in results),
        )
        self.log(
            f"Consolidado generado: {destination.name} ({len(exp_rows)} expedientes, "
            f"{len(doc_rows)} documentos, {len(qa.items)} hallazgos QA)"
        )
        return GenerationResult(
            metadata_path=destination,
            qa_path=qa_path,
            sql_path=sql_path,
            stats=stats,
            qa_items=qa.items,
            exp_rows=exp_rows,
            doc_rows=doc_rows,
            numbers=merged_numbers,
            template_path=chosen_tpl,
            sql_tabla=sql_table,
        )

    @staticmethod
    def _make_qa_item(tipo: str, id_lote: Any, id_exp: Any, id_doc: Any, desc: str, val: Any):
        from .models import QAItem

        return QAItem(
            tipo=tipo,
            id_lote=id_lote,
            id_expediente=clean(id_exp),
            id_documento=clean(id_doc),
            descripcion=desc,
            valor=clean(val),
        )

    def _validate_common(self, requests: list[GenerationRequest]) -> None:
        for request in requests:
            for label, value in (
                ("export de expedientes", request.expediente_path),
                ("export de documentos", request.documento_path),
            ):
                if not value or not Path(value).exists():
                    raise FileNotFoundError(f"No existe {label}: {value}")
            pdf_dirs = split_pdf_roots(request.pdf_root)
            for pdir in pdf_dirs:
                if not pdir.exists() or not pdir.is_dir():
                    raise FileNotFoundError(f"No existe carpeta de PDFs: {pdir}")
            if request.template_path and not Path(request.template_path).exists():
                raise FileNotFoundError(f"No existe plantilla: {request.template_path}")
            if request.write_files and not request.output_path:
                raise ValueError("Falta la ruta de salida")

    # ------------------------------------------------------------------
    # Un lote
    # ------------------------------------------------------------------
    def _resolve_lote_info(self, catalog: pd.DataFrame, request: GenerationRequest, idx_src: str) -> LoteInfo:
        try:
            lote = find_lote(catalog, request.id_lote)
            if idx_src == "INDEXAI" and request.lote_nombre_override:
                return LoteInfo(
                    id_lote=lote.id_lote,
                    lote_nombre=clean(request.lote_nombre_override) or lote.lote_nombre,
                    id_subserie=int(request.id_subserie_hint or lote.id_subserie),
                    subserie_codigo=lote.subserie_codigo,
                    subserie_nombre=lote.subserie_nombre,
                    subserie_alias=lote.subserie_alias,
                    serie_nombre=lote.serie_nombre,
                    proyecto_nombre=lote.proyecto_nombre,
                    estructura_exportacion=lote.estructura_exportacion,
                    ruta_salida=lote.ruta_salida,
                )
            return lote
        except ValueError:
            if idx_src != "INDEXAI" and request.id_subserie_hint is None:
                raise
            sub_id = int(request.id_subserie_hint or 10)
            sub_rows = catalog[catalog["id_subserie"].map(to_int) == sub_id]
            if not sub_rows.empty:
                r = sub_rows.iloc[0]
                sub_cod = clean(r.get("subserie_codigo")) or ("187" if sub_id == 10 else "")
                sub_nom = clean(r.get("subserie_nombre")) or "FUD INDIVIDUALES"
                sub_alias = clean(r.get("subserie_alias")) or sub_nom
                ser_nom = clean(r.get("serie_nombre")) or "HISTORIALES DE VICTIMAS"
                proy_nom = clean(r.get("proyecto_nombre")) or sub_nom
                est = clean(r.get("estructura_exportacion"))
                rsal = clean(r.get("ruta_salida"))
            else:
                sub_cod = "187" if sub_id == 10 else ""
                sub_nom = "FUD INDIVIDUALES"
                sub_alias = sub_nom
                ser_nom = "HISTORIALES DE VICTIMAS"
                proy_nom = sub_nom
                est = ""
                rsal = ""
            lote_nom = clean(request.lote_nombre_override) or f"LOTE {request.id_lote}"
            return LoteInfo(
                id_lote=int(request.id_lote),
                lote_nombre=lote_nom,
                id_subserie=sub_id,
                subserie_codigo=sub_cod,
                subserie_nombre=sub_nom,
                subserie_alias=sub_alias,
                serie_nombre=ser_nom,
                proyecto_nombre=proy_nom,
                estructura_exportacion=est,
                ruta_salida=rsal,
            )

    def _generate_one(self, request: GenerationRequest) -> GenerationResult:
        idx_src = normalize_index_source(request.index_source)
        catalog = self._catalog(request.catalog_path)
        lote = self._resolve_lote_info(catalog, request, idx_src)
        rules = Rules.from_settings(self.settings, lote, index_source=idx_src)
        qa = QACollector(request.id_lote, omitted_types=rules.qa_omitir)
        aliases_in = self.settings.alias_entrada
        aliases_out = self.settings.alias_salida

        pdf_dirs = split_pdf_roots(request.pdf_root)
        is_preliminar = len(pdf_dirs) == 0
        modalidad = "INDEXAI" if idx_src == "INDEXAI" else ("INSERCIONES" if rules.insercion else "NUEVOS")
        fase_lbl = "PRELIMINAR SIN CRC" if is_preliminar else "FINAL CON CRC32"
        self.log(
            f"Lote {lote.id_lote} | {lote.lote_nombre} | Subserie {lote.id_subserie} "
            f"{lote.subserie_nombre} [{idx_src} · {modalidad} · {fase_lbl}]"
        )

        required_input = set(sum(aliases_in.values(), []))
        exp_raw = self._table(request.expediente_path, required=required_input)
        doc_raw = self._table(request.documento_path, required=required_input)
        self.log(f"Filas en memoria: expediente={len(exp_raw)}, documento={len(doc_raw)}")

        exp_resolver = ColumnResolver(exp_raw, aliases_in)
        doc_resolver = ColumnResolver(doc_raw, aliases_in)
        exp_id_col = exp_resolver.find("id_expediente")
        doc_exp_col = doc_resolver.find("id_expediente")
        doc_id_col = doc_resolver.find("id_documento") or doc_resolver.find("id")
        if not exp_id_col or not doc_exp_col:
            raise ValueError("No encontré la columna de expediente en los archivos de entrada")

        exp = self._filter_lote(exp_raw, exp_resolver, lote, "expedientes")
        doc = self._filter_lote(doc_raw, doc_resolver, lote, "documentos")

        if not exp.empty:
            valid_ids = set(exp[exp_id_col].map(clean_id))
            doc = doc[doc[doc_exp_col].map(clean_id).isin(valid_ids)].copy()

        exp_states = self._states_by_expediente(exp, exp_resolver, exp_id_col)
        self._warn_unexpected_states_df(exp, exp_resolver, exp_id_col, None, rules, qa, "expediente")
        exp = self._remove_eliminated_expedientes(exp, exp_resolver, exp_id_col, qa, rules)
        if exp.empty:
            raise ValueError(
                f"No quedaron expedientes válidos después de excluir estado {rules.estado_eliminado}"
            )
        if not doc.empty:
            doc = doc[doc[doc_exp_col].map(clean_id).isin(set(exp[exp_id_col].map(clean_id)))].copy()

        self._warn_unexpected_states_df(doc, doc_resolver, doc_exp_col, doc_id_col, rules, qa, "documento")
        doc = self._remove_eliminated_documents(doc, doc_resolver, doc_exp_col, doc_id_col, qa, rules)
        doc = self._filter_without_route(
            doc,
            doc_resolver,
            doc_exp_col,
            doc_id_col,
            exp_states,
            rules,
            qa,
            allow_all_empty=is_preliminar,
        )
        if doc.empty:
            raise ValueError("No quedaron documentos válidos después de aplicar estados y ruta_exportado")

        exp = exp.reset_index(drop=True)
        doc = doc.reset_index(drop=True)

        exp_resolver = ColumnResolver(exp, aliases_in)
        doc_resolver = ColumnResolver(doc, aliases_in)

        self._prepare_documents(doc, doc_resolver, exp, exp_resolver, rules, lote)
        doc = self._assign_dates(doc, rules, qa)
        self._validate_document_totals(doc, rules, qa)
        self._validate_page_sequences(doc, rules, qa)

        numbers = self._expediente_numbers(doc, exp, exp_resolver, rules, qa)
        self._validate_duplicate_numbers(numbers, qa)

        archidhu = self._archidhu(request.archidhu_path) if rules.cruzar_archidhu else ArchidhuIndex({})
        self._cross_archidhu(numbers, archidhu, lote, rules, qa)

        pdf_repo = None if is_preliminar else self._pdfs(pdf_dirs)
        self._complete_pdf_data(doc, doc_resolver, pdf_repo, qa)

        template_path = str(
            request.template_path
            if request.template_path
            else self.settings.template_for(lote.id_subserie, lote.id_lote, lote_nombre=lote.lote_nombre, index_source=idx_src)
        )
        if not Path(template_path).exists():
            raise FileNotFoundError(f"No existe la plantilla: {template_path}")
        self.log(f"Plantilla aplicada: {Path(template_path).name}")

        exp_rows, doc_rows = self._build_output_rows(doc, exp, exp_resolver, numbers, archidhu, lote, rules, qa)
        detected_style = self._template_style(template_path, aliases_out)
        if rules.ruta_archivo_style == "auto":
            template_style = detected_style
            self.log(f"Estilo de RUTA_ARCHIVO detectado: {template_style}")
        else:
            # La configuración explícita manda: las inserciones usan "carpeta"
            # (sin segmento POS_EXP) y las plantillas con RUTA_REAL usan
            # "carpeta_orden".
            template_style = rules.ruta_archivo_style
        doc_rows = self._apply_routes(doc_rows, doc, lote, rules, template_style)
        exp_rows.sort(
            key=lambda r: (
                last_number(r.get("lote", "")),
                to_int(r.get("int_caja")),
                to_int(r.get("int_carpeta")),
                to_int(r.get("id_expediente")),
            )
        )
        doc_rows.sort(
            key=lambda r: (
                last_number(r.get("lote", "")),
                to_int(r.get("int_caja")),
                to_int(r.get("int_carpeta")),
                to_int(r.get("orden_documento")),
                to_int(r.get("id_documento")),
            )
        )

        output_path = Path(request.output_path) if request.output_path else Path(f"METADATA_LOTE_{lote.id_lote}.xlsx")
        qa_path = output_path.with_name(output_path.stem + "_OBSERVACIONES.xlsx")
        sql_path: Path | None = None
        if request.write_files:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            write_with_template(template_path, output_path, exp_rows, doc_rows, aliases_out)
            qa.write(qa_path)
            if request.write_sql:
                sql_path = output_path.with_name(output_path.stem + "_archidhu_ids.sql")
                self._write_sql(sql_path, numbers, rules)

        stats = self._build_stats(lote, numbers, doc, doc_rows, exp_rows, qa, output_path, is_preliminar=is_preliminar)
        self.log(
            f"Listo: {stats.expedientes} expedientes, {len(doc_rows)} documentos, "
            f"{len(qa.items)} hallazgos QA"
        )
        return GenerationResult(
            metadata_path=output_path,
            qa_path=qa_path,
            sql_path=sql_path,
            stats=stats,
            qa_items=qa.items,
            exp_rows=exp_rows,
            doc_rows=doc_rows,
            numbers=numbers,
            template_path=Path(template_path),
            sql_tabla=rules.sql_tabla,
        )

    # ------------------------------------------------------------------
    # Filtros de entrada
    # ------------------------------------------------------------------
    def _filter_lote(
        self,
        df: pd.DataFrame,
        resolver: ColumnResolver,
        lote: LoteInfo | int,
        label: str,
    ) -> pd.DataFrame:
        id_lote = lote.id_lote if isinstance(lote, LoteInfo) else int(lote)
        column = resolver.find("id_lote")
        if column is not None:
            before = len(df)
            filtered = df[df[column].map(to_int) == int(id_lote)].copy()
            self.log(f"Filtrado por ID_LOTE={id_lote}: {label} {before} -> {len(filtered)}")
            return filtered

        lote_col = resolver.find("lote")
        if lote_col is not None and isinstance(lote, LoteInfo) and clean(lote.lote_nombre):
            targets = {norm(lote.lote_nombre), norm(short_lote_name(lote.lote_nombre))}
            targets.discard("")
            before = len(df)
            filtered = df[
                df[lote_col].map(lambda v: norm(v) in targets or norm(short_lote_name(v)) in targets)
            ].copy()
            self.log(f"Filtrado por LOTE='{lote.lote_nombre}': {label} {before} -> {len(filtered)}")
            return filtered

        self.log(
            f"AVISO: {label}: el export no trae ID_LOTE ni un LOTE reconocible; "
            f"se procesarán las {len(df)} filas completas para el lote {id_lote}"
        )
        return df.copy()

    def _states_by_expediente(
        self, exp: pd.DataFrame, resolver: ColumnResolver, exp_id_col: str
    ) -> dict[str, int]:
        if not resolver.has("estado"):
            return {}
        return {
            clean_id(row[exp_id_col]): to_int(row[resolver.find("estado")])
            for _, row in exp.iterrows()
        }

    def _warn_unexpected_states(
        self, exp_states: dict[str, int], rules: Rules, qa: QACollector
    ) -> None:
        """Compatibilidad: reporta estados fuera de los configurados."""
        allowed = (
            set(rules.estados_validos)
            | set(rules.estados_sin_ruta)
            | {int(rules.estado_eliminado)}
        )
        for exp_id, state in exp_states.items():
            if state not in allowed:
                qa.add(
                    ESTADO_NO_ESPERADO,
                    exp_id,
                    descripcion=(
                        f"estado {state} fuera de los estados configurados "
                        f"{sorted(allowed)}"
                    ),
                    valor=state,
                )

    def _warn_unexpected_states_df(
        self,
        df: pd.DataFrame,
        resolver: ColumnResolver,
        exp_col: str,
        doc_col: str | None,
        rules: Rules,
        qa: QACollector,
        entidad: str,
    ) -> None:
        """Audita estados inesperados (incluyendo 0 o texto no numérico) en expediente y documento."""
        estado_col = resolver.find("estado")
        if not estado_col or df.empty:
            return
        allowed = (
            set(rules.estados_validos)
            | set(rules.estados_sin_ruta)
            | {int(rules.estado_eliminado)}
        )
        for _, row in df.iterrows():
            raw = clean(row.get(estado_col, ""))
            if not raw:
                continue
            is_numeric = bool(re.fullmatch(r"-?\d+(?:\.0+)?", raw))
            val_int = to_int(raw, default=-1) if is_numeric else None
            if val_int is None or val_int not in allowed:
                qa.add(
                    ESTADO_NO_ESPERADO,
                    row.get(exp_col, ""),
                    row.get(doc_col, "") if doc_col else "",
                    descripcion=(
                        f"{entidad} con estado {raw!r} fuera de los estados configurados "
                        f"{sorted(allowed)}"
                    ),
                    valor=raw,
                )

    def _remove_eliminated_expedientes(
        self,
        exp: pd.DataFrame,
        resolver: ColumnResolver,
        exp_id_col: str,
        qa: QACollector,
        rules: Rules,
    ) -> pd.DataFrame:
        if not resolver.has("estado"):
            return exp
        eliminated = int(rules.estado_eliminado)
        states = exp[resolver.find("estado")].map(to_int)
        for _, row in exp[states == eliminated].iterrows():
            qa.add(
                EXPEDIENTE_ELIMINADO,
                row.get(exp_id_col),
                descripcion=f"expediente con estado {eliminated}",
            )
        return exp[states != eliminated].copy()

    def _remove_eliminated_documents(
        self,
        doc: pd.DataFrame,
        resolver: ColumnResolver,
        doc_exp_col: str,
        doc_id_col: str | None,
        qa: QACollector,
        rules: Rules,
    ) -> pd.DataFrame:
        if not resolver.has("estado"):
            return doc
        eliminated = int(rules.estado_eliminado)
        states = doc[resolver.find("estado")].map(to_int)
        for _, row in doc[states == eliminated].iterrows():
            qa.add(
                DOCUMENTO_ELIMINADO,
                row.get(doc_exp_col),
                row.get(doc_id_col or "", ""),
                descripcion=f"documento con estado {eliminated}",
            )
        return doc[states != eliminated].copy()

    def _filter_without_route(
        self,
        doc: pd.DataFrame,
        resolver: ColumnResolver,
        doc_exp_col: str,
        doc_id_col: str | None,
        exp_states: dict[str, int],
        rules: Rules,
        qa: QACollector,
        allow_all_empty: bool = False,
    ) -> pd.DataFrame:
        if not resolver.has("ruta_exportado"):
            qa.add(SIN_COLUMNA_RUTA, descripcion="No se encontró ruta_exportado en el archivo de documentos")
            return doc
        routes = resolver.series("ruta_exportado")
        empty = routes.fillna("").eq("")
        for _, row in doc.loc[empty].iterrows():
            exp_id = clean_id(row.get(doc_exp_col))
            state = exp_states.get(exp_id, 0)
            if state in rules.estados_sin_ruta:
                qa.add(
                    PENDIENTE_EXPORTACION,
                    exp_id,
                    row.get(doc_id_col or "", ""),
                    descripcion=f"documento sin ruta_exportado; expediente en estado {state}",
                )
            else:
                qa.add(
                    SIN_RUTA_EXPORTADO,
                    exp_id,
                    row.get(doc_id_col or "", ""),
                    descripcion="documento sin ruta_exportado",
                )
        valid = doc.loc[~empty].copy()
        if valid.empty and allow_all_empty and not doc.empty:
            self.log("Modo PRELIMINAR: documentos aún sin ruta_exportado; se conservan para validar fechas y folios.")
            return doc.copy()
        return valid

    # ------------------------------------------------------------------
    # Preparación de documentos, fechas y validaciones
    # ------------------------------------------------------------------
    def _prepare_documents(
        self,
        doc: pd.DataFrame,
        resolver: ColumnResolver,
        exp: pd.DataFrame,
        exp_resolver: ColumnResolver,
        rules: Rules,
        lote: LoteInfo,
    ) -> None:
        doc["_id_exp"] = resolver.series("id_expediente").map(clean_id)
        doc["_id_doc"] = (
            resolver.series("id_documento").map(clean_id)
            if resolver.has("id_documento")
            else resolver.series("id").map(clean_id)
        )
        doc["_ruta"] = resolver.series("ruta_exportado")
        doc["_fecha_raw"] = resolver.series("fecha_documento")
        doc["_folio_ini"] = resolver.series("folio_inicial").map(to_int)
        doc["_folio_fin"] = resolver.series("folio_final").map(to_int)
        doc["_pag_ini"] = resolver.series("pagina_inicial").map(to_int)
        doc["_pag_fin"] = resolver.series("paginas_final").map(to_int)
        doc["_total_folios"] = resolver.series("total_folios").map(to_int)
        doc["_total_paginas"] = resolver.series("total_paginas").map(to_int)
        doc["_orden"] = resolver.series("orden_documento").map(to_int)
        doc["_tipo_codigo"] = resolver.series("codigo_tipo_documental").map(clean_id)
        doc["_tipo_descripcion"] = resolver.series("descripcion_tipo_documental")
        doc["_size_input"] = resolver.series("size_archivo")
        doc["_crc_input"] = resolver.series("crc_archivo")
        doc["_fud"] = resolver.series(rules.fud_campo)
        doc["_numero_campo"] = resolver.series(rules.numero_campo)
        doc["_identificacion"] = (
            resolver.series("numero_identificacion")
            if resolver.has("numero_identificacion")
            else resolver.series("identificacion")
        )
        doc["_descripcion"] = doc.apply(
            lambda row: (
                join_nonempty(resolver.value(row, field) for field in rules.descripcion_campos)
                or resolver.value(row, "descripcion_documento")
            ),
            axis=1,
        )
        doc["_parsed"] = doc["_ruta"].map(lambda r: parse_ruta(r, lote_hint=lote.lote_nombre))
        doc["_archivo"] = doc["_parsed"].map(lambda parsed: parsed.archivo)

        # Mapas desde EXPEDIENTE para resolver LOTE, INT_CAJA e INT_CARPETA reales
        exp_caja_map: dict[str, int] = {}
        exp_carp_map: dict[str, int] = {}
        exp_lote_map: dict[str, str] = {}
        exp_id_col = exp_resolver.find("id_expediente")
        if exp_id_col and not exp.empty:
            for _, erow in exp.iterrows():
                eid = clean_id(erow.get(exp_id_col))
                if not eid or eid in exp_caja_map:
                    continue
                c_val = (
                    to_int(exp_resolver.value(erow, "int_caja"))
                    or last_number(exp_resolver.value(erow, "nombre_caja"))
                    or last_number(exp_resolver.value(erow, "numero_caja"))
                )
                k_val = (
                    to_int(exp_resolver.value(erow, "int_carpeta"))
                    or last_number(exp_resolver.value(erow, "numero_carpeta"))
                    or last_number(exp_resolver.value(erow, "nro_carpeta"))
                )
                exp_caja_map[eid] = c_val
                exp_carp_map[eid] = k_val
                exp_lote_map[eid] = exp_resolver.value(erow, "lote")

        doc_lote_s = resolver.series("lote") if resolver.has("lote") else pd.Series([""] * len(doc), index=doc.index)
        doc_int_caja_s = resolver.series("int_caja").map(to_int) if resolver.has("int_caja") else pd.Series([0] * len(doc), index=doc.index)
        doc_int_carp_s = resolver.series("int_carpeta").map(to_int) if resolver.has("int_carpeta") else pd.Series([0] * len(doc), index=doc.index)

        lote_ords: list[str] = []
        lote_sorts: list[int] = []
        caja_sorts: list[int] = []
        carp_sorts: list[int] = []

        for idx, row in doc.iterrows():
            eid = row["_id_exp"]
            parsed_obj = row["_parsed"]
            l_txt = clean(doc_lote_s.at[idx]) or clean(exp_lote_map.get(eid, "")) or parsed_obj.lote or lote.lote_nombre
            l_num = last_number(l_txt, default=lote.id_lote)
            c_num = int(doc_int_caja_s.at[idx]) or exp_caja_map.get(eid, 0) or last_number(parsed_obj.caja)
            k_num = int(doc_int_carp_s.at[idx]) or exp_carp_map.get(eid, 0) or last_number(parsed_obj.carpeta)
            lote_ords.append(l_txt)
            lote_sorts.append(l_num)
            caja_sorts.append(c_num)
            carp_sorts.append(k_num)

        doc["_lote_orden"] = lote_ords
        doc["_caja_orden"] = doc["_parsed"].map(lambda parsed: parsed.caja)
        doc["_carpeta_orden"] = doc["_parsed"].map(lambda parsed: parsed.carpeta)
        doc["_lote_sort"] = lote_sorts
        doc["_int_caja"] = caja_sorts
        doc["_int_carpeta"] = carp_sorts
        doc["_caja_sort"] = doc["_int_caja"]
        doc["_carpeta_sort"] = doc["_int_carpeta"]

        def _extract_file_order(filename: str) -> int:
            m = re.match(r"^\s*(\d+)\s*[-_ ]", clean(filename))
            return int(m.group(1)) if m else 0

        doc["_orden_archivo"] = doc["_archivo"].map(_extract_file_order)
        # Orden real del documento: columna ORDEN_DOCUMENTO -> prefijo ##- del PDF -> PAGINA_INICIAL -> FOLIO_INICIAL
        orden_sort_vals: list[int] = []
        for idx, row in doc.iterrows():
            ord_val = int(row["_orden"]) or int(row["_orden_archivo"]) or int(row["_pag_ini"]) or int(row["_folio_ini"])
            orden_sort_vals.append(ord_val)
        doc["_orden_sort"] = orden_sort_vals

    def _assign_dates(self, doc: pd.DataFrame, rules: Rules, qa: QACollector) -> pd.DataFrame:
        doc["_fecha"] = doc["_fecha_raw"].map(lambda value: parse_date(value, rules.fecha_anio_minimo))
        for _, row in doc.iterrows():
            if clean(row["_fecha_raw"]) and pd.isna(row["_fecha"]):
                qa.add(
                    FECHA_DEPURADA,
                    row["_id_exp"],
                    row["_id_doc"],
                    descripcion="fecha vacía, inválida o con año menor al mínimo; se dejó vacía",
                    valor=row["_fecha_raw"],
                )

        doc["_id_doc_num"] = doc["_id_doc"].map(to_int)
        # Regla de negocio: ordenar estrictamente por LOTE -> INT_CAJA -> INT_CARPETA -> ORDEN_DOCUMENTO
        # antes de arrastrar las fechas vacías desde la fila superior y emitir la hoja DOCUMENTO.
        doc = doc.sort_values(
            ["_lote_sort", "_int_caja", "_int_carpeta", "_orden_sort", "_pag_ini", "_folio_ini", "_id_doc_num"],
            kind="stable",
        ).reset_index(drop=True)

        previous_date = None
        previous_exp = None
        filled = 0
        dates = []
        for _, row in doc.iterrows():
            value = row["_fecha"]
            if pd.isna(value) and previous_date is not None:
                value = previous_date
                filled += 1
                if previous_exp and row["_id_exp"] != previous_exp:
                    qa.add(
                        FECHA_RELLENADA_OTRO_EXPEDIENTE,
                        row["_id_exp"],
                        row["_id_doc"],
                        descripcion="fecha tomada de la fila superior de otro expediente (orden LOTE-INT_CAJA-INT_CARPETA-ORDEN_DOCUMENTO)",
                        valor=value.strftime("%Y-%m-%d"),
                    )
            if pd.notna(value):
                previous_date = value
                previous_exp = row["_id_exp"]
            dates.append(value)

        doc["_fecha"] = pd.Series(dates, index=doc.index)
        # Respaldo únicamente si la primera fila absoluta del lote no tenía fecha arriba
        if doc["_fecha"].isna().any() and doc["_fecha"].notna().any():
            still_na = int(doc["_fecha"].isna().sum())
            doc["_fecha"] = doc["_fecha"].bfill()
            filled += still_na

        doc["_fechas_rellenadas"] = filled
        self.log(f"Fechas rellenadas hacia abajo (orden LOTE -> INT_CAJA -> INT_CARPETA -> ORDEN_DOCUMENTO): {filled}")
        return doc

    def _validate_document_totals(self, doc: pd.DataFrame, rules: Rules, qa: QACollector) -> None:
        allowed = set(rules.ratio_folio_pagina_permitido)
        for idx, row in doc.iterrows():
            fi, ff = int(row["_folio_ini"]), int(row["_folio_fin"])
            pi, pf = int(row["_pag_ini"]), int(row["_pag_fin"])
            range_folios = ff - fi + 1 if ff >= fi else 0
            range_paginas = pf - pi + 1 if pf >= pi else 0
            if ff < fi or pf < pi:
                qa.add(
                    RANGO_INVERTIDO,
                    row["_id_exp"],
                    row["_id_doc"],
                    descripcion="folio o página final menor al inicial",
                    valor=f"F {fi}-{ff} | P {pi}-{pf}",
                )
            total_folios = int(row["_total_folios"]) or range_folios
            total_paginas = int(row["_total_paginas"]) or range_paginas
            if total_folios != range_folios or total_paginas != range_paginas:
                qa.add(
                    TOTALES_INCOHERENTES,
                    row["_id_exp"],
                    row["_id_doc"],
                    descripcion="los totales no coinciden con los rangos",
                    valor=f"TF {total_folios} TP {total_paginas} | F {fi}-{ff} P {pi}-{pf}",
                )
            if total_folios <= 0 or total_paginas <= 0:
                qa.add(
                    RATIO_FOLIO_PAGINA,
                    row["_id_exp"],
                    row["_id_doc"],
                    descripcion="folios o páginas en cero",
                    valor=f"{total_folios} folios / {total_paginas} páginas",
                )
            else:
                min_ratio = min(allowed) if allowed else 1
                max_ratio = max(allowed) if allowed else 2
                if total_paginas < min_ratio * total_folios or total_paginas > max_ratio * total_folios:
                    qa.add(
                        RATIO_FOLIO_PAGINA,
                        row["_id_exp"],
                        row["_id_doc"],
                        descripcion=(
                            f"relación folio/página fuera del rango físico "
                            f"({min_ratio}x-{max_ratio}x por folio)"
                        ),
                        valor=f"{total_folios} folios / {total_paginas} páginas",
                    )
            doc.at[idx, "_total_folios"] = total_folios
            doc.at[idx, "_total_paginas"] = total_paginas

    def _validate_page_sequences(self, doc: pd.DataFrame, rules: Rules, qa: QACollector) -> None:
        """Valida folios repetidos dentro del MISMO expediente y continuidad real de páginas."""
        for exp_id, group in doc.groupby("_id_exp", sort=False):
            prev_pf: int | None = None
            seen_folios: dict[int, tuple[str, int, int]] = {}
            for order_idx, (_, row) in enumerate(group.iterrows(), start=1):
                pi, pf = int(row["_pag_ini"]), int(row["_pag_fin"])
                fi, ff = int(row["_folio_ini"]), int(row["_folio_fin"])
                doc_id = clean(row["_id_doc"])

                # 1) Validar folios repetidos EXCLUSIVAMENTE dentro del mismo ID_EXPEDIENTE
                if fi > 0 and ff >= fi:
                    repeated = [f for f in range(fi, ff + 1) if f in seen_folios]
                    if repeated:
                        other_doc, other_fi, other_ff = seen_folios[repeated[0]]
                        rep_str = ", ".join(str(f) for f in repeated[:5])
                        if len(repeated) > 5:
                            rep_str += ", ..."
                        qa.add(
                            FOLIO_REPETIDO,
                            exp_id,
                            doc_id,
                            descripcion=(
                                f"folio(s) repetido(s) dentro del mismo expediente {exp_id} "
                                f"(doc {other_doc} F {other_fi}-{other_ff} y doc {doc_id} F {fi}-{ff})"
                            ),
                            valor=f"folio(s) {rep_str}",
                        )
                    for f in range(fi, ff + 1):
                        seen_folios.setdefault(f, (doc_id, fi, ff))

                # 2) Validar continuidad de páginas dentro del mismo expediente
                if pi <= 0 or pf < pi:
                    continue
                if order_idx == 1:
                    if pi != 1:
                        qa.add(
                            SECUENCIA_PAGINAS_ROTA,
                            exp_id,
                            doc_id,
                            descripcion=f"la página inicial del primer documento debe ser 1 (encontrada {pi})",
                            valor=f"P {pi}-{pf}",
                        )
                    if not rules.insercion and fi > 1:
                        qa.add(
                            SECUENCIA_PAGINAS_ROTA,
                            exp_id,
                            doc_id,
                            descripcion=f"en expediente nuevo el folio inicial debe iniciar en 1 (encontrado {fi})",
                            valor=f"F {fi}-{ff}",
                        )
                elif prev_pf is not None and pi != prev_pf + 1:
                    qa.add(
                        SECUENCIA_PAGINAS_ROTA,
                        exp_id,
                        doc_id,
                        descripcion=f"secuencia de páginas rota en expediente {exp_id}: se esperaba {prev_pf + 1} y aparece {pi}",
                        valor=f"prev P fin={prev_pf} | actual P {pi}-{pf}",
                    )
                prev_pf = pf

    # ------------------------------------------------------------------
    # Número de expediente y duplicados
    # ------------------------------------------------------------------
    def _expediente_numbers(
        self,
        doc: pd.DataFrame,
        exp: pd.DataFrame,
        exp_resolver: ColumnResolver,
        rules: Rules,
        qa: QACollector,
    ) -> dict[str, str]:
        if rules.numero_expediente_origen == "identificacion":
            numbers = self._numbers_from_identification(doc, exp, exp_resolver)
        elif rules.numero_expediente_origen == "documento_tipo":
            numbers = self._numbers_from_document_type(doc, rules, qa)
        else:
            numbers = self._numbers_most_repeated(doc, rules, qa)

        if exp_resolver.has("numero_expediente"):
            exp_ids = exp_resolver.series("id_expediente").map(clean_id)
            exp_nums = exp_resolver.series("numero_expediente")
            fallback_by_exp = {
                eid: clean(val)
                for eid, val in zip(exp_ids, exp_nums)
                if eid and clean(val)
            }
            for exp_id in doc["_id_exp"].drop_duplicates():
                if not clean(numbers.get(exp_id)) and fallback_by_exp.get(exp_id):
                    numbers[exp_id] = fallback_by_exp[exp_id]

        for exp_id in doc["_id_exp"].drop_duplicates():
            if not clean(numbers.get(exp_id)):
                qa.add(FUD_VACIO, exp_id, descripcion="expediente sin número de expediente/FUD")
        return numbers

    def _validate_duplicate_numbers(self, numbers: dict[str, str], qa: QACollector) -> None:
        by_number: dict[str, list[str]] = {}
        for exp_id, number in numbers.items():
            cleaned = clean(number)
            if cleaned:
                by_number.setdefault(cleaned, []).append(exp_id)

        for num_val, exp_ids in by_number.items():
            if len(exp_ids) > 1:
                for exp_id in exp_ids:
                    others = ", ".join(eid for eid in exp_ids if eid != exp_id)
                    qa.add(
                        FUD_DUPLICADO_EN_LOTE,
                        exp_id,
                        descripcion=f"NUMERO_EXPEDIENTE duplicado en el lote (compartido con expediente(s): {others})",
                        valor=num_val,
                    )

    def _numbers_most_repeated(self, doc: pd.DataFrame, rules: Rules, qa: QACollector) -> dict[str, str]:
        values: dict[str, list[tuple[str, str]]] = {}
        for _, row in doc.iterrows():
            value = clean(row.get("_fud", ""))
            if value:
                values.setdefault(row["_id_exp"], []).append((value, row["_id_doc"]))
        return {
            exp_id: self._pick_most_repeated(items, exp_id, rules, qa)
            for exp_id, items in values.items()
        }

    def _pick_most_repeated(
        self, items: list[tuple[str, str]], exp_id: str, rules: Rules, qa: QACollector
    ) -> str:
        counts = Counter(value for value, _ in items)
        max_count = max(counts.values())
        candidates = [value for value in counts if counts[value] == max_count]
        if len(candidates) > 1 and rules.fud_empate == "primero_por_id":
            ordered = sorted(
                ((to_int(document_id), value) for value, document_id in items if value in candidates),
                key=lambda item: (item[0], item[1]),
            )
            chosen = ordered[0][1]
            qa.add(FUD_EMPATE, exp_id, descripcion="FUD empatado; se tomó el primero por id de documento", valor=chosen)
            return chosen
        return candidates[0]

    def _numbers_from_identification(
        self, doc: pd.DataFrame, exp: pd.DataFrame, exp_resolver: ColumnResolver
    ) -> dict[str, str]:
        exp_ids = exp_resolver.series("id_expediente").map(clean_id)
        exp_values = exp_resolver.series("numero_identificacion")
        by_exp = {
            exp_id: clean(value)
            for exp_id, value in zip(exp_ids, exp_values)
            if clean(value)
        }
        for exp_id, group in doc.groupby("_id_exp", sort=False):
            if not by_exp.get(exp_id):
                value = next((clean(v) for v in group["_identificacion"] if clean(v)), "")
                by_exp[exp_id] = value
        return by_exp

    def _numbers_from_document_type(
        self, doc: pd.DataFrame, rules: Rules, qa: QACollector
    ) -> dict[str, str]:
        result: dict[str, str] = {}
        for exp_id, group in doc.groupby("_id_exp", sort=False):
            candidates = group[group["_tipo_codigo"].map(clean_id).isin(rules.numero_documento_tipos)]
            if candidates.empty:
                candidates = group
            candidates = candidates.sort_values(["_orden", "_folio_ini", "_id_doc_num"], kind="stable")
            value = ""
            for _, row in candidates.iterrows():
                value = clean(row.get("_numero_campo", ""))
                if value:
                    break
            if not value:
                items = [
                    (clean(row.get("_numero_campo", "")), row["_id_doc"])
                    for _, row in group.iterrows()
                    if clean(row.get("_numero_campo", ""))
                ]
                if items:
                    value = self._pick_most_repeated(items, exp_id, rules, qa)
            result[exp_id] = value
        return result

    def _cross_archidhu(
        self,
        numbers: dict[str, str],
        archidhu: ArchidhuIndex,
        lote: LoteInfo,
        rules: Rules,
        qa: QACollector,
    ) -> None:
        if not rules.cruzar_archidhu:
            self.log("Cruce con Archidhu desactivado para esta subserie")
            return
        if not archidhu.records:
            if rules.insercion:
                self.log("Aviso: lote de INSERCIONES procesado sin archivo de Archidhu (ID_ARCHIDHU quedará vacío)")
            else:
                self.log("Sin archivo de Archidhu (lote de registros nuevos)")
            return
        for exp_id, number in numbers.items():
            if not number:
                continue
            record = archidhu.get(number)
            if record is None:
                qa.add(
                    NO_CRUZA_ARCHIDHU,
                    exp_id,
                    descripcion="NUMERO_EXPEDIENTE no encontrado en Archidhu",
                    valor=number,
                )
                suggestions = archidhu.suggestions(number)
                if suggestions:
                    qa.add(
                        SUGERENCIA_ARCHIDHU,
                        exp_id,
                        descripcion="posibles números correctos",
                        valor=" | ".join(suggestions),
                    )
                continue
            if not self._same_subserie(lote.subserie_codigo, record.subserie_codigo):
                qa.add(
                    SUBSERIE_ARCHIDHU_DIFERENTE,
                    exp_id,
                    descripcion="la subserie de Archidhu no coincide con el catálogo",
                    valor=f"catálogo={lote.subserie_codigo} Archidhu={record.subserie_codigo}",
                )

    @staticmethod
    def _same_subserie(catalog_code: str, archidhu_code: str) -> bool:
        """Compara códigos simples (187) con códigos compuestos (610.55.187)."""
        catalog = clean(catalog_code)
        archidhu = clean(archidhu_code)
        if not catalog or not archidhu:
            return True
        if catalog == archidhu:
            return True
        return (
            archidhu.endswith("." + catalog)
            or catalog.endswith("." + archidhu)
            or catalog in archidhu.split(".")
        )

    # ------------------------------------------------------------------
    # PDF / CRC
    # ------------------------------------------------------------------
    def _complete_pdf_data(
        self,
        doc: pd.DataFrame,
        resolver: ColumnResolver,
        pdf_repo: PdfRepository | None,
        qa: QACollector,
    ) -> None:
        if pdf_repo is None:
            sizes_pre: list[Any] = []
            crcs_pre: list[str] = []
            for _, row in doc.iterrows():
                sz_in = to_int(row.get("_size_input", ""), default=0)
                crc_in = clean(row.get("_crc_input", "")).upper()
                sizes_pre.append(sz_in if sz_in > 0 else "")
                crcs_pre.append(crc_in if re.fullmatch(r"[0-9A-F]{8}", crc_in) else "")
            doc["_size"] = sizes_pre
            doc["_crc"] = crcs_pre
            doc["_pdf_encontrado"] = [False] * len(doc)
            self.log("Modo PRELIMINAR: sin carpetas PDF seleccionadas; se omite lectura de PDFs y cálculo de SIZE/CRC32.")
            return

        sizes: list[Any] = []
        crcs: list[str] = []
        found_count = 0
        for _, row in doc.iterrows():
            info = pdf_repo.resolve(row["_parsed"], row["_ruta"])
            if info is None:
                qa.add(
                    PDF_NO_ENCONTRADO,
                    row["_id_exp"],
                    row["_id_doc"],
                    descripcion="no se encontró el PDF final",
                    valor=row["_archivo"],
                )
                sizes.append("")
                crcs.append("")
                continue
            found_count += 1
            sizes.append(info.size)
            crcs.append(info.crc32)
            input_crc = clean(row["_crc_input"]).upper()
            if input_crc and not re.fullmatch(r"[0-9A-F]{8}", input_crc):
                qa.add(
                    CRC_INVALIDO,
                    row["_id_exp"],
                    row["_id_doc"],
                    descripcion="CRC de entrada inválido o dañado por Excel; se usó el CRC calculado",
                    valor=row["_crc_input"],
                )
            elif input_crc and input_crc != info.crc32:
                qa.add(
                    CRC_DIFERENTE,
                    row["_id_exp"],
                    row["_id_doc"],
                    descripcion="CRC calculado distinto al de entrada",
                    valor=f"entrada={input_crc} calculado={info.crc32}",
                )
        doc["_size"] = sizes
        doc["_crc"] = crcs
        doc["_pdf_encontrado"] = [bool(crc) for crc in crcs]
        self.log(f"PDFs con CRC calculado: {found_count} / {len(doc)}")

    # ------------------------------------------------------------------
    # Filas de salida
    # ------------------------------------------------------------------
    def _build_output_rows(
        self,
        doc: pd.DataFrame,
        exp: pd.DataFrame,
        exp_resolver: ColumnResolver,
        numbers: dict[str, str],
        archidhu: ArchidhuIndex,
        lote: LoteInfo,
        rules: Rules,
        qa: QACollector | None = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        exp_by_id = self._expedientes_by_id(exp, exp_resolver)
        exp_rows: list[dict[str, Any]] = []
        doc_rows: list[dict[str, Any]] = []
        pos_doc_by_exp = self._positions_in_box(doc)
        pos_exp_by_exp = self._positions_in_folder(doc)
        lote_label = short_lote_name(lote.lote_nombre) if rules.lote_corto else lote.lote_nombre

        for exp_id, group in doc.groupby("_id_exp", sort=False):
            number = clean(numbers.get(exp_id, ""))
            record = archidhu.get(number) if archidhu.records else None
            exp_row = exp_by_id.get(exp_id, {})
            parsed = group.iloc[0]["_parsed"]
            caja_raw = (
                exp_resolver.value(exp_row, "nombre_caja")
                or exp_resolver.value(exp_row, "numero_caja")
                or parsed.caja
            )
            carpeta_raw = (
                exp_resolver.value(exp_row, "numero_carpeta")
                or exp_resolver.value(exp_row, "nro_carpeta")
                or parsed.carpeta
            )
            # INT_CAJA/INT_CARPETA son los números físicos reales. La columna
            # explícita del export manda; si no existe se deduce del nombre.
            int_caja = (
                to_int(exp_resolver.value(exp_row, "int_caja"))
                or last_number(caja_raw)
                or last_number(parsed.caja)
            )
            int_carpeta = (
                to_int(exp_resolver.value(exp_row, "int_carpeta"))
                or last_number(carpeta_raw)
                or last_number(parsed.carpeta)
            )
            fechas = [value for value in group["_fecha"] if pd.notna(value)]
            apertura = min(fechas) if fechas else None
            cierre = max(fechas) if fechas else None
            identificacion = (
                (record.numero_identificacion if record else "")
                or exp_resolver.value(exp_row, "numero_identificacion")
                or self._first_numeric_contact(group)
            )
            nombre = self._build_name(number, identificacion, exp_row, exp_resolver, record, rules)
            has_local_name_cols = exp_resolver.has("nombres") or exp_resolver.has("apellidos")
            if (
                qa is not None
                and (rules.cruzar_archidhu or has_local_name_cols)
                and not self._has_person_name(nombre, number, identificacion)
            ):
                qa.add(
                    SIN_NOMBRE_PERSONA,
                    exp_id,
                    descripcion="expediente sin nombre de persona/entidad en base de datos ni en Archidhu",
                    valor=nombre or number,
                )

            ubicacion = (
                ""
                if rules.ubicacion_vacia
                else "_".join(value for value in (carpeta_raw, caja_raw) if clean(value))
            )
            pos_doc_val: int | str = "" if rules.pos_doc_vacio else pos_doc_by_exp.get(exp_id, 0)
            pos_exp_val = pos_exp_by_exp.get(exp_id, 0)
            notas = (
                exp_resolver.value(exp_row, "observaciones")
                or self._first_nonempty(group, ("observaciones", "campo_5"))
            )
            raw_t_ini = exp_resolver.value(exp_row, "tomo_inicial")
            raw_t_fin = exp_resolver.value(exp_row, "tomo_final")
            if not raw_t_ini and not raw_t_fin:
                vol_nums = re.findall(r"\d+", exp_resolver.value(exp_row, "volumen"))
                raw_t_ini = vol_nums[0] if len(vol_nums) >= 1 else "1"
                raw_t_fin = vol_nums[1] if len(vol_nums) >= 2 else raw_t_ini
            tomo_inicial = raw_t_ini or "1"
            tomo_final = raw_t_fin or "1"

            codigo_subserie = as_number(rules.codigo_subserie or lote.subserie_codigo)
            id_archidhu = as_number(record.id_archidhu) if record else ""
            id_subserie_archidhu = as_number(
                (record.subserie_codigo if record else "") or lote.subserie_codigo
            )
            exp_rows.append(
                {
                    "id_expediente": as_number(exp_id),
                    "tipo_migracion": "NUEVO REGISTRO",
                    "fase_archivo": "GESTION",
                    "soporte_expediente": "FISICO",
                    "estado_expediente": "ACTIVO",
                    "frecuencia_consulta": "ALTA",
                    "unidad_conservacion": "CARPETA",
                    "codigo_subserie": codigo_subserie,
                    "nombre_subserie": lote.subserie_nombre,
                    "subserie_alias": lote.subserie_alias,
                    "numero_expediente": number,
                    "fecha_apertura": apertura,
                    "fecha_cierre": cierre,
                    "nombre_expediente": nombre,
                    "ubicacion_expediente": ubicacion,
                    "total_folios": int(group["_total_folios"].sum()),
                    "total_paginas": int(group["_total_paginas"].sum()),
                    "notas_expediente": notas,
                    "volumen": f"{tomo_inicial}{rules.volumen_sep}{tomo_final}",
                    "numero_caja": as_number(caja_raw) if clean(caja_raw).isdigit() else caja_raw,
                    "numero_identificacion": identificacion,
                    "numero_carpeta": as_number(carpeta_raw) if clean(carpeta_raw).isdigit() else carpeta_raw,
                    "lote": lote_label,
                    "int_caja": int_caja,
                    "int_carpeta": int_carpeta,
                    "pos_doc": pos_doc_val,
                    "id_archidhu": id_archidhu,
                    "id_subserie_archidhu": id_subserie_archidhu,
                }
            )

            for order, (_, row) in enumerate(group.iterrows(), start=1):
                doc_rows.append(
                    {
                        "id_expediente": as_number(exp_id),
                        "id_documento": as_number(row["_id_doc"]),
                        "id_carpeta": as_number(exp_id),
                        "nombre_expediente": nombre,
                        "descripcion_documento": row["_descripcion"],
                        "codigo_tipo_documental": row["_tipo_codigo"],
                        "descripcion_tipo_documental": row["_tipo_descripcion"],
                        "nombre_archivo": row["_archivo"] or f"{order:02d}-{clean(row['_tipo_descripcion']) or 'DOCUMENTO'}.pdf",
                        "orden_documento": order,
                        "size_archivo": row["_size"] if row["_size"] != "" else "",
                        "formato_archivo": file_extension(row["_archivo"]) or ".pdf",
                        "crc_archivo": row["_crc"],
                        "origen_documento": "FISICO",
                        "soporte_documento": "FISICO",
                        "estado_documento": "ACTIVO",
                        "total_folios": int(row["_total_folios"]),
                        "folio_inicial": int(row["_folio_ini"]),
                        "folio_final": int(row["_folio_fin"]),
                        "total_paginas": int(row["_total_paginas"]),
                        "pagina_inicial": int(row["_pag_ini"]),
                        "paginas_final": int(row["_pag_fin"]),
                        "fecha_documento": row["_fecha"],
                        "tipo_migracion": "NUEVO REGISTRO",
                        "int_caja": int_caja,
                        "int_carpeta": int_carpeta,
                        "numero_caja": caja_raw,
                        "numero_carpeta": carpeta_raw,
                        "numero_expediente": number,
                        "lote": lote_label,
                        "pos_exp": pos_exp_val,
                        "pos_doc": pos_doc_val,
                        "id_archidhu": id_archidhu,
                        "id_subserie_archidhu": id_subserie_archidhu,
                        "id_documento_archidhu": rules.id_documento_archidhu,
                        "_parsed": row["_parsed"],
                        "_archivo": row["_archivo"] or f"{order:02d}-{clean(row['_tipo_descripcion']) or 'DOCUMENTO'}.pdf",
                        "_caja_ruta": row["_parsed"].caja or str(int_caja or ""),
                        "_carpeta_ruta": row["_parsed"].carpeta or str(int_carpeta or ""),
                    }
                )
        return exp_rows, doc_rows

    @staticmethod
    def _has_person_name(nombre: str, number: str, identificacion: str) -> bool:
        """Verifica que el nombre del expediente contenga texto alfabético más allá del FUD o cédula."""
        remainder = clean(nombre)
        if not remainder:
            return False
        for token in (clean(number), clean(identificacion)):
            if token:
                remainder = re.sub(re.escape(token), " ", remainder, flags=re.IGNORECASE)
        return bool(re.search(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{2,}", remainder))

    def _apply_routes(
        self,
        doc_rows: list[dict[str, Any]],
        doc: pd.DataFrame,
        lote: LoteInfo,
        rules: Rules,
        style: str,
    ) -> list[dict[str, Any]]:
        for row in doc_rows:
            name = row.pop("_archivo")
            parsed = row.pop("_parsed")
            path_caja = row.pop("_caja_ruta")
            path_carpeta = row.pop("_carpeta_ruta")
            ruta = build_ruta_archivo(
                style=style,
                lote=lote,
                rules=rules,
                parsed=parsed,
                caja=path_caja,
                carpeta=path_carpeta,
                orden=int(row["orden_documento"]),
                archivo=name,
                values={
                    "int_caja": row.get("int_caja", ""),
                    "int_carpeta": row.get("int_carpeta", ""),
                    "numero_caja": row.get("numero_caja", ""),
                    "numero_carpeta": row.get("numero_carpeta", ""),
                    "numero_expediente": row.get("numero_expediente", ""),
                    "pos_exp": row.get("pos_exp", ""),
                },
                pos_exp=row.get("pos_exp"),
            )
            row["ruta_archivo"] = ruta
            row["ruta_completa"] = build_ruta_completa(ruta, name, rules=rules, lote=lote)
            row["ruta_real"] = build_ruta_completa(ruta, name, rules=rules, lote=lote)
        return doc_rows

    def _expedientes_by_id(self, exp: pd.DataFrame, resolver: ColumnResolver) -> dict[str, dict[str, Any]]:
        id_col = resolver.find("id_expediente")
        if not id_col:
            return {}
        unique = exp.drop_duplicates(subset=[id_col])
        return {clean_id(row[id_col]): row.to_dict() for _, row in unique.iterrows()}

    def _positions_in_box(self, doc: pd.DataFrame) -> dict[str, int]:
        """Posición del expediente dentro de la caja (columna POS_DOC)."""
        positions: dict[str, int] = {}
        for _, group in doc.groupby(["_lote_sort", "_caja_sort"], sort=False):
            ids = sorted(group["_id_exp"].unique(), key=lambda value: (to_int(value), value))
            positions.update({exp_id: idx for idx, exp_id in enumerate(ids, start=1)})
        return positions

    def _positions_in_folder(self, doc: pd.DataFrame) -> dict[str, int]:
        """Posición del expediente dentro de la carpeta (columna POS_EXP).

        La carpeta física se identifica por lote + caja + carpeta. Varias
        carpetas de una misma caja reinician la numeración en 1.
        """
        positions: dict[str, int] = {}
        for _, group in doc.groupby(["_lote_sort", "_caja_sort", "_carpeta_sort"], sort=False):
            ids = sorted(group["_id_exp"].unique(), key=lambda value: (to_int(value), value))
            positions.update({exp_id: idx for idx, exp_id in enumerate(ids, start=1)})
        return positions

    def _build_name(
        self,
        number: str,
        identificacion: str,
        exp_row: dict[str, Any],
        resolver: ColumnResolver,
        record: ArchidhuRecord | None,
        rules: Rules,
    ) -> str:
        if rules.preferir_nombre_archidhu and record and record.nombre_expediente:
            if self._has_person_name(record.nombre_expediente, number, identificacion):
                return record.nombre_expediente
        persona = join_nonempty(
            [
                resolver.value(exp_row, "nombres"),
                resolver.value(exp_row, "apellidos"),
            ],
            sep=" ",
        )
        if not persona:
            cand_arch = person_name_from_archidhu(record)
            if self._has_person_name(cand_arch, number, identificacion):
                persona = cand_arch
        if not persona:
            persona = resolver.value(exp_row, "nombre_declarante")
        formato = rules.nombre_expediente_formato
        if formato == "numero_identificacion_nombres":
            built = "_".join(value for value in (number, identificacion, persona) if clean(value)) if persona else ""
        elif formato == "numero_nombres_identificacion":
            built = " - ".join(value for value in (number, persona, identificacion) if clean(value)) if persona else ""
        elif formato == "identificacion_nombres":
            built = " - ".join(value for value in (identificacion, persona) if clean(value)) if persona else ""
        elif formato == "nombres_identificacion":
            built = " - ".join(value for value in (persona, identificacion) if clean(value)) if persona else ""
        elif formato in {"nombres", "nombres_apellidos", "nombres_completos"}:
            built = persona
        elif formato == "archidhu":
            built = record.nombre_expediente if record else ""
        else:
            built = ""
        return (
            built
            or (record.nombre_expediente if record else "")
            or resolver.value(exp_row, "nombre_expediente")
            or number
        )

    def _first_numeric_contact(self, group: pd.DataFrame) -> str:
        for field in ("campo_2", "campo_3", "campo_5", "observaciones"):
            for value in group[field] if field in group.columns else []:
                text = clean(value)
                if text.isdigit():
                    return text
        if "_descripcion" in group.columns:
            for value in group["_descripcion"]:
                for part in str(clean(value)).split(" - "):
                    tok = part.strip()
                    if tok.isdigit() and len(tok) >= 5:
                        return tok
        return ""

    def _first_nonempty(self, group: pd.DataFrame, fields: tuple[str, ...]) -> str:
        for field in fields:
            if field not in group.columns:
                continue
            for value in group[field]:
                text = clean(value)
                if text:
                    return text
        return ""

    # ------------------------------------------------------------------
    # Salidas auxiliares
    # ------------------------------------------------------------------
    def _write_sql(self, path: Path, numbers: dict[str, str], rules: Rules) -> None:
        self._write_sql_table(path, numbers, rules.sql_tabla)

    @staticmethod
    def _write_sql_table(path: Path, numbers: dict[str, str], table: str) -> None:
        unique = sorted({clean(value) for value in numbers.values() if clean(value)})
        if unique:
            escaped = [value.replace("'", "''") for value in unique]
            body = ",\n".join(f"'{value}'" for value in escaped)
        else:
            body = "NULL  /* sin numeros de expediente */"
        sql = (
            "WITH DocumentosUnicos AS (\n"
            "    SELECT fi.*,\n"
            "    ROW_NUMBER() OVER (PARTITION BY numero_expediente ORDER BY numero_expediente) AS numero_fila\n"
            f"    FROM {table} AS fi\n"
            "    WHERE numero_expediente IN (\n"
            f"{body}\n"
            "    )\n"
            ")\n"
            "SELECT * FROM DocumentosUnicos WHERE numero_fila = 1;\n"
        )
        path.write_text(sql, encoding="utf-8")

    def _build_stats(
        self,
        lote: LoteInfo,
        numbers: dict[str, str],
        doc: pd.DataFrame,
        doc_rows: list[dict[str, Any]],
        exp_rows: list[dict[str, Any]],
        qa: QACollector,
        output_path: Path,
        is_preliminar: bool = False,
    ) -> GenerationStats:
        cajas = sorted({to_int(row["int_caja"]) for row in exp_rows if to_int(row["int_caja"])})
        carpetas = {(to_int(row["int_caja"]), to_int(row["int_carpeta"])) for row in exp_rows}
        pending = len(qa.unique_expedientes(PENDIENTE_EXPORTACION))
        crc_count = sum(1 for value in doc["_crc"] if clean(value))
        return GenerationStats(
            id_lote=lote.id_lote,
            lote=lote.lote_nombre,
            serie=lote.serie_nombre,
            subserie=lote.subserie_nombre,
            caja_inicial=cajas[0] if cajas else "",
            caja_final=cajas[-1] if cajas else "",
            total_cajas=len(cajas),
            carpetas=len(carpetas),
            expedientes=len(exp_rows),
            imagenes=sum(int(row["total_paginas"]) for row in doc_rows),
            exportacion=f"{len(exp_rows)}/{len(exp_rows) + pending}",
            ocr_pdf="PRELIMINAR" if is_preliminar else f"{crc_count}/{len(doc)}",
            crc_size=crc_count,
            metadata=output_path.name,
            qa=len(qa.items),
            archidhu_no_cruzados=len(qa.unique_expedientes(NO_CRUZA_ARCHIDHU)),
            fechas_rellenadas=int(doc["_fechas_rellenadas"].iloc[0]) if len(doc) else 0,
            preliminar=is_preliminar,
        )


def generate(request: GenerationRequest, settings: Settings | None = None, log=None) -> GenerationResult:
    return MetadataGenerator(settings=settings, log=log).generate(request)


def generate_many(
    requests: list[GenerationRequest], settings: Settings | None = None, log=None
) -> list[GenerationResult]:
    return MetadataGenerator(settings=settings, log=log).generate_many(requests)

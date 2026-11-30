# -*- coding: utf-8 -*-
"""Fachada de compatibilidad del generador de metadata.

La implementación real vive en el paquete :mod:`archidhu_meta`. Este módulo
mantiene las funciones que usaba la primera versión de la interfaz para que los
scripts existentes sigan funcionando sin duplicar la lógica de negocio.
"""
from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from archidhu_meta import (
    SQL_KINDS,
    SQL_KINDS_INDEXAI,
    SQL_LABELS,
    GenerationRequest,
    GenerationResult,
    MetadataGenerator,
    apply_estados,
    apply_fuds,
    apply_lote,
    extract_fuds_from_files as _extract_fuds_from_files,
    load_settings,
    normalize_index_source,
    normalize_lotes,
    save_sql_template as _save_sql_template,
    sql_kinds_for,
    sql_templates_for as _sql_templates_for,
)
from archidhu_meta.archidhu import ArchidhuIndex, load_archidhu as _load_archidhu
from archidhu_meta.catalog import build_catalog, load_catalog as _load_catalog
from archidhu_meta.config import APP_DIR, CONFIG_PATH, Settings
from archidhu_meta.dates import parse_date as _parse_date
from archidhu_meta.io import (
    ColumnResolver,
    detect_template_style,
    read_table as _read_table,
    write_with_template as _write_with_template,
)
from archidhu_meta.models import ParsedPath
from archidhu_meta.pdfs import PdfRepository, crc32_file as _crc32_file, parse_ruta as _parse_ruta, split_pdf_roots
from archidhu_meta.text import (
    clean,
    clean_id,
    is_insercion_name,
    join_nonempty,
    last_number,
    norm,
    short_lote_name,
    to_int,
)

__all__ = [
    "APP_DIR",
    "CONFIG_PATH",
    "ArchidhuIndex",
    "ColumnResolver",
    "GenerationRequest",
    "GenerationResult",
    "MetadataGenerator",
    "PdfIndex",
    "SQL_KINDS",
    "SQL_KINDS_INDEXAI",
    "SQL_LABELS",
    "apply_estados",
    "apply_fuds",
    "apply_lote",
    "extract_fuds_from_files",
    "normalize_index_source",
    "normalize_lotes",
    "build_catalog",
    "clean_id",
    "col",
    "consolidate",
    "crc32_file",
    "detect_ruta_style",
    "find_column",
    "generate",
    "generate_many",
    "is_insercion_name",
    "join_fields",
    "load_archidhu",
    "load_catalog",
    "load_config",
    "load_settings",
    "norm",
    "num",
    "parse_date",
    "parse_ruta",
    "read_table",
    "save_sql_template",
    "short_lote_name",
    "split_pdf_roots",
    "sql_kinds_for",
    "sql_templates_for",
    "txt",
    "write_with_template",
]


# ---------------------------------------------------------------------------
# Compatibilidad de lectura y configuración
# ---------------------------------------------------------------------------
def load_config() -> dict[str, Any]:
    """Devuelve el JSON crudo de configuración que consume la interfaz."""
    return load_settings().raw


def sql_templates_for(
    id_subserie: str | int,
    id_lote: str | int | Iterable[str | int],
    fuds: Iterable[str] | None = None,
    config_path: str | Path | None = None,
    index_source: str | None = None,
) -> dict[str, str]:
    """Plantillas SQL con el lote, subserie, plataforma INDEX y FUDs aplicados."""
    return _sql_templates_for(
        load_settings(config_path),
        id_subserie,
        id_lote,
        fuds=fuds,
        index_source=index_source,
    )


def extract_fuds_from_files(
    id_subserie: str | int,
    lotes: Iterable[dict[str, Any]] | Iterable[int | str],
    documento_path: str | Path | None = None,
    expediente_path: str | Path | None = None,
    config_path: str | Path | None = None,
) -> list[str]:
    """Extrae los FUD/números de expediente desde los exports cargados en pantalla."""
    return _extract_fuds_from_files(
        load_settings(config_path),
        id_subserie,
        lotes,
        documento_path=documento_path,
        expediente_path=expediente_path,
    )


def save_sql_template(
    id_subserie: str | int,
    kind: str,
    sql: str,
    config_path: str | Path | None = None,
    index_source: str | None = None,
) -> Path:
    """Guarda una plantilla SQL editada para una subserie y plataforma INDEX."""
    return _save_sql_template(id_subserie, kind, sql, path=config_path, index_source=index_source)


def load_catalog(path: str | Path | None = None) -> pd.DataFrame:
    return _load_catalog(path)


def read_table(path: str | Path, required: Iterable[str] = ()) -> pd.DataFrame:
    return _read_table(path, required=required)


def find_column(df: pd.DataFrame, canonical: str, alias_map: dict) -> str | None:
    return ColumnResolver(df, alias_map).find(canonical)


def col(df: pd.DataFrame, canonical: str, alias_map: dict, default: Any = "") -> pd.Series:
    resolver = ColumnResolver(df, alias_map)
    if resolver.find(canonical) is None:
        return pd.Series([default] * len(df), index=df.index, dtype="object")
    return resolver.series(canonical, default)


def join_fields(row: pd.Series, fields: Iterable[str], sep: str = " - ") -> str:
    return join_nonempty((row.get(field) for field in fields), sep=sep)


def parse_date(value: Any, min_year: int):
    return _parse_date(value, min_year=min_year)


def txt(value: Any) -> str:
    return clean(value)


def num(value: Any, default: int = 0) -> int:
    return to_int(value, default=default)


# ---------------------------------------------------------------------------
# Compatibilidad de rutas y Archidhu
# ---------------------------------------------------------------------------
def parse_ruta(ruta: str, lote_hint: str = "") -> dict[str, Any]:
    parsed = _parse_ruta(ruta, lote_hint=lote_hint)
    return {
        "lote": parsed.lote,
        "caja": parsed.caja,
        "carpeta": parsed.carpeta,
        "archivo": parsed.archivo,
        "extra": list(parsed.extras),
    }


class PdfIndex:
    """Adaptador de la versión anterior sobre el repositorio nuevo."""

    def __init__(self, root: str | list[str] | tuple[str, ...]):
        self._repo = PdfRepository(root)

    def find(self, parsed: dict, ruta: str) -> str | None:
        info = self._repo.resolve(
            ParsedPath(
                lote=str(parsed.get("lote", "")),
                caja=str(parsed.get("caja", "")),
                carpeta=str(parsed.get("carpeta", "")),
                archivo=str(parsed.get("archivo", "")),
                extras=tuple(parsed.get("extra") or ()),
            ),
            ruta,
        )
        return str(info.path) if info else None


def crc32_file(path: str | Path) -> tuple[int, str]:
    return _crc32_file(path)


def load_archidhu(path: str | Path | None, alias: dict) -> dict[str, dict[str, str]]:
    index = _load_archidhu(path, alias)
    return {
        number: {
            "id_archidhu": record.id_archidhu,
            "nombre_expediente": record.nombre_expediente,
            "nombre_declarante": record.nombre_declarante,
            "id_subserie_archidhu": record.subserie_codigo,
            "numero_identificacion": record.numero_identificacion,
            "nombre_caja": record.nombre_caja,
            "numero_carpeta": record.numero_carpeta,
        }
        for number, record in index.records.items()
    }


def fuzzy_suggestions(number: str, candidates: list[str], limit: int = 3) -> list[str]:
    return ArchidhuIndex({value: None for value in candidates}).suggestions(number, limit=limit)


# ---------------------------------------------------------------------------
# Compatibilidad de escritura, generación y consolidación
# ---------------------------------------------------------------------------
def detect_ruta_style(template_path: str, alias_out: dict) -> str:
    return detect_template_style(template_path, alias_out)


def write_with_template(
    template_path: str,
    output_path: str,
    exp_rows: list[dict],
    doc_rows: list[dict],
    alias_out: dict,
) -> None:
    _write_with_template(template_path, output_path, exp_rows, doc_rows, alias_out)


def _result_to_dict(result: GenerationResult) -> dict[str, Any]:
    return {
        "metadata": str(result.metadata_path),
        "qa": str(result.qa_path),
        "sql": str(result.sql_path) if result.sql_path else "",
        "stats": result.stats.to_dict(),
        "qa_rows": [asdict(item) for item in result.qa_items],
    }


def generate(
    expediente_path: str,
    documento_path: str,
    id_lote: int,
    pdf_root: str | list[str] | tuple[str, ...] | None = None,
    template_path: str | None = None,
    output_path: str = "",
    archidhu_path: str | None = None,
    catalog_path: str | None = None,
    write_sql: bool = False,
    index_source: str = "INDEXGO",
    id_subserie_hint: int | None = None,
    lote_nombre_override: str = "",
    log=print,
) -> dict[str, Any]:
    """Mantiene la firma antigua y devuelve un diccionario equivalente."""
    request = GenerationRequest(
        expediente_path=expediente_path,
        documento_path=documento_path,
        id_lote=id_lote,
        pdf_root=pdf_root,
        template_path=template_path,
        output_path=output_path,
        archidhu_path=archidhu_path,
        catalog_path=catalog_path,
        write_sql=write_sql,
        index_source=index_source,
        id_subserie_hint=id_subserie_hint,
        lote_nombre_override=lote_nombre_override,
    )
    result = MetadataGenerator(settings=load_settings(), log=log).generate(request)
    return _result_to_dict(result)


def generate_many(
    expediente_path: str,
    documento_path: str,
    id_lotes: list[int],
    pdf_root: str | list[str] | tuple[str, ...] | None = None,
    template_path: str | None = None,
    output_dir: str = "",
    archidhu_path: str | None = None,
    catalog_path: str | None = None,
    consolidated_path: str | None = None,
    write_sql: bool = False,
    index_source: str = "INDEXGO",
    id_subserie_hint: int | None = None,
    log=print,
) -> list[dict[str, Any]]:
    """Genera varios lotes reutilizando catálogo, exports, Archidhu y el índice de PDFs."""
    only_consolidated = bool(consolidated_path and len(id_lotes) > 1)
    requests = [
        GenerationRequest(
            expediente_path=expediente_path,
            documento_path=documento_path,
            id_lote=id_lote,
            pdf_root=pdf_root,
            template_path=template_path,
            output_path=(
                consolidated_path
                if (consolidated_path and len(id_lotes) == 1)
                else os.path.join(output_dir, f"METADATA_LOTE_{id_lote}.xlsx")
            ),
            archidhu_path=archidhu_path,
            catalog_path=catalog_path,
            write_files=not only_consolidated,
            write_sql=write_sql,
            index_source=index_source,
            id_subserie_hint=id_subserie_hint,
        )
        for id_lote in id_lotes
    ]
    gen = MetadataGenerator(settings=load_settings(), log=log)
    results = gen.generate_many(requests)
    if only_consolidated and results:
        cons_res = gen.consolidate(results, consolidated_path, template_path=template_path, write_sql=write_sql)
        return [_result_to_dict(cons_res)]
    return [_result_to_dict(r) for r in results]


def consolidate(
    results: list[GenerationResult],
    output_path: str | Path,
    template_path: str | Path | None = None,
    log=print,
) -> dict[str, Any]:
    """Unifica una lista de GenerationResult en un único entregable Excel."""
    res = MetadataGenerator(settings=load_settings(), log=log).consolidate(
        results,
        output_path=output_path,
        template_path=template_path,
    )
    return _result_to_dict(res)

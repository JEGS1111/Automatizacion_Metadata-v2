# -*- coding: utf-8 -*-
"""Plantillas SQL reales y editables para exportar desde DBeaver (INDEXGO / INDEXAI) y Archidhu."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

from .config import CONFIG_PATH, Settings, normalize_index_source
from .io import ColumnResolver, read_table
from .text import clean, clean_id, norm, short_lote_name, to_int

SQL_KINDS: tuple[str, ...] = ("expediente", "documento", "fuds_puente", "archidhu")
SQL_KINDS_INDEXAI: tuple[str, ...] = ("expediente", "documento")
SQL_LABELS: dict[str, str] = {
    "expediente": "1. Expediente",
    "documento": "2. Documento",
    "fuds_puente": "3. Lista FUDs (puente)",
    "archidhu": "4. Archidhu",
}

EMPTY_FUDS_PLACEHOLDER = "NULL  /* sin FUDs: usa Rellenar desde Export antes de ejecutar */"

DEFAULT_SQL_TEMPLATES: dict[str, str] = {
    "expediente": """-- EXPEDIENTE · Basada en tu consulta real de base de datos
WITH FechasDocumentos AS (
    SELECT
        d.id_expediente,
        MIN(d.fecha_documento) AS FECHA_APERTURA,
        MAX(d.fecha_documento) AS FECHA_CIERRE
    FROM documento d
    INNER JOIN expediente e_fd ON e_fd.id = d.id_expediente
    WHERE d.fecha_documento IS NOT NULL
      AND d.estado <> {estado_eliminado}
      AND e_fd.id_lote IN ({lote})
    GROUP BY d.id_expediente
)
SELECT
    e.id,
    'NUEVO REGISTRO' AS TIPO_MIGRACION,
    'GESTION' AS FASE_ARCHIVO,
    'FISICO' AS SOPORTE_EXPEDIENTE,
    'ACTIVO' AS ESTADO_EXPEDIENTE,
    'ALTA' AS FRECUENCIA_CONSULTA,
    'CARPETA' AS UNIDAD_CONSERVACION,
    s.codigo AS CODIGO_SUBSERIE,
    s.nombre AS NOMBRE_SUBSERIE,
    -- Si tu tabla expediente incluye nombres/identificacion (ej. SRI), descomenta las 3 lineas siguientes:
    -- e.nombres AS NOMBRES,
    -- e.apellidos AS APELLIDOS,
    -- e.numero_identificacion AS NUMERO_IDENTIFICACION,
    fud_correcto.fud AS NUMERO_EXPEDIENTE,
    fd.FECHA_APERTURA,
    fd.FECHA_CIERRE,
    '' AS NOMBRE_EXPEDIENTE,
    '' AS UBICACION_EXPEDIENTE,
    '' AS TOTAL_FOLIOS,
    '' AS TOTAL_PAGINAS,
    '' AS NOTAS_EXPEDIENTE,
    CONCAT(e.tomo_inicial, ' - ', e.tomo_final) AS VOLUMEN,
    e.nombre_caja AS NUMERO_CAJA,
    e.nro_carpeta AS NUMERO_CARPETA,
    '' AS GEO_BODEGA,
    '' AS GEO_CUERPO,
    '' AS GEO_TORRE,
    '' AS GEO_PISO,
    '' AS REPOSITORIO,
    l.nombre AS LOTE,
    e.int_caja AS INT_CAJA,
    e.nro_carpeta AS INT_CARPETA,
    '' AS POS_DOC,
    '' AS ID_ARCHIDHU,
    e.id_lote AS ID_LOTE,
    e.estado AS ESTADO,
    e.tomo_inicial,
    e.tomo_final
FROM expediente e
INNER JOIN lote l ON e.id_lote = l.id
INNER JOIN subserie s ON l.id_subserie = s.id
LEFT JOIN FechasDocumentos fd ON e.id = fd.id_expediente
OUTER APPLY (
    SELECT TOP 1 d.campo_4 AS fud
    FROM documento d
    WHERE d.id_expediente = e.id
      AND d.estado <> {estado_eliminado}
      AND d.campo_4 IS NOT NULL
      AND d.campo_4 <> ''
    GROUP BY d.campo_4
    ORDER BY COUNT(*) DESC, MIN(d.id) ASC
) fud_correcto
WHERE l.id_subserie = {subserie}
  AND e.id_lote IN ({lote})
  AND e.estado <> {estado_eliminado};
""",
    "documento": """-- DOCUMENTO · Basada en tu consulta real de base de datos
SELECT
    e.id AS ID_EXPEDIENTE,
    d.id AS ID_DOCUMENTO,
    '' AS NOMBRE_EXPEDIENTE,
    CONCAT_WS(
        ' - ',
        NULLIF(LTRIM(RTRIM(d.observaciones)), ''),
        NULLIF(LTRIM(RTRIM(d.campo_2)), ''),
        NULLIF(LTRIM(RTRIM(d.campo_3)), '')
    ) AS DESCRIPCION_DOCUMENTO,
    t.codigo AS CODIGO_TIPO_DOCUMENTAL,
    t.alias AS DESCRIPCION_TIPO_DOCUMENTAL,
    d.ruta_exportado AS RUTA_ARCHIVO,
    '' AS NOMBRE_ARCHIVO,
    '' AS RUTA_COMPLETA,
    '' AS ORDEN_DOCUMENTO,
    '' AS SIZE_ARCHIVO,
    '' AS FORMATO_ARCHIVO,
    '' AS CRC_ARCHIVO,
    '' AS ORIGEN_DOCUMENTO,
    '' AS SOPORTE_DOCUMENTO,
    '' AS ESTADO_DOCUMENTO,
    '' AS TOTAL_FOLIOS,
    d.folio_final AS FOLIO_FINAL,
    d.folio_inicial AS FOLIO_INICIAL,
    '' AS TOTAL_PAGINAS,
    d.pagina_inicial AS PAGINA_INICIAL,
    d.pagina_final AS PAGINAS_FINAL,
    d.fecha_documento AS 'FECHA_DOCUMENTO(YYYY-MM-DD)',
    '' AS TIPO_MIGRACION,
    e.int_caja AS INT_CAJA,
    e.nro_carpeta AS INT_CARPETA,
    l.nombre AS LOTE,
    '' AS ID_DOCUMENTO_ARCHIDHU,
    e.id_lote AS ID_LOTE,
    d.estado AS ESTADO,
    d.observaciones,
    d.campo_1,
    d.campo_2,
    d.campo_3,
    d.campo_4,
    d.campo_5
FROM expediente e
INNER JOIN documento d ON e.id = d.id_expediente
INNER JOIN lote l ON e.id_lote = l.id
INNER JOIN tipologia t ON d.id_tipo_documental = t.id
WHERE e.id_lote IN ({lote})
  AND e.estado <> {estado_eliminado}
  AND d.estado <> {estado_eliminado};
""",
    "fuds_puente": """-- PASO PUENTE OPCIONAL (BD Captura) · Genera los FUDs con comillas para pegar en Archidhu
SELECT DISTINCT
    CONCAT(CHAR(39), LTRIM(RTRIM(d.campo_4)), CHAR(39), ',') AS FUD_PARA_ARCHIDHU
FROM expediente e
INNER JOIN documento d ON e.id = d.id_expediente
WHERE e.id_lote IN ({lote})
  AND e.estado <> {estado_eliminado}
  AND d.estado <> {estado_eliminado}
  AND d.campo_4 IS NOT NULL
  AND LTRIM(RTRIM(d.campo_4)) <> ''
ORDER BY 1;
""",
    "archidhu": """-- ARCHIDHU · Pega los FUDs en IN (...) o pulsa 'Rellenar IN (...) desde Export'
WITH DocumentosUnicos AS (
    SELECT
        fi.*,
        -- Lo ideal sería cambiar el ORDER BY por una fecha o ID (ej. ORDER BY fecha_creacion DESC)
        ROW_NUMBER() OVER (
            PARTITION BY numero_expediente
            ORDER BY numero_expediente
        ) AS numero_fila
    FROM uariv_concordia.dbo.fud_individual AS fi
    WHERE numero_expediente IN ({fuds})
)
SELECT *
FROM DocumentosUnicos
WHERE numero_fila = 1;
""",
}

INDEXAI_SQL_TEMPLATES: dict[str, str] = {
    "expediente": DEFAULT_SQL_TEMPLATES["expediente"].replace(
        "-- EXPEDIENTE · Basada en tu consulta real de base de datos",
        "-- INDEXAI · EXPEDIENTE (FUD Individual nuevo · no requiere cruce con Archidhu)",
        1,
    ),
    "documento": DEFAULT_SQL_TEMPLATES["documento"].replace(
        "-- DOCUMENTO · Basada en tu consulta real de base de datos",
        "-- INDEXAI · DOCUMENTO (FUD Individual nuevo · no requiere cruce con Archidhu)",
        1,
    ),
}


def sql_kinds_for(index_source: str | None = None) -> tuple[str, ...]:
    return SQL_KINDS_INDEXAI if normalize_index_source(index_source) == "INDEXAI" else SQL_KINDS


def normalize_lotes(lote: str | int | Iterable[str | int]) -> str:
    """Normaliza uno o varios IDs de lote como lista separada por comas ('32, 33')."""
    if isinstance(lote, (list, tuple, set)):
        raw = ",".join(str(x) for x in lote)
    else:
        raw = str(lote or "")
    nums = [n for n in re.findall(r"\d+", raw) if n]
    seen: list[str] = []
    for n in nums:
        if n not in seen:
            seen.append(n)
    return ", ".join(seen) if seen else "0"


def _series_templates(
    settings: Settings,
    id_subserie: str | int,
    index_source: str | None = None,
) -> dict[str, str]:
    """Devuelve las plantillas efectivas de una subserie y plataforma INDEX."""
    idx_src = normalize_index_source(index_source)
    kinds = sql_kinds_for(idx_src)
    base = INDEXAI_SQL_TEMPLATES if idx_src == "INDEXAI" else DEFAULT_SQL_TEMPLATES
    templates = {k: base[k] for k in kinds if k in base}
    try:
        rules = settings.merged_rules(id_subserie, 0, index_source=idx_src)
    except Exception:
        rules = {}
    key_name = "sql_templates_indexai" if idx_src == "INDEXAI" else "sql_templates"
    overrides = rules.get(key_name) or {}
    if isinstance(overrides, dict):
        for kind, sql in overrides.items():
            if kind in kinds and str(sql).strip():
                templates[kind] = str(sql)
    return templates


def apply_lote(
    sql: str,
    lote: str | int | Iterable[str | int],
    id_subserie: str | int | None = None,
) -> str:
    """Reemplaza {lote}, {subserie}, cláusulas IN (...) e igualdades id_lote = N."""
    lote_csv = normalize_lotes(lote)
    is_multi = "," in lote_csv
    text = str(sql).replace("{lote}", lote_csv)

    if id_subserie is not None and clean_id(id_subserie):
        sub_val = clean_id(id_subserie)
        text = text.replace("{subserie}", sub_val)
        text = re.sub(
            r"(?i)(\bid_subserie\s*=\s*)\d+",
            lambda m: f"{m.group(1)}{sub_val}",
            text,
        )

    text = re.sub(
        r"(?i)(\b(?:[a-z0-9_]+\.)?id_lote\s+IN\s*\()[^)]*(\))",
        lambda m: f"{m.group(1)}{lote_csv}{m.group(2)}",
        text,
    )
    text = re.sub(
        r"(?i)(\bl\.id\s+IN\s*\()[^)]*(\))",
        lambda m: f"{m.group(1)}{lote_csv}{m.group(2)}",
        text,
    )

    def _repl_eq(match: re.Match) -> str:
        col_expr = match.group(1)
        if is_multi:
            return f"{col_expr} IN ({lote_csv})"
        return f"{col_expr} = {lote_csv}"

    text = re.sub(
        r"(?i)(\b(?:[a-z0-9_]+\.)?id_lote)\s*=\s*\d+",
        _repl_eq,
        text,
    )
    return text


def _replace_numero_expediente_in(sql: str, replacement_body: str) -> str:
    """Reemplaza de forma segura el contenido dentro de numero_expediente IN (...) respetando paréntesis balanceados."""
    match = re.search(r"(?i)\bnumero_expediente\s+IN\s*\(", sql)
    if not match:
        return sql
    start_body = match.end()
    depth = 1
    in_quote = False
    pos = start_body
    n = len(sql)
    while pos < n and depth > 0:
        ch = sql[pos]
        if ch == "'":
            if in_quote and pos + 1 < n and sql[pos + 1] == "'":
                pos += 2
                continue
            in_quote = not in_quote
        elif not in_quote:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return sql[:start_body] + replacement_body + sql[pos:]
        pos += 1
    return sql


def apply_fuds(sql: str, fuds: Iterable[str]) -> str:
    """Inyecta una lista de números de expediente dentro del IN (...) de Archidhu."""
    unique = sorted({clean(x) for x in fuds if clean(x)})
    text = str(sql)
    if not unique:
        if "{fuds}" in text:
            return text.replace("{fuds}", EMPTY_FUDS_PLACEHOLDER)
        return _replace_numero_expediente_in(text, EMPTY_FUDS_PLACEHOLDER)
    escaped = [val.replace("'", "''") for val in unique]
    formatted = "\n        " + ",\n        ".join(f"'{val}'" for val in escaped) + "\n    "
    if "{fuds}" in text:
        return text.replace("{fuds}", formatted)
    return _replace_numero_expediente_in(text, formatted)


def apply_estados(sql: str, estado_eliminado: int | str = 999) -> str:
    """Inyecta el estado eliminado configurado en ``series.json``."""
    value = clean_id(estado_eliminado) or "999"
    text = str(sql).replace("{estado_eliminado}", value)
    return re.sub(
        r"(?i)(\bestado\s*<>\s*)\d+",
        lambda m: f"{m.group(1)}{value}",
        text,
    )


def templatize_sql(sql: str) -> str:
    """Restaura {lote}, {subserie}, {fuds} y {estado_eliminado} antes de guardar en series.json."""
    text = str(sql)
    text = re.sub(
        r"(?i)(\bid_subserie\s*=\s*)\d+",
        r"\g<1>{subserie}",
        text,
    )
    text = re.sub(
        r"(?i)(\b(?:[a-z0-9_]+\.)?id_lote\s+IN\s*\()\s*\d+(?:\s*,\s*\d+)*\s*(\))",
        r"\g<1>{lote}\g<2>",
        text,
    )
    text = re.sub(
        r"(?i)(\bl\.id\s+IN\s*\()\s*\d+(?:\s*,\s*\d+)*\s*(\))",
        r"\g<1>{lote}\g<2>",
        text,
    )
    text = re.sub(
        r"(?i)(\b(?:[a-z0-9_]+\.)?id_lote\s*=\s*)\d+",
        r"\g<1>{lote}",
        text,
    )
    text = _replace_numero_expediente_in(text, "{fuds}")
    text = re.sub(
        r"(?i)(\bestado\s*<>\s*)\d+",
        r"\g<1>{estado_eliminado}",
        text,
    )
    return text


def extract_fuds_from_files(
    settings: Settings,
    id_subserie: str | int,
    lotes: Iterable[dict[str, Any]] | Iterable[int | str],
    documento_path: str | Path | None = None,
    expediente_path: str | Path | None = None,
) -> list[str]:
    """Extrae los números de expediente/FUD desde el export según las reglas de la subserie."""
    items = list(lotes)
    lote_ids: set[int] = set()
    lote_names: set[str] = set()
    lote_name_ref: str | None = None
    for item in items:
        if isinstance(item, dict):
            lid = to_int(item.get("id_lote"), 0)
            if lid:
                lote_ids.add(lid)
            lname = clean(item.get("lote_nombre"))
            if lname:
                lote_names.add(norm(lname))
                lote_names.add(norm(short_lote_name(lname)))
                if lote_name_ref is None:
                    lote_name_ref = lname
        else:
            lid = to_int(item, 0)
            if lid:
                lote_ids.add(lid)

    rules = settings.merged_rules(
        id_subserie, next(iter(lote_ids), 0), lote_nombre=lote_name_ref
    )
    fud_field = str(rules.get("fud_campo") or "campo_4")
    num_field = str(rules.get("numero_campo") or fud_field)
    estado_eliminado = to_int(rules.get("estado_eliminado"), 999)
    origen = str(rules.get("numero_expediente_origen") or "fud").strip().lower()
    tipos_raw = rules.get("numero_documento_tipos") or ()
    doc_tipos = {clean_id(x) for x in tipos_raw if clean_id(x)}

    por_identificacion = origen in {
        "identificacion",
        "cedula",
        "numero_identificacion",
        "número_identificacion",
    }
    por_doc_tipo = origen in {"documento", "documento_tipo", "tipo_documento"}

    if por_identificacion:
        fields = ("numero_identificacion", "numero_expediente", fud_field, num_field)
        rutas = (expediente_path, documento_path)
    elif por_doc_tipo:
        fields = (num_field, fud_field, "numero_expediente")
        rutas = (documento_path, expediente_path)
    else:
        fields = (fud_field, num_field, "numero_expediente")
        rutas = (documento_path, expediente_path)
    fields = tuple(dict.fromkeys(field for field in fields if field))
    aliases = settings.alias_entrada
    required = set(sum(aliases.values(), []))

    def _filter_df(df, resolver: ColumnResolver):
        if not lote_ids and not lote_names:
            return df
        col_id = resolver.find("id_lote")
        if col_id is not None:
            return df[df[col_id].map(to_int).isin(lote_ids)]
        col_name = resolver.find("lote")
        if col_name is not None and lote_names:
            return df[
                df[col_name].map(
                    lambda v: norm(v) in lote_names or norm(short_lote_name(v)) in lote_names
                )
            ]
        return df

    found: set[str] = set()
    for candidate_path in rutas:
        if not candidate_path or not Path(candidate_path).is_file():
            continue
        df = read_table(candidate_path, required=required)
        resolver = ColumnResolver(df, aliases)
        df_sub = _filter_df(df, resolver)
        if resolver.has("estado"):
            st_col = resolver.find("estado")
            df_sub = df_sub[df_sub[st_col].map(to_int) != estado_eliminado]

        # En Órdenes de Pago (documento_tipo), priorizar únicamente los tipos documentales configurados (ej. 305/306)
        if por_doc_tipo and doc_tipos and resolver.has("codigo_tipo_documental"):
            t_col = resolver.find("codigo_tipo_documental")
            typed = df_sub[df_sub[t_col].map(clean_id).isin(doc_tipos)]
            if not typed.empty:
                df_sub = typed

        sub_res = ColumnResolver(df_sub.reset_index(drop=True), aliases)
        for field in fields:
            if sub_res.has(field):
                vals = [clean(v) for v in sub_res.series(field) if clean(v)]
                if vals:
                    found.update(vals)
                    break
        if found:
            break
    return sorted(found)


def sql_templates_for(
    settings: Settings,
    id_subserie: str | int,
    id_lote: str | int | Iterable[str | int],
    fuds: Iterable[str] | None = None,
    index_source: str | None = None,
) -> dict[str, str]:
    """Plantillas listas para copiar con subserie, lote(s), FUDs y estado eliminado aplicados."""
    idx_src = normalize_index_source(index_source)
    sub_val = clean_id(id_subserie) or "10"
    lote_ref = next(iter(re.findall(r"\d+", normalize_lotes(id_lote))), "0")
    try:
        estado = int(settings.merged_rules(sub_val, lote_ref, index_source=idx_src).get("estado_eliminado", 999))
    except (TypeError, ValueError):
        estado = 999
    rendered: dict[str, str] = {}
    for kind, sql in _series_templates(settings, sub_val, index_source=idx_src).items():
        step = apply_lote(sql, id_lote, id_subserie=sub_val)
        step = apply_estados(step, estado)
        if kind == "archidhu":
            step = apply_fuds(step, fuds or ())
        rendered[kind] = step
    return rendered


def save_sql_template(
    id_subserie: str | int,
    kind: str,
    sql: str,
    path: str | Path | None = None,
    index_source: str | None = None,
) -> Path:
    """Guarda una plantilla editada en ``series.json`` restaurando los marcadores dinámicos."""
    idx_src = normalize_index_source(index_source)
    if kind not in SQL_KINDS:
        raise ValueError(f"Tipo de consulta no válido: {kind}")
    config_path = Path(path or CONFIG_PATH)
    raw: dict[str, Any] = json.loads(config_path.read_text(encoding="utf-8"))
    key = str(id_subserie or "").strip()
    target = raw.setdefault("series", {}).setdefault(key, {}) if key else raw.setdefault("default", {})
    tpl_key = "sql_templates_indexai" if idx_src == "INDEXAI" else "sql_templates"
    templates = target.setdefault(tpl_key, {})
    if not isinstance(templates, dict):
        templates = {}
        target[tpl_key] = templates
    templates[kind] = templatize_sql(sql)
    config_path.write_text(
        json.dumps(raw, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return config_path

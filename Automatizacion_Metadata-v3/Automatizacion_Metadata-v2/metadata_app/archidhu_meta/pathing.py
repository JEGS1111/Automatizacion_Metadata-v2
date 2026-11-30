# -*- coding: utf-8 -*-
"""Construcción configurable de RUTA_ARCHIVO y RUTA_COMPLETA."""

from __future__ import annotations

from typing import Any

from .models import LoteInfo, ParsedPath
from .rules import Rules
from .text import clean, collapse_spaces, path_segment, short_lote_name


def _project_prefix(lote: LoteInfo, rules: Rules) -> str:
    if rules.prefijo_ruta:
        return path_segment(rules.prefijo_ruta)
    if lote.ruta_salida:
        last = path_segment(lote.ruta_salida.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1])
        if last and last.upper() not in {"EXPORTADOS", "EXPORTADOR", "INDEXGO", "INDEXAI", "SALIDAS"}:
            return last
    return path_segment(rules.proyecto or lote.proyecto_nombre or lote.subserie_alias)


def _lote_segment(lote: LoteInfo, rules: Rules) -> str:
    if rules.lote_ruta:
        return path_segment(rules.lote_ruta)
    if rules.lote_corto:
        return path_segment(short_lote_name(lote.lote_nombre))
    return path_segment(lote.lote_nombre)


def _join(parts: list[str]) -> str:
    return "/".join(part for part in (path_segment(p) for p in parts) if part)


def _render_structure(lote: LoteInfo, rules: Rules, parsed: ParsedPath) -> list[str]:
    structure = lote.estructura_exportacion or ""
    if not structure:
        return []
    mapping = {
        "lote.nombre": _lote_segment(lote, rules),
        "subserie.nombre": path_segment(lote.subserie_alias or lote.subserie_nombre),
        "proyecto.nombre": path_segment(rules.proyecto or lote.proyecto_nombre),
        "expediente.nombre_caja": path_segment(parsed.caja),
        "expediente.nombre_pdf": path_segment(parsed.carpeta),
    }
    result = []
    for segment in structure.replace("\\", "/").split("/"):
        token = segment.strip()
        if not token:
            continue
        if token.startswith("##-") or token.lower().endswith(".pdf"):
            continue
        result.append(mapping.get(token, path_segment(token)))
    return result


def build_ruta_archivo(
    style: str,
    lote: LoteInfo,
    rules: Rules,
    parsed: ParsedPath,
    caja: str,
    carpeta: str,
    orden: int,
    archivo: str,
    values: dict[str, Any] | None = None,
    pos_exp: int | str | None = None,
) -> str:
    """Devuelve el valor de RUTA_ARCHIVO según el estilo de la plantilla.

    En las plantillas con ``RUTA_REAL`` (FUD/GENERICA) el último segmento es la
    posición del expediente dentro de la carpeta (``POS_EXP``), no el orden del
    documento. ``pos_exp`` permite usar ese valor sin alterar ``orden``, que
    siguen usando las rutas ``custom`` de Órdenes.
    """
    style = (style or "carpeta").lower()
    if style == "auto":
        style = "carpeta"
    prefix = _project_prefix(lote, rules)
    base = [prefix, _lote_segment(lote, rules), clean(caja), clean(carpeta)]

    if style == "carpeta_orden":
        last = pos_exp if clean(pos_exp) else orden
        return _join(base + [str(last)])
    if style == "archivo":
        return _join(base + [archivo])
    if style == "estructura":
        return _join([prefix] + _render_structure(lote, rules, parsed))
    if style == "custom" and rules.ruta_archivo_formato:
        tokens: dict[str, Any] = {
            "proyecto": prefix,
            "lote": _lote_segment(lote, rules),
            "caja": clean(caja),
            "carpeta": clean(carpeta),
            "orden": str(orden),
            "archivo": archivo,
            "subserie": lote.subserie_alias or lote.subserie_nombre,
        }
        if values:
            tokens.update({key: clean(value) for key, value in values.items()})
        rendered = rules.ruta_archivo_formato.format_map(_SafeDict(tokens))
        return "/".join(part for part in rendered.replace("\\", "/").split("/") if part)
    return _join(base)


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def build_ruta_completa(
    ruta_archivo: str,
    nombre_archivo: str,
    rules: Rules | None = None,
    lote: LoteInfo | None = None,
) -> str:
    base_route = collapse_spaces(ruta_archivo).strip("/")
    if rules and rules.prefijo_ruta_completa:
        alt_prefix = path_segment(rules.prefijo_ruta_completa)
        cur_prefix = _project_prefix(lote, rules) if lote else path_segment(rules.prefijo_ruta)
        if cur_prefix and base_route.startswith(cur_prefix + "/"):
            base_route = alt_prefix + "/" + base_route[len(cur_prefix) + 1 :]
        elif cur_prefix and base_route == cur_prefix:
            base_route = alt_prefix
    return "/".join(part for part in (base_route, clean(nombre_archivo).strip("/")) if part)

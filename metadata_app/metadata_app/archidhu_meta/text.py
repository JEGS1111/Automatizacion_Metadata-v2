# -*- coding: utf-8 -*-
"""Normalización de texto, números y encabezados."""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Iterable

import pandas as pd


def is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in {"", "nan", "none", "nat", "null"}
    try:
        result = pd.isna(value)
    except (TypeError, ValueError):
        return False
    return bool(result) if isinstance(result, (bool,)) else False


def clean(value: Any) -> str:
    """Devuelve texto limpio; convierte NaN/None en cadena vacía."""
    if is_missing(value):
        return ""
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def clean_id(value: Any) -> str:
    """Limpia identificadores numéricos exportados como 123.0."""
    s = clean(value)
    if re.fullmatch(r"-?\d+\.0+", s):
        return s.split(".", 1)[0]
    return s


def as_number(value: Any) -> int | str:
    """Convierte IDs numéricos a int y conserva códigos alfanuméricos."""
    s = clean_id(value)
    return int(s) if s.isdigit() else s


def to_int(value: Any, default: int = 0) -> int:
    s = clean(value)
    if not s:
        return default
    try:
        return int(float(s.replace(",", "")))
    except ValueError:
        match = re.search(r"-?\d+", s)
        return int(match.group()) if match else default


def last_number(value: Any, default: int = 0) -> int:
    """Extrae el último grupo numérico de un código tipo CJ_SG_05_645_134211."""
    groups = re.findall(r"\d+", clean(value))
    return int(groups[-1]) if groups else default


def norm(value: Any) -> str:
    """Normaliza para comparar sin tildes, signos ni mayúsculas."""
    s = clean(value)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"\(YYYY-MM-DD\)", "", s, flags=re.I)
    s = re.sub(r"[^A-Z0-9]+", " ", s.upper())
    return re.sub(r"\s+", " ", s).strip()


def norm_header(value: Any) -> str:
    return norm(value)


def join_nonempty(values: Iterable[Any], sep: str = " - ") -> str:
    return sep.join(x for x in (clean(v) for v in values) if x)


def collapse_spaces(value: Any) -> str:
    return re.sub(r"\s+", " ", clean(value)).strip()


def strip_accents(value: Any) -> str:
    s = unicodedata.normalize("NFKD", clean(value))
    return s.encode("ascii", "ignore").decode("ascii")


def path_segment(value: Any) -> str:
    """Limpia un segmento de ruta sin cambiar su nombre real."""
    s = collapse_spaces(value)
    return s.strip(" /\\")


def file_extension(path: str) -> str:
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    if "." not in name:
        return ""
    return "." + name.rsplit(".", 1)[-1].lower()


def is_insercion_name(value: Any) -> bool:
    """Indica si el nombre del lote corresponde a una entrega de inserciones."""
    return "INSERCION" in norm(value)


def short_lote_name(value: Any) -> str:
    """Normaliza nombres como 'LOTE 17 INSERCIONES' o 'FUD 26 INSERCIONES' a 'LOTE 17' / 'LOTE 26'."""
    s = collapse_spaces(value)
    if not s:
        return ""
    stripped = re.sub(r"\bINSERCIONES?\b", "", s, flags=re.IGNORECASE)
    stripped = collapse_spaces(stripped).strip(" -_/")
    match = re.fullmatch(r"FUD\s+(\d+)", stripped, flags=re.IGNORECASE)
    if match:
        return f"LOTE {match.group(1)}"
    return stripped or s

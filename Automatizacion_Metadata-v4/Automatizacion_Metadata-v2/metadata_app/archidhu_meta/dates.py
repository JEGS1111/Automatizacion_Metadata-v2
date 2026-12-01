# -*- coding: utf-8 -*-
"""Conversión y depuración de fechas."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

from .text import clean, is_missing

DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%m/%d/%Y",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y%m%d",
)
EXCEL_EPOCH = datetime(1899, 12, 30)


def _from_excel_serial(value: float) -> datetime | None:
    if value <= 0 or value > 2958465:
        return None
    return EXCEL_EPOCH + timedelta(days=float(value))


def parse_date(value: Any, min_year: int = 2001, max_year: int | None = None) -> datetime | None:
    """Convierte fechas ISO, locales, seriales de Excel y datetime.

    Regla de negocio: fechas vacías, inválidas o con año menor al mínimo
    quedan como ``None`` para que luego se rellenen hacia abajo.
    """
    if is_missing(value):
        return None

    d: datetime | None = None
    if isinstance(value, datetime):
        d = value
    elif isinstance(value, date):
        d = datetime(value.year, value.month, value.day)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        d = _from_excel_serial(float(value))
    else:
        s = clean(value)
        if not s:
            return None
        if s.isdigit() and len(s) == 8:
            try:
                d = datetime.strptime(s, "%Y%m%d")
            except ValueError:
                d = None
        if d is None:
            for fmt in DATE_FORMATS:
                try:
                    d = datetime.strptime(s[:19], fmt)
                    break
                except ValueError:
                    continue
        if d is None:
            try:
                parsed = pd.to_datetime(s, errors="coerce", dayfirst=True)
                if pd.notna(parsed):
                    d = parsed.to_pydatetime()
            except (ValueError, TypeError, OverflowError):
                d = None

    if d is None:
        return None
    max_year = max_year or (datetime.now().year + 1)
    if d.year < min_year or d.year > max_year:
        return None
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


def iso(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d") if value else ""

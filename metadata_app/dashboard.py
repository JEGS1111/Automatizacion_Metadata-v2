# -*- coding: utf-8 -*-
"""Fachada del dashboard de seguimiento.

La persistencia real está en :mod:`archidhu_meta.dashboard`.
"""
from __future__ import annotations

from archidhu_meta.config import DASHBOARD_PATH as _DASHBOARD_PATH
from archidhu_meta.dashboard import (
    AUTO_COLUMNS,
    COLUMNS,
    MANUAL_COLUMNS,
    ensure,
    load,
    save,
    set_cell,
    upsert,
)

DASHBOARD_PATH = str(_DASHBOARD_PATH)

__all__ = [
    "AUTO_COLUMNS",
    "COLUMNS",
    "DASHBOARD_PATH",
    "MANUAL_COLUMNS",
    "ensure",
    "load",
    "save",
    "set_cell",
    "upsert",
]

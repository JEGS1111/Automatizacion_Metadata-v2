# -*- coding: utf-8 -*-
"""Persistencia del dashboard de seguimiento."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd

from .config import DASHBOARD_PATH
from .models import GenerationStats
from .text import clean, to_int

COLUMNS = [
    "ID_LOTE",
    "SERIE",
    "SUBSERIE",
    "LOTE/VIGENCIA",
    "FECHA ENTREGADA",
    "CAJA_INICIAL",
    "CAJA_FINAL",
    "TOTAL_CAJAS",
    "CARPETAS",
    "EXPEDIENTES",
    "IMAGENES",
    "EXPORTACION",
    "OCR/PDF",
    "CRC/SIZE",
    "METADATA",
    "PENDIENTES DE ENVIAR",
    "ENVIADAS A CARGAR",
    "CARGADAS EN ARCHIDHU",
    "ESTADO - OBSERVACIONES",
]

MANUAL_COLUMNS = [
    "FECHA ENTREGADA",
    "ENVIADAS A CARGAR",
    "CARGADAS EN ARCHIDHU",
    "ESTADO - OBSERVACIONES",
]

AUTO_COLUMNS = [column for column in COLUMNS if column not in MANUAL_COLUMNS and column != "ID_LOTE"]


def _path(path: str | Path | None) -> Path:
    return Path(path) if path else DASHBOARD_PATH


def ensure(path: str | Path | None = None) -> Path:
    destination = _path(path)
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(columns=COLUMNS).to_excel(destination, index=False)
    return destination


def load(path: str | Path | None = None) -> pd.DataFrame:
    destination = ensure(path)
    df = pd.read_excel(destination, dtype=str, keep_default_na=False)
    df.columns = [str(c).strip() for c in df.columns]
    for column in COLUMNS:
        if column not in df.columns:
            df[column] = ""
    return df[COLUMNS].fillna("")


def _atomic_save(df: pd.DataFrame, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(suffix=".xlsx", dir=str(destination.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        df.reindex(columns=COLUMNS).fillna("").to_excel(tmp, index=False)
        os.replace(tmp, destination)
    finally:
        tmp.unlink(missing_ok=True)
    return destination


def save(df: pd.DataFrame, path: str | Path | None = None) -> Path:
    return _atomic_save(df, ensure(path))


def _stats_dict(stats: GenerationStats | dict[str, Any]) -> dict[str, Any]:
    return stats.to_dict() if isinstance(stats, GenerationStats) else dict(stats)


def _recalculate_pending(df: pd.DataFrame, idx: int) -> None:
    expedientes = to_int(df.at[idx, "EXPEDIENTES"])
    enviadas = to_int(df.at[idx, "ENVIADAS A CARGAR"])
    df.at[idx, "PENDIENTES DE ENVIAR"] = str(max(expedientes - enviadas, 0))


def upsert(stats: GenerationStats | dict[str, Any], path: str | Path | None = None) -> Path:
    """Crea o actualiza la fila automática conservando las columnas manuales."""
    df = load(path)
    data = _stats_dict(stats)
    id_lote = clean(data.get("id_lote"))
    mask = df["ID_LOTE"].map(clean) == id_lote
    if mask.any():
        idx = int(df.index[mask][0])
    else:
        idx = len(df)
        new_row = {column: "" for column in COLUMNS}
        new_row["ID_LOTE"] = id_lote
        df = pd.concat([df, pd.DataFrame([new_row], columns=COLUMNS)], ignore_index=True)

    values = {
        "SERIE": data.get("serie", ""),
        "SUBSERIE": data.get("subserie", ""),
        "LOTE/VIGENCIA": data.get("lote", ""),
        "CAJA_INICIAL": data.get("caja_inicial", ""),
        "CAJA_FINAL": data.get("caja_final", ""),
        "TOTAL_CAJAS": data.get("total_cajas", ""),
        "CARPETAS": data.get("carpetas", ""),
        "EXPEDIENTES": data.get("expedientes", ""),
        "IMAGENES": data.get("imagenes", ""),
        "EXPORTACION": data.get("exportacion", ""),
        "OCR/PDF": data.get("ocr_pdf", ""),
        "CRC/SIZE": data.get("crc_size", ""),
        "METADATA": data.get("metadata", ""),
    }
    for column, value in values.items():
        df.at[idx, column] = clean(value)
    _recalculate_pending(df, idx)
    return save(df, path)


def set_cell(id_lote: str | int, column: str, value: Any, path: str | Path | None = None) -> Path:
    if column not in MANUAL_COLUMNS:
        raise ValueError(f"La columna {column!r} no es editable manualmente")
    df = load(path)
    mask = df["ID_LOTE"].map(clean) == clean(id_lote)
    if not mask.any():
        raise ValueError(f"No existe el lote {id_lote} en el dashboard")
    idx = int(df.index[mask][0])
    df.at[idx, column] = clean(value)
    if column == "ENVIADAS A CARGAR":
        _recalculate_pending(df, idx)
    return save(df, path)

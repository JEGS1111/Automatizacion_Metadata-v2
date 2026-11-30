# -*- coding: utf-8 -*-
"""Construcción y consulta del catálogo de lotes."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd

from .config import CATALOG_PATH, Settings, find_metas_dir, load_settings
from .models import LoteInfo
from .text import clean, norm, to_int

CATALOG_COLUMNS = [
    "id_lote",
    "lote_nombre",
    "lote_descripcion",
    "id_subserie",
    "subserie_codigo",
    "subserie_nombre",
    "subserie_alias",
    "id_serie",
    "serie_nombre",
    "serie_codigo",
    "proyecto_nombre",
    "estructura_exportacion",
    "ruta_salida",
]


def _find_source(source_dir: Path, filename: str) -> Path:
    direct = source_dir / filename
    if direct.exists():
        return direct
    wanted = filename.lower()
    for candidate in source_dir.glob("*"):
        if candidate.is_file() and candidate.name.lower() == wanted:
            return candidate
    raise FileNotFoundError(f"No encontré {filename} en {source_dir}")


def _read_source(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path, dtype=str, keep_default_na=False)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _project_score(project_name: str, texts: list[str]) -> float:
    pn = norm(project_name)
    if not pn:
        return 0
    best = 0.0
    for text in texts:
        tn = norm(text)
        if not tn:
            continue
        if pn == tn:
            best = max(best, 100.0)
        elif pn in tn:
            best = max(best, 80.0 + len(pn) / 100)
        elif tn in pn:
            best = max(best, 70.0 + len(tn) / 100)
        else:
            p_tokens = set(pn.split())
            t_tokens = set(tn.split())
            if p_tokens and t_tokens:
                overlap = len(p_tokens & t_tokens) / len(p_tokens | t_tokens)
                best = max(best, overlap * 50)
    return best


def _match_project(row: dict[str, Any], projects: list[dict[str, str]]) -> dict[str, str]:
    texts = [
        clean(row.get("subserie_nombre")),
        clean(row.get("subserie_alias")),
        clean(row.get("serie_nombre")),
    ]
    best: dict[str, str] = {}
    best_score = 0.0
    for project in projects:
        score = _project_score(project.get("proyecto_nombre", ""), texts)
        if score > best_score:
            best, best_score = project, score
    return best if best_score >= 40 else {}


def build_catalog(
    source_dir: str | Path | None = None,
    destination: str | Path | None = None,
    settings: Settings | None = None,
) -> Path:
    """Genera catalogo.xlsx desde LOTES, SUBSERIE, SERIE y PROYECTO."""
    cfg = settings or load_settings()
    source = Path(source_dir) if source_dir else cfg.source_dir()
    dest = Path(destination) if destination else CATALOG_PATH

    lotes = _read_source(_find_source(source, "LOTES.xlsx"))
    subseries = _read_source(_find_source(source, "SUBSERIE.xlsx"))
    series = _read_source(_find_source(source, "SERIE.xlsx"))
    projects = _read_source(_find_source(source, "PROYECTO.xlsx"))

    sub = subseries.rename(columns={
        "id": "id_subserie",
        "nombre": "subserie_nombre",
        "codigo": "subserie_codigo",
        "alias": "subserie_alias",
        "id_serie": "id_serie",
    })
    ser = series.rename(columns={
        "id": "id_serie",
        "nombre": "serie_nombre",
        "codigo": "serie_codigo",
    })
    pro = projects.rename(columns={
        "nombre": "proyecto_nombre",
        "estructura_exportacion": "estructura_exportacion",
        "ruta_salida": "ruta_salida",
    })[["proyecto_nombre", "estructura_exportacion", "ruta_salida"]]
    pro["proyecto_nombre"] = pro["proyecto_nombre"].map(clean)
    project_rows = pro.to_dict("records")

    cat = lotes.rename(columns={
        "id": "id_lote",
        "nombre": "lote_nombre",
        "descripcion": "lote_descripcion",
    })
    if "lote_nombre" not in cat.columns:
        cat["lote_nombre"] = cat.get("descripcion", "")
    cat["id_lote"] = cat["id_lote"].map(to_int)
    cat["id_subserie"] = cat["id_subserie"].map(to_int)
    for column in ("id_subserie", "id_serie"):
        if column in sub.columns:
            sub[column] = sub[column].map(to_int)
    if "id_serie" in ser.columns:
        ser["id_serie"] = ser["id_serie"].map(to_int)

    sub_cols = ["id_subserie", "subserie_codigo", "subserie_nombre", "subserie_alias", "id_serie"]
    ser_cols = ["id_serie", "serie_nombre", "serie_codigo"]
    cat = cat.merge(sub[[c for c in sub_cols if c in sub.columns]], on="id_subserie", how="left")
    cat = cat.merge(ser[[c for c in ser_cols if c in ser.columns]], on="id_serie", how="left")

    matched = cat.apply(lambda row: _match_project(row.to_dict(), project_rows), axis=1)
    cat["proyecto_nombre"] = matched.map(lambda item: item.get("proyecto_nombre", ""))
    cat["estructura_exportacion"] = matched.map(lambda item: item.get("estructura_exportacion", ""))
    cat["ruta_salida"] = matched.map(lambda item: item.get("ruta_salida", ""))

    for column in CATALOG_COLUMNS:
        if column not in cat.columns:
            cat[column] = ""
    cat = cat[CATALOG_COLUMNS].fillna("")
    cat = cat.sort_values(["serie_nombre", "subserie_nombre", "id_lote"], kind="stable").reset_index(drop=True)

    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(suffix=".xlsx", dir=str(dest.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        cat.to_excel(tmp, index=False)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def load_catalog(path: str | Path | None = None) -> pd.DataFrame:
    source = Path(path) if path else CATALOG_PATH
    if not source.exists():
        raise FileNotFoundError(f"No existe el catálogo: {source}. Ejecute build_catalog.py")
    df = pd.read_excel(source, dtype=str, keep_default_na=False)
    df.columns = [str(c).strip() for c in df.columns]
    for column in CATALOG_COLUMNS:
        if column not in df.columns:
            df[column] = ""
    return df[CATALOG_COLUMNS].fillna("")


def find_lote(catalog: pd.DataFrame, id_lote: int | str) -> LoteInfo:
    target = str(to_int(id_lote))
    rows = catalog[catalog["id_lote"].map(to_int).astype(str) == target]
    if rows.empty:
        raise ValueError(f"No existe el lote {id_lote} en el catálogo")
    row = rows.iloc[0]
    return LoteInfo(
        id_lote=to_int(row.get("id_lote")),
        lote_nombre=clean(row.get("lote_nombre")),
        id_subserie=to_int(row.get("id_subserie")),
        subserie_codigo=clean(row.get("subserie_codigo")),
        subserie_nombre=clean(row.get("subserie_nombre")),
        subserie_alias=clean(row.get("subserie_alias")) or clean(row.get("subserie_nombre")),
        serie_nombre=clean(row.get("serie_nombre")),
        proyecto_nombre=clean(row.get("proyecto_nombre")),
        estructura_exportacion=clean(row.get("estructura_exportacion")),
        ruta_salida=clean(row.get("ruta_salida")),
    )


def build(destination: str | None = None) -> str:
    """Compatibilidad con la versión anterior de build_catalog.py."""
    return str(build_catalog(destination=destination)) if destination else str(build_catalog())

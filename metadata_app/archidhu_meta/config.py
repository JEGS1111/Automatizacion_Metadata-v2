# -*- coding: utf-8 -*-
"""Configuración, rutas y localización de archivos fuente."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pandas as pd

from .text import clean, clean_id, is_insercion_name

APP_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = APP_DIR / "config" / "series.json"
CATALOG_PATH = APP_DIR / "catalogo.xlsx"
TEMPLATES_DIR = APP_DIR / "plantillas"
DASHBOARD_PATH = APP_DIR / "SEGUIMIENTO_METADATA.xlsx"
OUTPUT_DIR = APP_DIR / "salidas"


def normalize_index_source(value: str | None) -> str:
    """Devuelve 'INDEXAI' o 'INDEXGO' (por defecto)."""
    return "INDEXAI" if clean(value).upper() == "INDEXAI" else "INDEXGO"


def find_metas_dir() -> Path:
    """Busca la carpeta METAS sin fijar el nombre exacto de OneDrive."""
    candidates: list[Path] = []
    home = Path.home()
    for onedrive in home.glob("OneDrive*"):
        candidates.extend([onedrive / "Escritorio" / "METAS", onedrive / "Desktop" / "METAS"])
    candidates.extend([home / "Escritorio" / "METAS", home / "Desktop" / "METAS"])
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0] if candidates else home / "METAS"


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class Settings:
    """Configuración validada y combinación de reglas por subserie, INDEX, modalidad y lote."""

    def __init__(self, raw: dict[str, Any], path: Path | None = None):
        if "default" not in raw or "alias_entrada" not in raw or "alias_salida" not in raw:
            raise ValueError("series.json debe contener default, alias_entrada y alias_salida")
        self.raw = raw
        self.path = path or CONFIG_PATH
        self.default: dict[str, Any] = dict(raw["default"])
        self.subseries: dict[str, dict[str, Any]] = dict(raw.get("subseries") or raw.get("series") or {})
        self.lotes: dict[str, dict[str, Any]] = dict(raw.get("lotes") or {})
        self.alias_entrada: dict[str, list[str]] = dict(raw["alias_entrada"])
        self.alias_salida: dict[str, list[str]] = dict(raw["alias_salida"])
        self._lote_names_cache: dict[str, str] | None = None

    def _lookup_lote_name(self, id_lote: str) -> str:
        if not id_lote or id_lote == "0":
            return ""
        if self._lote_names_cache is None:
            mapping: dict[str, str] = {}
            if CATALOG_PATH.exists():
                try:
                    df = pd.read_excel(CATALOG_PATH, dtype=str, keep_default_na=False)
                    if "id_lote" in df.columns and "lote_nombre" in df.columns:
                        for _, row in df.iterrows():
                            mapping[clean_id(row.get("id_lote"))] = clean(row.get("lote_nombre"))
                except Exception:
                    mapping = {}
            self._lote_names_cache = mapping
        return self._lote_names_cache.get(id_lote, "")

    def merged_rules(
        self,
        id_subserie: int | str,
        id_lote: int | str,
        lote_nombre: str | None = None,
        force_insercion: bool | None = None,
        index_source: str | None = None,
    ) -> dict[str, Any]:
        sub_key = clean_id(id_subserie)
        lote_key = clean_id(id_lote)
        idx_src = normalize_index_source(index_source)

        rules = dict(self.default)
        sub_cfg = dict(self.subseries.get(sub_key, {}))
        modo_ins = sub_cfg.pop("modo_insercion", None)
        modo_nuevo = sub_cfg.pop("modo_nuevo", None)
        modo_indexai = sub_cfg.pop("modo_indexai", None)
        rules.update(sub_cfg)

        if idx_src == "INDEXAI":
            if isinstance(modo_indexai, dict):
                rules.update(modo_indexai)
            rules["insercion"] = False
            rules["cruzar_archidhu"] = False
        else:
            resolved_name = clean(lote_nombre) if lote_nombre is not None else self._lookup_lote_name(lote_key)
            is_ins = (
                force_insercion
                if force_insercion is not None
                else (is_insercion_name(resolved_name) if resolved_name else False)
            )
            if is_ins and isinstance(modo_ins, dict):
                rules.update(modo_ins)
            elif not is_ins and isinstance(modo_nuevo, dict):
                rules.update(modo_nuevo)

        rules.update(self.lotes.get(lote_key, {}))
        return rules

    def template_for(
        self,
        id_subserie: int | str,
        id_lote: int | str,
        lote_nombre: str | None = None,
        force_insercion: bool | None = None,
        index_source: str | None = None,
    ) -> Path:
        rules = self.merged_rules(
            id_subserie,
            id_lote,
            lote_nombre=lote_nombre,
            force_insercion=force_insercion,
            index_source=index_source,
        )
        name = str(rules.get("plantilla") or self.default.get("plantilla") or "GENERICA.xlsx")
        path = Path(name)
        return path if path.is_absolute() else TEMPLATES_DIR / path

    def source_dir(self) -> Path:
        configured = self.default.get("carpeta_fuentes") or self.raw.get("carpeta_fuentes")
        return Path(configured) if configured else find_metas_dir()


def load_settings(path: str | Path | None = None) -> Settings:
    config_path = Path(path) if path else CONFIG_PATH
    return Settings(_load_json(config_path), config_path)


def ensure_app_dirs() -> None:
    for directory in (APP_DIR, CONFIG_PATH.parent, TEMPLATES_DIR, OUTPUT_DIR):
        os.makedirs(directory, exist_ok=True)

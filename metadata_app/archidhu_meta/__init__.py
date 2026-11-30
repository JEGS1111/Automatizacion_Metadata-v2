# -*- coding: utf-8 -*-
"""Núcleo del generador de metadata para Archidhu."""

from .config import Settings, load_settings
from .generator import MetadataGenerator, generate, generate_many
from .models import GenerationRequest, GenerationResult, GenerationStats, QAItem
from .sql_templates import (
    SQL_KINDS,
    SQL_LABELS,
    apply_fuds,
    apply_lote,
    extract_fuds_from_files,
    normalize_lotes,
    save_sql_template,
    sql_templates_for,
)

__all__ = [
    "Settings",
    "load_settings",
    "MetadataGenerator",
    "generate",
    "generate_many",
    "GenerationRequest",
    "GenerationResult",
    "GenerationStats",
    "QAItem",
    "SQL_KINDS",
    "SQL_LABELS",
    "apply_fuds",
    "apply_lote",
    "extract_fuds_from_files",
    "normalize_lotes",
    "save_sql_template",
    "sql_templates_for",
]

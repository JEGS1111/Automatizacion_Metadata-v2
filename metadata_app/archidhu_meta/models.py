# -*- coding: utf-8 -*-
"""Modelos de datos compartidos por el generador."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class LoteInfo:
    id_lote: int
    lote_nombre: str
    id_subserie: int
    subserie_codigo: str
    subserie_nombre: str
    subserie_alias: str
    serie_nombre: str
    proyecto_nombre: str
    estructura_exportacion: str
    ruta_salida: str


@dataclass(frozen=True)
class ParsedPath:
    lote: str = ""
    caja: str = ""
    carpeta: str = ""
    archivo: str = ""
    extras: tuple[str, ...] = ()


@dataclass(frozen=True)
class ArchidhuRecord:
    numero_expediente: str
    id_archidhu: str = ""
    nombre_expediente: str = ""
    nombre_declarante: str = ""
    subserie_codigo: str = ""
    numero_identificacion: str = ""
    nombre_caja: str = ""
    numero_carpeta: str = ""


@dataclass(frozen=True)
class PdfInfo:
    path: Path
    size: int
    crc32: str


@dataclass
class GenerationStats:
    id_lote: int
    lote: str
    serie: str
    subserie: str
    caja_inicial: int | str = ""
    caja_final: int | str = ""
    total_cajas: int = 0
    carpetas: int = 0
    expedientes: int = 0
    imagenes: int = 0
    exportacion: str = ""
    ocr_pdf: str = ""
    crc_size: int = 0
    metadata: str = ""
    qa: int = 0
    archidhu_no_cruzados: int = 0
    fechas_rellenadas: int = 0
    preliminar: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class QAItem:
    tipo: str
    id_lote: int | str = ""
    id_expediente: str = ""
    id_documento: str = ""
    descripcion: str = ""
    valor: str = ""


@dataclass(frozen=True)
class GenerationRequest:
    expediente_path: str
    documento_path: str
    id_lote: int
    pdf_root: str | tuple[str, ...] | list[str] | None = None
    template_path: str | None = None
    output_path: str = ""
    archidhu_path: str | None = None
    catalog_path: str | None = None
    write_files: bool = True
    write_sql: bool = False
    index_source: str = "INDEXGO"
    id_subserie_hint: int | None = None
    lote_nombre_override: str = ""


@dataclass
class GenerationResult:
    metadata_path: Path
    qa_path: Path
    sql_path: Path | None
    stats: GenerationStats
    qa_items: list[QAItem] = field(default_factory=list)
    exp_rows: list[dict[str, Any]] = field(default_factory=list)
    doc_rows: list[dict[str, Any]] = field(default_factory=list)
    numbers: dict[str, str] = field(default_factory=dict)
    template_path: Path | None = None
    sql_tabla: str = "uariv_concordia.dbo.fud_individual"

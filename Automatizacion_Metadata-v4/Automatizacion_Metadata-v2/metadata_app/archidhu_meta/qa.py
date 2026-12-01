# -*- coding: utf-8 -*-
"""Hallazgos de calidad y escritura del archivo QA."""

from __future__ import annotations

import os
import tempfile
from collections import Counter
from pathlib import Path

import pandas as pd

from .models import QAItem
from .text import clean

QA_COLUMNS = ["TIPO", "ID_LOTE", "ID_EXPEDIENTE", "ID_DOCUMENTO", "DESCRIPCION", "VALOR"]

DOCUMENTO_ELIMINADO = "DOCUMENTO_ELIMINADO"
EXPEDIENTE_ELIMINADO = "EXPEDIENTE_ELIMINADO"
PENDIENTE_EXPORTACION = "PENDIENTE_EXPORTACION"
SIN_RUTA_EXPORTADO = "SIN_RUTA_EXPORTADO"
SIN_COLUMNA_RUTA = "SIN_COLUMNA_RUTA"
PDF_NO_ENCONTRADO = "PDF_NO_ENCONTRADO"
CRC_DIFERENTE = "CRC_DIFERENTE"
CRC_INVALIDO = "CRC_INVALIDO"
FECHA_DEPURADA = "FECHA_DEPURADA"
FECHA_RELLENADA_OTRO_EXPEDIENTE = "FECHA_RELLENADA_OTRO_EXPEDIENTE"
RANGO_INVERTIDO = "RANGO_INVERTIDO"
TOTALES_INCOHERENTES = "TOTALES_INCOHERENTES"
RATIO_FOLIO_PAGINA = "RATIO_FOLIO_PAGINA"
FUD_EMPATE = "FUD_EMPATE"
FUD_VACIO = "FUD_VACIO"
FUD_DUPLICADO_EN_LOTE = "FUD_DUPLICADO_EN_LOTE"
SECUENCIA_PAGINAS_ROTA = "SECUENCIA_PAGINAS_ROTA"
FOLIO_REPETIDO = "FOLIO_REPETIDO"
SIN_NOMBRE_PERSONA = "SIN_NOMBRE_PERSONA"
NO_CRUZA_ARCHIDHU = "NO_CRUZA_ARCHIDHU"
SUGERENCIA_ARCHIDHU = "SUGERENCIA_ARCHIDHU"
SUBSERIE_ARCHIDHU_DIFERENTE = "SUBSERIE_ARCHIDHU_DIFERENTE"
ESTADO_NO_ESPERADO = "ESTADO_NO_ESPERADO"


class QACollector:
    def __init__(self, id_lote: int | str, omitted_types: set[str] | tuple[str, ...] | list[str] = ()):
        self.id_lote = id_lote
        self.omitted_types: set[str] = {clean(t).upper() for t in omitted_types if clean(t)}
        self.items: list[QAItem] = []

    def add(
        self,
        tipo: str,
        id_expediente: object = "",
        id_documento: object = "",
        descripcion: str = "",
        valor: object = "",
    ) -> None:
        if clean(tipo).upper() in self.omitted_types:
            return
        self.items.append(
            QAItem(
                tipo=tipo,
                id_lote=self.id_lote,
                id_expediente=clean(id_expediente),
                id_documento=clean(id_documento),
                descripcion=descripcion,
                valor=clean(valor),
            )
        )

    def extend(self, items: list[QAItem]) -> None:
        self.items.extend(items)

    def count(self, tipo: str) -> int:
        return sum(1 for item in self.items if item.tipo == tipo)

    def unique_expedientes(self, tipo: str) -> set[str]:
        return {item.id_expediente for item in self.items if item.tipo == tipo and item.id_expediente}

    def summary(self) -> dict[str, int]:
        return dict(Counter(item.tipo for item in self.items))

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "TIPO": item.tipo,
                    "ID_LOTE": item.id_lote,
                    "ID_EXPEDIENTE": item.id_expediente,
                    "ID_DOCUMENTO": item.id_documento,
                    "DESCRIPCION": item.descripcion,
                    "VALOR": item.valor,
                }
                for item in self.items
            ],
            columns=QA_COLUMNS,
        )

    def write(self, path: str | Path) -> Path:
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(suffix=".xlsx", dir=str(destination.parent))
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            self.to_frame().to_excel(tmp, index=False)
            os.replace(tmp, destination)
        finally:
            tmp.unlink(missing_ok=True)
        return destination

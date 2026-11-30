# -*- coding: utf-8 -*-
"""Lectura de exports y escritura de libros con plantilla."""

from __future__ import annotations

import csv
import os
import tempfile
from copy import copy
from pathlib import Path
from typing import Any, Iterable

import openpyxl
import pandas as pd
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter

from .text import clean, norm_header

SHEET_ALIASES = {
    "expediente": ("EXPEDIENTE", "EXPEDIENTES"),
    "documento": ("DOCUMENTO", "DOCUMENTOS"),
}


def _read_csv(path: Path) -> pd.DataFrame:
    last_error: Exception | None = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return pd.read_csv(
                path,
                dtype=str,
                keep_default_na=False,
                sep=None,
                engine="python",
                encoding=encoding,
            )
        except (UnicodeDecodeError, pd.errors.ParserError) as exc:
            last_error = exc
    if last_error:
        raise last_error
    raise ValueError(f"No se pudo leer CSV: {path}")


def _score_headers(df: pd.DataFrame, required: set[str]) -> int:
    if not required:
        return len(df.columns)
    headers = {norm_header(c) for c in df.columns}
    return len(headers & required)


def read_table(path: str | Path, required: Iterable[str] = ()) -> pd.DataFrame:
    """Lee Excel/CSV y elige la hoja que contiene las columnas esperadas."""
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"No existe el archivo: {source}")
    suffix = source.suffix.lower()
    required_norm = {norm_header(x) for x in required if str(x).strip()}

    if suffix in {".csv", ".txt", ".tsv"}:
        df = _read_csv(source)
        sheet_name = ""
    elif suffix in {".xlsx", ".xlsm"}:
        excel = pd.ExcelFile(source)
        try:
            best_name = excel.sheet_names[0]
            best_score = -1
            for name in excel.sheet_names:
                sample = pd.read_excel(
                    excel,
                    sheet_name=name,
                    nrows=10,
                    dtype=str,
                    keep_default_na=False,
                )
                score = _score_headers(sample, required_norm)
                if score > best_score:
                    best_name, best_score = name, score
            df = pd.read_excel(
                excel,
                sheet_name=best_name,
                dtype=str,
                keep_default_na=False,
            )
            sheet_name = best_name
        finally:
            excel.close()
    else:
        raise ValueError(f"Formato no soportado: {source.suffix}. Use .xlsx, .xlsm o .csv")

    df.columns = [str(c).strip() for c in df.columns]
    df = df.dropna(how="all").reset_index(drop=True)
    df.attrs["sheet_name"] = sheet_name
    df.attrs["source"] = str(source)
    return df


class ColumnResolver:
    """Resuelve nombres canónicos contra encabezados reales del export."""

    def __init__(self, df: pd.DataFrame, aliases: dict[str, list[str]]):
        self.df = df
        self.aliases = aliases
        self.columns: dict[str, str] = {}
        normalized = {col: norm_header(col) for col in df.columns}
        self._by_norm = {value: col for col, value in normalized.items()}
        for canonical, names in aliases.items():
            target = norm_header(canonical)
            found = next((col for col, n in normalized.items() if n == target), None)
            if found is None:
                wanted = {norm_header(a) for a in names}
                found = next((col for col, n in normalized.items() if n in wanted), None)
            if found is not None:
                self.columns[canonical] = found

    def find(self, canonical: str) -> str | None:
        if canonical in self.columns:
            return self.columns[canonical]
        # Permite campos que no están en el alias map, por ejemplo campo_4.
        return self._by_norm.get(norm_header(canonical))

    def has(self, canonical: str) -> bool:
        return self.find(canonical) is not None

    def series(self, canonical: str, default: str = "") -> pd.Series:
        column = self.find(canonical)
        if column is None:
            return pd.Series([default] * len(self.df), index=self.df.index, dtype="object")
        return self.df[column].map(clean)

    def value(self, row: pd.Series, field: str) -> str:
        column = self.find(field)
        if column is None:
            column = next((c for c in self.df.columns if norm_header(c) == norm_header(field)), None)
        return clean(row.get(column, "")) if column else ""


def resolve_output_header(header: Any, aliases: dict[str, list[str]]) -> str | None:
    target = norm_header(header)
    for canonical, names in aliases.items():
        if target == norm_header(canonical):
            return canonical
    for canonical, names in aliases.items():
        if target in {norm_header(n) for n in names}:
            return canonical
    return None


def detect_template_style(template_path: str | Path, aliases: dict[str, list[str]]) -> str:
    """Detecta si la plantilla usa RUTA_REAL (carpeta/orden) o RUTA_COMPLETA."""
    try:
        wb = openpyxl.load_workbook(template_path, read_only=True, data_only=False)
    except (OSError, ValueError):
        return "carpeta"
    canonicals: set[str] = set()
    try:
        for ws in wb.worksheets:
            for row in ws.iter_rows(min_row=1, max_row=5, values_only=True):
                for value in row:
                    canonical = resolve_output_header(value, aliases)
                    if canonical:
                        canonicals.add(canonical)
    finally:
        wb.close()
    if "ruta_real" in canonicals and "ruta_completa" not in canonicals:
        return "carpeta_orden"
    if "ruta_completa" in canonicals:
        return "carpeta"
    if "ruta_archivo" in canonicals:
        # Plantillas como SRI u Órdenes guardan la ruta completa del PDF
        # directamente en RUTA_ARCHIVO y no tienen RUTA_COMPLETA/RUTA_REAL.
        return "archivo"
    return "carpeta"


def _sheet_kind(title: str, headers: list[Any]) -> str | None:
    low = title.strip().lower()
    if low in {x.lower() for x in SHEET_ALIASES["expediente"]}:
        return "expediente"
    if low in {x.lower() for x in SHEET_ALIASES["documento"]}:
        return "documento"
    headers_norm = {norm_header(h) for h in headers}
    if "NUMERO EXPEDIENTE" in headers_norm or "NOMBRE EXPEDIENTE" in headers_norm:
        return "expediente"
    if "RUTA ARCHIVO" in headers_norm or "NOMBRE ARCHIVO" in headers_norm:
        return "documento"
    return None


def _find_header_row(ws, aliases: dict[str, list[str]]) -> int:
    best_row, best_score = 1, -1
    for row_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=min(ws.max_row, 30), values_only=True), start=1):
        score = sum(1 for value in row if resolve_output_header(value, aliases))
        if score > best_score:
            best_row, best_score = row_idx, score
    return best_row


def _atomic_save(wb: openpyxl.Workbook, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(suffix=destination.suffix, dir=str(destination.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        wb.save(tmp)
        os.replace(tmp, destination)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def write_with_template(
    template_path: str | Path,
    output_path: str | Path,
    expediente_rows: list[dict[str, Any]],
    documento_rows: list[dict[str, Any]],
    aliases: dict[str, list[str]],
) -> None:
    """Escribe los datos conservando estructura, estilos y anchos de la plantilla."""
    template = Path(template_path)
    destination = Path(output_path)
    if not template.exists():
        raise FileNotFoundError(f"No existe la plantilla: {template}")

    wb = openpyxl.load_workbook(template)
    try:
        for ws in wb.worksheets:
            header_row = _find_header_row(ws, aliases)
            headers = [ws.cell(row=header_row, column=c).value for c in range(1, ws.max_column + 1)]
            kind = _sheet_kind(ws.title, headers)
            if kind == "expediente":
                rows = expediente_rows
            elif kind == "documento":
                rows = documento_rows
            else:
                continue
            if not rows and ws.max_row <= header_row:
                continue

            mapping: list[tuple[int, str, str]] = []
            for col_idx, header in enumerate(headers, start=1):
                canonical = resolve_output_header(header, aliases)
                if canonical:
                    mapping.append((col_idx, canonical, str(header)))

            # Si la plantilla trae una fila de muestra, se usa como molde.
            # Si solo trae encabezados, no se copia el estilo del encabezado
            # a los datos (quedarían en negrita/rellenos).
            has_sample = ws.max_row > header_row
            style_row = header_row + 1 if has_sample else None
            style_cells = (
                {c: copy(ws.cell(row=style_row, column=c)._style) for c in range(1, len(headers) + 1)}
                if style_row
                else {}
            )
            row_height = ws.row_dimensions[style_row].height if style_row else None

            if has_sample:
                ws.delete_rows(header_row + 1, ws.max_row - header_row)

            date_alignment = Alignment(horizontal="center")
            for row_num, data in enumerate(rows, start=header_row + 1):
                for col_idx, canonical, header in mapping:
                    value = data.get(canonical, "")
                    if value is None:
                        value = ""
                    cell = ws.cell(row=row_num, column=col_idx, value=value)
                    if style_cells:
                        cell._style = copy(style_cells.get(col_idx, cell._style))
                    if canonical in {"fecha_documento", "fecha_apertura", "fecha_cierre"}:
                        cell.number_format = "yyyy-mm-dd;@"
                        cell.alignment = date_alignment
                    elif canonical == "crc_archivo":
                        cell.number_format = "@"
                        cell.value = clean(value)
                if row_height:
                    ws.row_dimensions[row_num].height = row_height

            if mapping:
                last_col = get_column_letter(max(c for c, _, _ in mapping))
                ws.auto_filter.ref = f"A{header_row}:{last_col}{max(header_row, ws.max_row)}"
        _atomic_save(wb, destination)
    finally:
        wb.close()

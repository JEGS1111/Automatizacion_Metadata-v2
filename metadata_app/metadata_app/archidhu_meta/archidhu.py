# -*- coding: utf-8 -*-
"""Cruce con la data exportada de Archidhu."""

from __future__ import annotations

import difflib
from pathlib import Path

from .io import ColumnResolver, read_table
from .models import ArchidhuRecord
from .text import clean, clean_id


class ArchidhuIndex:
    def __init__(self, records: dict[str, ArchidhuRecord]):
        self.records = records
        self.numbers = list(records)

    def get(self, numero: str) -> ArchidhuRecord | None:
        return self.records.get(clean_id(numero))

    def suggestions(self, numero: str, limit: int = 3) -> list[str]:
        number = clean_id(numero)
        if not number:
            return []
        found = difflib.get_close_matches(number, self.numbers, n=limit, cutoff=0.8)
        variants = {number.zfill(len(number) + 1), number.lstrip("0"), "0" + number}
        for variant in variants:
            if variant in self.records and variant not in found:
                found.append(variant)
        return found[:limit]


def load_archidhu(path: str | Path | None, aliases: dict[str, list[str]]) -> ArchidhuIndex:
    if not path:
        return ArchidhuIndex({})
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"No existe la data de Archidhu: {source}")
    df = read_table(source, required=sum(aliases.values(), []))
    resolver = ColumnResolver(df, aliases)
    if not resolver.has("numero_expediente"):
        raise ValueError("La data de Archidhu no tiene columna numero_expediente")

    numbers = resolver.series("numero_expediente")
    ids = resolver.series("id_archidhu")
    names = resolver.series("nombre_expediente")
    declarants = resolver.series("nombre_declarante")
    subseries = resolver.series("id_subserie_archidhu")
    identifications = resolver.series("numero_identificacion")
    boxes = resolver.series("nombre_caja")
    folders = resolver.series("numero_carpeta")

    records: dict[str, ArchidhuRecord] = {}
    for idx, raw_number in enumerate(numbers):
        number = clean_id(raw_number)
        if not number or number in records:
            continue
        records[number] = ArchidhuRecord(
            numero_expediente=number,
            id_archidhu=clean_id(ids.iloc[idx]),
            nombre_expediente=clean(names.iloc[idx]),
            nombre_declarante=clean(declarants.iloc[idx]),
            subserie_codigo=clean(subseries.iloc[idx]),
            numero_identificacion=clean_id(identifications.iloc[idx]),
            nombre_caja=clean(boxes.iloc[idx]),
            numero_carpeta=clean(folders.iloc[idx]),
        )
    return ArchidhuIndex(records)


def person_name_from_archidhu(record: ArchidhuRecord | None) -> str:
    if record is None:
        return ""
    if record.nombre_declarante:
        return record.nombre_declarante
    name = record.nombre_expediente
    if " - " in name:
        return name.split(" - ", 1)[1].strip()
    return name

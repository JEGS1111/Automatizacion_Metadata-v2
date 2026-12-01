# -*- coding: utf-8 -*-
"""Resolución de PDFs en una o varias carpetas, tamaño y CRC32."""

from __future__ import annotations

import os
import re
import zlib
from pathlib import Path
from typing import Callable, Iterable

from .models import ParsedPath, PdfInfo
from .text import clean, norm, short_lote_name


def split_pdf_roots(roots: str | Path | Iterable[str | Path] | None) -> list[Path]:
    """Convierte una ruta, cadena separada por ';' o lista de rutas en lista única de Paths."""
    if roots is None:
        return []
    raw_items: list[str | Path] = []
    if isinstance(roots, Path):
        raw_items = [roots]
    elif isinstance(roots, str):
        for chunk in re.split(r"[;\r\n]+", roots):
            cleaned = chunk.strip().strip('"')
            if cleaned:
                raw_items.append(cleaned)
    else:
        for item in roots:
            if isinstance(item, str):
                for chunk in re.split(r"[;\r\n]+", item):
                    cleaned = chunk.strip().strip('"')
                    if cleaned:
                        raw_items.append(cleaned)
            elif item is not None:
                raw_items.append(item)

    result: list[Path] = []
    seen: set[str] = set()
    for item in raw_items:
        p = Path(item)
        try:
            key = str(p.resolve()).lower() if os.name == "nt" else str(p.resolve())
        except OSError:
            key = str(p)
        if key not in seen:
            seen.add(key)
            result.append(p)
    return result


def parse_ruta(ruta: str, lote_hint: str = "") -> ParsedPath:
    """Extrae lote, caja, carpeta y archivo desde ruta_exportado."""
    parts = [p.strip() for p in clean(ruta).replace("\\", "/").split("/") if p.strip()]
    if not parts:
        return ParsedPath()

    lote_index = None
    if lote_hint:
        wanted = {norm(lote_hint), norm(short_lote_name(lote_hint))}
        wanted.discard("")
        for idx, part in enumerate(parts[:-1]):
            if norm(part) in wanted or norm(short_lote_name(part)) in wanted:
                lote_index = idx
                break

    if lote_index is None:
        for idx, part in enumerate(parts[:-1]):
            if re.match(r"^(LOTE|FUD\s*\d+)\b", part, re.IGNORECASE):
                lote_index = idx
                break

    if lote_index is None and len(parts) >= 4 and re.match(r"^\d{4}$", parts[1]):
        lote_index = 1

    if lote_index is not None:
        after = parts[lote_index + 1 :]
        return ParsedPath(
            lote=parts[lote_index],
            caja=after[0] if len(after) >= 2 else "",
            carpeta=after[1] if len(after) >= 3 else "",
            archivo=after[-1] if after else parts[-1],
            extras=tuple(after[2:-1]) if len(after) > 3 else (),
        )

    if len(parts) >= 3:
        return ParsedPath(
            lote=parts[-4] if len(parts) >= 4 else "",
            caja=parts[-3],
            carpeta=parts[-2],
            archivo=parts[-1],
        )
    return ParsedPath(archivo=parts[-1])


def _key_path(path: str) -> str:
    s = path.replace("\\", "/")
    s = re.sub(r"^[A-Za-z]:", "", s)
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"LOTE(\d)", r"LOTE \1", s, flags=re.IGNORECASE)
    s = re.sub(r"FUD(\d)", r"FUD \1", s, flags=re.IGNORECASE)
    return norm(s)


class PdfIndex:
    """Índice en memoria para una o varias carpetas de PDFs finales."""

    def __init__(
        self,
        roots: str | Path | Iterable[str | Path],
        log: Callable[[str], None] | None = None,
    ):
        self.roots = split_pdf_roots(roots)
        if not self.roots:
            raise ValueError("No se indicó ninguna carpeta de PDFs")
        for r in self.roots:
            if not r.is_dir():
                raise ValueError(f"No existe la carpeta de PDFs: {r}")

        # Compatibilidad con código que consulta .root
        self.root = self.roots[0]
        self.by_key: dict[str, Path] = {}
        self.by_nolote_key: dict[str, Path | None] = {}
        self.by_file: dict[str, list[Path]] = {}

        total_count = 0
        seen_files: set[str] = set()

        for current_root in self.roots:
            root_count = 0
            root_name = current_root.name.strip()
            root_short = short_lote_name(root_name)
            parent_name = current_root.parent.name.strip() if current_root.parent != current_root else ""

            for base, dirs, files in os.walk(current_root):
                dirs[:] = [d for d in dirs if d not in {"$RECYCLE.BIN", "System Volume Information"}]
                for name in files:
                    if not name.lower().endswith(".pdf"):
                        continue
                    full = Path(base) / name
                    resolved_str = str(full.resolve())
                    if resolved_str in seen_files:
                        continue
                    seen_files.add(resolved_str)

                    rel = full.relative_to(current_root).as_posix()

                    # 1. Claves con nombre de la carpeta raíz seleccionada (ej. cuando seleccionan directo .../LOTE 17)
                    if root_name:
                        self.by_key[_key_path(f"{root_name}/{rel}")] = full
                        if root_short and root_short != root_name:
                            self.by_key[_key_path(f"{root_short}/{rel}")] = full
                        if parent_name:
                            self.by_key[_key_path(f"{parent_name}/{root_name}/{rel}")] = full
                            if root_short and root_short != root_name:
                                self.by_key[_key_path(f"{parent_name}/{root_short}/{rel}")] = full

                    # 2. Claves cuando la carpeta seleccionada es la serie padre y 'rel' ya incluye LOTE/FUD/año
                    marker = re.search(r"/?(LOTE|FUD\s*\d+)[^/]*/", rel, re.IGNORECASE)
                    if marker:
                        self.by_key[_key_path(rel)] = full
                        sub_rel = rel[marker.start() :].lstrip("/")
                        self.by_key[_key_path(sub_rel)] = full
                        parts_sub = sub_rel.split("/")
                        if len(parts_sub) >= 2:
                            short_sub = "/".join([short_lote_name(parts_sub[0])] + parts_sub[1:])
                            self.by_key[_key_path(short_sub)] = full
                    else:
                        # Si 'rel' empieza por año de 4 dígitos (ej. 2013/1/1/01.pdf), también es clave con lote
                        first_seg = rel.split("/", 1)[0]
                        if re.fullmatch(r"\d{4}", first_seg) and rel.count("/") >= 2:
                            self.by_key[_key_path(rel)] = full

                    # 3. Clave relativa sin lote (solo se usa si no es ambigua entre varias carpetas de lotes)
                    rel_key = _key_path(rel)
                    if rel_key not in self.by_nolote_key:
                        self.by_nolote_key[rel_key] = full
                    elif self.by_nolote_key[rel_key] != full:
                        self.by_nolote_key[rel_key] = None

                    self.by_file.setdefault(norm(name), []).append(full)
                    root_count += 1
                    total_count += 1

            if log:
                log(f"PDFs indexados en '{current_root.name}': {root_count} ({current_root})")

        if log and len(self.roots) > 1:
            log(f"Total PDFs indexados en {len(self.roots)} carpetas seleccionadas: {total_count}")

    def find(self, parsed: ParsedPath, raw_path: str) -> Path | None:
        # Paso 1: Búsqueda exacta con identificación de lote/proyecto (sin ambigüedad entre lotes)
        lote_candidates: list[str] = []
        if raw_path:
            lote_candidates.append(_key_path(raw_path))
        if parsed.archivo and parsed.lote:
            for lote_variant in (parsed.lote, short_lote_name(parsed.lote)):
                if lote_variant:
                    if parsed.extras:
                        with_extras = "/".join(
                            x for x in (lote_variant, parsed.caja, parsed.carpeta, *parsed.extras, parsed.archivo) if x
                        )
                        lote_candidates.append(_key_path(with_extras))
                    parsed_key = "/".join(
                        x for x in (lote_variant, parsed.caja, parsed.carpeta, parsed.archivo) if x
                    )
                    lote_candidates.append(_key_path(parsed_key))

        for key in lote_candidates:
            if key and key in self.by_key:
                return self.by_key[key]

        # Paso 2: Claves sin nombre de lote únicamente si no hay colisión entre múltiples carpetas
        if parsed.archivo:
            nolote_candidates: list[str] = []
            if parsed.extras:
                nolote_candidates.append(
                    _key_path("/".join(x for x in (parsed.caja, parsed.carpeta, *parsed.extras, parsed.archivo) if x))
                )
            nolote_candidates.append(
                _key_path("/".join(x for x in (parsed.caja, parsed.carpeta, parsed.archivo) if x))
            )
            for key in nolote_candidates:
                if key:
                    hit = self.by_nolote_key.get(key)
                    if hit is not None:
                        return hit

        # Paso 3: Respaldo por nombre de archivo filtrando por lote, caja y carpeta
        if not parsed.archivo:
            return None
        matches = sorted(self.by_file.get(norm(parsed.archivo), []), key=lambda p: str(p).lower())
        if not matches:
            return None

        wanted_lotes = {norm(parsed.lote), norm(short_lote_name(parsed.lote))}
        wanted_lotes.discard("")

        box_filtered: list[Path] = []
        for candidate in matches:
            parts_low = [p.lower() for p in candidate.parts]
            posix_low = candidate.as_posix().lower()
            if parsed.caja and parsed.caja.lower() not in parts_low and parsed.caja.lower() not in posix_low:
                continue
            if parsed.carpeta and parsed.carpeta.lower() not in parts_low and parsed.carpeta.lower() not in posix_low:
                continue
            box_filtered.append(candidate)

        if wanted_lotes and len(box_filtered) > 1:
            lote_filtered = [
                cand
                for cand in box_filtered
                if any(
                    norm(seg) in wanted_lotes or norm(short_lote_name(seg)) in wanted_lotes
                    for seg in cand.parts[:-1]
                )
            ]
            if len(lote_filtered) == 1:
                return lote_filtered[0]
            if lote_filtered:
                return lote_filtered[0]

        if len(box_filtered) == 1:
            return box_filtered[0]
        if box_filtered and not wanted_lotes:
            return box_filtered[0]
        return matches[0] if len(matches) == 1 else None


def crc32_file(path: str | Path) -> tuple[int, str]:
    """Calcula tamaño y CRC32 estándar, devolviendo el CRC en 8 dígitos hex."""
    file_path = Path(path)
    crc = 0
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            crc = zlib.crc32(chunk, crc)
    return file_path.stat().st_size, f"{crc & 0xFFFFFFFF:08X}"


class PdfRepository:
    """Índice y caché de CRC/SIZE reutilizable entre una o varias carpetas de lotes."""

    def __init__(
        self,
        roots: str | Path | Iterable[str | Path],
        log: Callable[[str], None] | None = None,
    ):
        self.roots = split_pdf_roots(roots)
        self.root = self.roots[0] if self.roots else Path(".")
        self.index = PdfIndex(self.roots, log=log)
        self._cache: dict[str, PdfInfo] = {}

    def resolve(self, parsed: ParsedPath, raw_path: str) -> PdfInfo | None:
        path = self.index.find(parsed, raw_path)
        if path is None:
            return None
        key = str(path)
        if key not in self._cache:
            size, crc = crc32_file(path)
            self._cache[key] = PdfInfo(path=path, size=size, crc32=crc)
        return self._cache[key]

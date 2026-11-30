# -*- coding: utf-8 -*-
"""Fachada para reconstruir ``catalogo.xlsx``.

La lógica está en :mod:`archidhu_meta.catalog`.
"""
from __future__ import annotations

import sys

from archidhu_meta.catalog import build_catalog


def build(dest: str | None = None) -> str:
    return str(build_catalog(destination=dest))


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else None))

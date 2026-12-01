# -*- coding: utf-8 -*-
"""Reglas de negocio tipadas por subserie y lote."""

from __future__ import annotations

from dataclasses import dataclass

from .config import Settings
from .models import LoteInfo


@dataclass(frozen=True)
class Rules:
    estados_validos: tuple[int, ...] = (3, 4)
    estados_sin_ruta: tuple[int, ...] = (1, 2)
    estado_eliminado: int = 999
    fud_campo: str = "campo_4"
    fud_empate: str = "primero_por_id"
    fecha_anio_minimo: int = 2001
    ratio_folio_pagina_permitido: tuple[int, ...] = (1, 2, 3)
    ruta_archivo_style: str = "auto"
    descripcion_campos: tuple[str, ...] = ("observaciones", "campo_2", "campo_3")
    plantilla: str = "GENERICA.xlsx"
    numero_expediente_origen: str = "fud"
    numero_documento_tipos: tuple[str, ...] = ("305", "306")
    numero_campo: str = "campo_4"
    nombre_expediente_formato: str = ""
    nombre_campos: tuple[str, ...] = ("nombres", "apellidos")
    preferir_nombre_archidhu: bool = False
    insercion: bool = True
    cruzar_archidhu: bool = True
    codigo_subserie: str = ""
    proyecto: str = ""
    prefijo_ruta: str = ""
    prefijo_ruta_completa: str = ""
    lote_ruta: str = ""
    lote_corto: bool = False
    ruta_archivo_formato: str = ""
    id_documento_archidhu: str = ""
    volumen_sep: str = " DE "
    ubicacion_vacia: bool = False
    pos_doc_vacio: bool = False
    qa_omitir: tuple[str, ...] = ("FECHA_DEPURADA", "FECHA_RELLENADA_OTRO_EXPEDIENTE")
    sql_tabla: str = "uariv_concordia.dbo.fud_individual"

    @classmethod
    def from_settings(cls, settings: Settings, lote: LoteInfo, index_source: str | None = None) -> "Rules":
        data = settings.merged_rules(lote.id_subserie, lote.id_lote, lote_nombre=lote.lote_nombre, index_source=index_source)
        origen = str(data.get("numero_expediente_origen", "fud")).strip().lower()
        if origen in {"documento", "documento_tipo", "tipo_documento"}:
            origen = "documento_tipo"
        elif origen in {"identificacion", "cedula", "número_identificacion", "numero_identificacion"}:
            origen = "identificacion"
        tipos_raw = data.get("numero_documento_tipos", (305, 306))
        if isinstance(tipos_raw, str):
            tipos = tuple(x.strip() for x in tipos_raw.replace(";", ",").split(",") if x.strip())
        else:
            tipos = tuple(str(x) for x in tipos_raw)
        return cls(
            estados_validos=tuple(int(x) for x in data.get("estados_validos", (3, 4))),
            estados_sin_ruta=tuple(int(x) for x in data.get("estados_sin_ruta", (1, 2))),
            estado_eliminado=int(data.get("estado_eliminado", 999)),
            fud_campo=str(data.get("fud_campo", "campo_4")),
            fud_empate=str(data.get("fud_empate", "primero_por_id")),
            fecha_anio_minimo=int(data.get("fecha_anio_minimo", 2001)),
            ratio_folio_pagina_permitido=tuple(int(x) for x in data.get("ratio_folio_pagina_permitido", (1, 2, 3))),
            ruta_archivo_style=str(data.get("ruta_archivo_style", "auto")),
            descripcion_campos=tuple(str(x) for x in data.get("descripcion_campos", ())),
            plantilla=str(data.get("plantilla", "GENERICA.xlsx")),
            numero_expediente_origen=origen,
            numero_documento_tipos=tipos,
            numero_campo=str(data.get("numero_campo", "campo_4")),
            nombre_expediente_formato=str(data.get("nombre_expediente_formato", "")),
            nombre_campos=tuple(str(x) for x in data.get("nombre_campos", ("nombres", "apellidos"))),
            preferir_nombre_archidhu=bool(data.get("preferir_nombre_archidhu", False)),
            insercion=bool(data.get("insercion", True)),
            cruzar_archidhu=bool(data.get("cruzar_archidhu", True)),
            codigo_subserie=str(data.get("codigo_subserie", "")),
            proyecto=str(data.get("proyecto", "") or lote.proyecto_nombre),
            prefijo_ruta=str(data.get("prefijo_ruta", "")),
            prefijo_ruta_completa=str(data.get("prefijo_ruta_completa", "")),
            lote_ruta=str(data.get("lote_ruta", "")),
            lote_corto=bool(data.get("lote_corto", False)),
            ruta_archivo_formato=str(data.get("ruta_archivo_formato", "")),
            id_documento_archidhu=str(data.get("id_documento_archidhu", "")),
            volumen_sep=str(data.get("volumen_sep", " DE ")),
            ubicacion_vacia=bool(data.get("ubicacion_vacia", False)),
            pos_doc_vacio=bool(data.get("pos_doc_vacio", False)),
            qa_omitir=tuple(
                str(x).strip().upper()
                for x in data.get("qa_omitir", ("FECHA_DEPURADA", "FECHA_RELLENADA_OTRO_EXPEDIENTE"))
                if str(x).strip()
            ),
            sql_tabla=str(data.get("sql_tabla", "uariv_concordia.dbo.fud_individual")),
        )

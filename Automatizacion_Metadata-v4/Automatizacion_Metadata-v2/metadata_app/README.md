# Automatización Metadata

Aplicación local en `tkinter` para convertir los exports de DBeaver en archivos de metadata para carga en Archidhu, con QA y dashboard de seguimiento.

## Ejecutar

Doble clic en `EJECUTAR.bat` o:

```powershell
python ui.py
```

Dependencias: `pandas`, `openpyxl`. `tkinter` viene con Python.

## Preparación una sola vez

1. En la pestaña **Generar metadata**, verifica el catálogo `catalogo.xlsx`.
2. Si cambiaron `LOTES.xlsx`, `SUBSERIE.xlsx`, `SERIE.xlsx` o `PROYECTO.xlsx`, pulsa **Actualizar catálogo**.
3. El catálogo se genera desde la carpeta `Escritorio\METAS` y se guarda como `metadata_app\catalogo.xlsx`.

## Proceso

1. Selecciona **Serie / subserie**.
2. Selecciona uno o varios **lotes** (`id_lote`).
3. Indica:
   - Export de `expediente` desde DBeaver.
   - Export de `documento` desde DBeaver.
   - **Carpetas PDFs finales por lote (opcional)**: si se deja vacío, ejecuta en **Modo Preliminar** (`METADATA_PRELIMINAR_...xlsx` + `_OBSERVACIONES.xlsx` + `.sql`, validando estructura, fechas, folios y cruce Archidhu sin escanear PDFs); al agregar las carpetas y volver a ejecutar, genera el entregable final con `SIZE_ARCHIVO` y `CRC_ARCHIVO`.
   - Data de Archidhu (opcional, para cruzar por `numero_expediente`).
   - Plantilla Excel del lote.
   - Carpeta de salida.
4. Pulsa **Generar metadata**.

Por cada lote se generan:

- **Archivo 1 (Metadata cruzada)**: `METADATA_...xlsx` con las hojas listas según la plantilla.
- **Archivo 2 (Observaciones)**: `METADATA_..._OBSERVACIONES.xlsx` con los hallazgos de fechas, folios y cruces.
- **Archivo 3 (SQL auxiliar)**: `METADATA_..._archidhu_ids.sql` con el `numero_expediente IN (...)` para verificar el cargue en DBeaver.
- *(Cuando seleccionas varios lotes con **Consolidar lotes en un solo Excel** activo, solo se crean esos **3 archivos consolidados**, sin llenar la carpeta con archivos individuales).*

La fila del lote se agrega/actualiza automáticamente en `SEGUIMIENTO_METADATA.xlsx`.

## Botón Consultas SQL

En la tarjeta **Fuentes de Datos y Destino** hay un botón con el logo SQL. Abre las plantillas de consulta para:

- **Expediente**.
- **Documento**.
- **Archidhu**.

Selecciona la subserie y el lote, pulsa **Aplicar lote** y luego **Copiar** (o **Copiar todo**). La consulta queda en el portapapeles para ejecutarla en DBeaver cambiando únicamente el número de lote.

La lista de FUDs de la pestaña Archidhu se arma desde `campo_4` del export de documento. En subseries con `numero_expediente_origen: identificacion` (SRI) se toma `numero_identificacion` del export de expediente. La cédula nunca se usa como FUD en las demás subseries.

Cada pestaña permite editar la consulta y pulsar **Guardar plantilla**. La plantilla editada se guarda en `config/series.json` para esa subserie y se carga automáticamente la próxima vez. Las plantillas usan el marcador `{lote}` y también reemplazan patrones `id_lote = N`.

## Dashboard

En la pestaña **Seguimiento**:

- **Actualizar** recarga `SEGUIMIENTO_METADATA.xlsx`.
- **Abrir Excel** permite editar columnas manuales directamente en el libro.
- Doble clic en una celda manual permite editarla desde la interfaz.

Columnas manuales: `FECHA ENTREGADA`, `ENVIADAS A CARGAR`, `CARGADAS EN ARCHIDHU`, `ESTADO - OBSERVACIONES`.
`PENDIENTES DE ENVIAR` se recalcula como `EXPEDIENTES - ENVIADAS A CARGAR`.

## Reglas configurables

`config\series.json` contiene:

- estados válidos/eliminados/sin ruta;
- año mínimo de fecha;
- ratios folio/página permitidos;
- campo usado como `NUMERO_EXPEDIENTE` (`campo_4` por defecto);
- desempate por `id` de documento;
- plantilla por subserie;
- `cruzar_archidhu`: activa o desactiva el cruce con la data de Archidhu;
- `codigo_subserie`: fuerza el código de salida cuando la plantilla no usa el del catálogo (por ejemplo `N/A` en Órdenes);
- `numero_documento_tipos`: tipos documentales de los que se toma el número (por ejemplo `305`/`306` en Órdenes);
- estilo de `RUTA_ARCHIVO`:
  - `auto`: detecta si la plantilla usa `RUTA_REAL`, `RUTA_COMPLETA` o solo `RUTA_ARCHIVO`;
  - `custom`: usa `ruta_archivo_formato` con tokens `{proyecto}`, `{lote}`, `{caja}`, `{carpeta}`, `{int_caja}`, `{int_carpeta}`, `{numero_caja}`, `{numero_carpeta}`, `{numero_expediente}`, `{orden}`, `{archivo}`.

## Plantillas

- `FUD_INDIVIDUALES.xlsx`: plantilla reciente, con `RUTA_REAL` y orden dentro de `RUTA_ARCHIVO`.
- `FUD_INDIVIDUALES_CARGA.xlsx`: plantilla anterior, con `RUTA_COMPLETA`.
- `SRI_REPARACIONES.xlsx`: encabezados y estilos del metadato real de SRI; `RUTA_ARCHIVO` lleva el PDF completo.
- `ORDENES_PAGO.xlsx`: encabezados y estilos del metadato real de Órdenes de pago; conserva los typos originales de la plantilla.
- `GENERICA.xlsx`: base de respaldo para subseries sin plantilla específica.

La interfaz elige la plantilla de cada lote según su subserie. Si una subserie no tiene plantilla configurada, usa `GENERICA.xlsx` o la plantilla seleccionada manualmente.

## Estructura del proyecto

```
metadata_app/
  ui.py                 Interfaz tkinter
  core.py               Fachada de compatibilidad del generador
  dashboard.py          Fachada de compatibilidad del seguimiento
  build_catalog.py      Fachada de compatibilidad del catálogo
  archidhu_meta/        Núcleo modular
    generator.py        Orquestación de la generación
    rules.py            Reglas tipadas por subserie
    catalog.py          Catálogo de lotes/subseries
    archidhu.py         Índice y cruce con Archidhu
    pdfs.py             Índice de PDFs, SIZE y CRC32
    pathing.py          Construcción de RUTA_ARCHIVO
    qa.py               Hallazgos y reporte QA
    io.py               Lectura de exports y escritura con plantilla
    dates.py, text.py, models.py, config.py, dashboard.py
  config/series.json    Reglas por subserie
  plantillas/           Plantillas Excel
```

## Validaciones QA

Incluye, entre otros:

- documentos/expedientes con estado `999`;
- documentos sin `ruta_exportado` (o `PENDIENTE_EXPORTACION` si el expediente está en estado `1`/`2`);
- PDF no encontrado;
- CRC calculado distinto al recibido;
- fechas vacías o año `<= 2000`;
- relleno de fechas hacia abajo (silencioso en `_OBSERVACIONES.xlsx`) tras ordenar estrictamente por `LOTE -> INT_CAJA -> INT_CARPETA -> ORDEN_DOCUMENTO`;
- rangos de folios/páginas invertidos, totales incoherentes y ratios fuera de `{1,2,3}`;
- FUD empatado;
- `NUMERO_EXPEDIENTE` sin cruce en Archidhu y sugerencias por digitación;
- subserie de Archidhu distinta a la del catálogo (acepta códigos compuestos como `610.55.187`).

## Guardas de proceso

- Si el export de expediente o documento no trae `ID_LOTE` ni `LOTE`, la consola avisa cuántas filas se procesarán completas; no se descartan filas en silencio.
- Un lote con error no detiene los demás: el resto se procesa y el modal final lista los lotes fallidos (el detalle queda en la consola).
- Los estados `999` (eliminado), `1`/`2` (sin ruta) y `3`/`4` (válidos) se leen de `config/series.json`; cualquier otro estado se reporta como `ESTADO_NO_ESPERADO` sin descartar la fila.
- La consulta de expediente incluye `NOMBRES`, `APELLIDOS` y `NUMERO_IDENTIFICACION` para que el nombre no dependa solo de Archidhu. Si la tabla `expediente` no tiene esas columnas, elimina esas 3 líneas de la plantilla SQL.
- La plantilla de Archidhu sin FUDs genera `IN (NULL)` con un comentario, en lugar de un `IN ()` inválido.
- El SQL auxiliar (`_archidhu_ids.sql`) se genera siempre junto al Excel, tanto por lote como en el consolidado. La tabla sale de `sql_tabla` en `config/series.json` y el `IN (...)` usa los `NUMERO_EXPEDIENTE` únicos.
- Las consultas SQL usan el marcador `{estado_eliminado}`: al copiarlas se reemplaza por el valor de `estado_eliminado` de la subserie (por defecto `999`). Una plantilla guardada con `estado <> 999` también se ajusta al valor configurado.

## Nota importante

La aplicación **no se conecta a SQL Server**. Solo consume Excel/CSV exportados desde DBeaver y genera el SQL para que el usuario obtenga los IDs de Archidhu.

## Novedades v2 (Prioridad FUD Individual e Inserciones)

- **Prioridad operativa FUD**: Apertura directa en `FUD INDIVIDUALES` con filtros rápidos `Todos FUD`, `FUD Inserciones` y `FUD Nuevos`.
- **Diferenciación automática FUD**:
  - **FUD Inserciones**: aplica `FUD_INDIVIDUALES_CARGA.xlsx`, `ID_DOCUMENTO_ARCHIDHU = "SI"`, `VOLUMEN = "1 - 1"`, lote corto (`LOTE XX`) y prefijos reales de inserción.
  - **FUD Nuevos**: aplica `FUD_INDIVIDUALES.xlsx` (`RUTA_REAL`, `VOLUMEN = "1 DE 1"` y validación de folio inicial en `1`).
- **Consolidación multi-lote**: Opción para unificar varios lotes seleccionados en un solo Excel entregable junto con su QA y SQL consolidados.
- **Nuevas validaciones QA**: `FUD_DUPLICADO_EN_LOTE`, `SECUENCIA_PAGINAS_ROTA` y `SIN_NOMBRE_PERSONA`.
- **Caché multi-lote y fechas**: Lectura única en memoria de exports DBeaver/Archidhu/PDFs y relleno de fechas intra-expediente sin contaminar otros expedientes.

## Mejoras v3 (INDEXAI + Depuración QA + Higiene Git)

- **Soporte dual `INDEXGO` / `INDEXAI`**: Selector directo en la interfaz y en la ventana *Consultas SQL*. En modo `INDEXAI` aplica automáticamente `FUD_INDIVIDUALES_INDEXAI.xlsx` (30 columnas `EXPEDIENTES`, 28 columnas `DOCUMENTOS` sin `ID_EXPEDIENTE_ARCHIDHU`), desactiva el cruce con Archidhu y muestra únicamente las consultas de *Expediente* y *Documento*.
- **Validación física `RATIO_FOLIO_PAGINA`**: Acepta documentos reales con mezcla de hojas a una cara y doble cara (`folios <= paginas <= max_ratio * folios`), eliminando falsos positivos como `2 folios / 3 páginas` mientras mantiene la alerta en errores reales (`3 folios / 1 página`).
- **Control de salida limpia (2 archivos por defecto)**: La exportación de `.sql` auxiliar en disco ahora es opcional mediante la casilla **Exportar .sql auxiliar** (desmarcada por defecto), y el contador de archivos muestra el número exacto escrito en disco.
- **Guardas reforzadas**: Validación de estados inesperados (`ESTADO_NO_ESPERADO`) tanto en `expediente` como en `documento`, soporte a `IN (NULL)` sin corrupción en `templatize_sql`, filtro por tipos `305`/`306` en Órdenes de Pago y `.gitignore` actualizado para no versionar `salidas/`, `SEGUIMIENTO_METADATA.xlsx` ni bloqueos `~$*`.

## Ajustes v4 (QA limpio para Inserciones + Orden `ORDEN_DOCUMENTO`)

- **Orden exacto de la hoja `DOCUMENTO` / `DOCUMENTOS`**: Se ordena siempre por `LOTE -> INT_CAJA -> INT_CARPETA -> ORDEN_DOCUMENTO` (tomando el orden del prefijo `##-` del archivo PDF cuando `ORDEN_DOCUMENTO` viene vacío en DBeaver), evitando desorden por errores de digitación en folios.
- **Observaciones QA enfocadas en hallazgos accionables**:
  - Se omiten del archivo `_OBSERVACIONES.xlsx` las alertas informativas de fechas (`FECHA_DEPURADA`, `FECHA_RELLENADA_OTRO_EXPEDIENTE`) — aunque las fechas siguen limpiándose y rellenándose en el Excel de Metadata — y `FUD_DUPLICADO_EN_LOTE` en modo Inserciones (configurable en `config/series.json` mediante `qa_omitir`).
  - Las validaciones de folios reportan únicamente inconsistencias reales: `RATIO_FOLIO_PAGINA` (más de 3 páginas o menos de 1 por folio), `RANGO_INVERTIDO`, `TOTALES_INCOHERENTES` y **`FOLIO_REPETIDO`** estrictamente dentro del **mismo `ID_EXPEDIENTE`** (indicando ambos `ID_DOCUMENTO` involucrados).

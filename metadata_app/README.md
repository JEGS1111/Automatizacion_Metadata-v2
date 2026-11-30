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
   - **Carpetas PDFs finales por lote (opcional)**: si se deja vacío, ejecuta en **Modo Preliminar** (`METADATA_PRELIMINAR_...xlsx` + `_QA.xlsx`), validando estructura, fechas, folios y cruce Archidhu sin escanear PDFs; al agregar las carpetas y volver a ejecutar, genera el entregable final con `SIZE_ARCHIVO` y `CRC_ARCHIVO`.
   - Data de Archidhu (opcional, para cruzar por `numero_expediente`).
   - Plantilla Excel del lote.
   - Carpeta de salida.
4. Pulsa **Generar metadata**.

Por cada lote se generan:

- **Archivo 1 (Metadata cruzada)**: `METADATA_...xlsx` con las hojas listas según la plantilla.
- **Archivo 2 (Observaciones)**: `METADATA_..._OBSERVACIONES.xlsx` con los hallazgos de fechas, folios y cruces.
- *(Cuando seleccionas varios lotes con **Consolidar lotes en un solo Excel** activo, solo se crean esos **2 únicos archivos consolidados**, sin llenar la carpeta con archivos individuales ni `.sql` sueltos).* 

La fila del lote se agrega/actualiza automáticamente en `SEGUIMIENTO_METADATA.xlsx`.

## Botón Consultas SQL

En la tarjeta **Fuentes de Datos y Destino** hay un botón con el logo SQL. Abre las plantillas de consulta para:

- **Expediente**.
- **Documento**.
- **Archidhu**.

Selecciona la subserie y el lote, pulsa **Aplicar lote** y luego **Copiar** (o **Copiar todo**). La consulta queda en el portapapeles para ejecutarla en DBeaver cambiando únicamente el número de lote.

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
- relleno de fechas hacia abajo (tomando la fecha de la fila superior) tras ordenar estrictamente por `LOTE -> INT_CAJA -> INT_CARPETA -> FOLIO_INICIAL`;
- rangos de folios/páginas invertidos, totales incoherentes y ratios fuera de `{1,2,3}`;
- FUD empatado;
- `NUMERO_EXPEDIENTE` sin cruce en Archidhu y sugerencias por digitación;
- subserie de Archidhu distinta a la del catálogo (acepta códigos compuestos como `610.55.187`).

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

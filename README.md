# extraccion-Ricardo

Extracción de datos de conflictos sociales a partir de reportes escaneados de la
Defensoría del Pueblo y de grabaciones de radios locales de Amazonas, con un
informe final en LaTeX.

**Pregunta:** ¿cómo cambió la conflictividad social en el Perú —en particular la
vinculada a la minería— entre agosto de 2025 y julio de 2026, y qué de ella llega
a la radio local de Amazonas?

El resultado está en [`informe/informe.pdf`](informe/informe.pdf) (dos páginas) y en
una presentación de cuatro diapositivas ([`presentacion/`](presentacion/)).

## Qué se hizo

1. **OCR de los reportes.** Los 10 reportes mensuales (50 páginas escaneadas, 80
   cuadros) se leyeron con PaddleOCR en CPU, en paralelo. Por cada página quedó el
   texto renglón por renglón y la posición de cada fragmento
   (`datos/ocr/`).
2. **Extracción de cuadros.** De los 80 cuadros, seis aparecen en los diez meses.
   Cada uno se convirtió en un CSV con una columna `mes`. Los cuadros completos se
   leen del texto y los que tienen celdas vacías, por coordenadas. Cada cuadro se
   valida comprobando que sus filas sumen la fila TOTAL.
3. **Grabación de radios.** Del catálogo de radios se eligieron tres de Amazonas
   que respondieron en la prueba del 30 de noviembre de 2026 (una por provincia) y
   se grabaron 5 minutos de las tres a la vez. Solo una grabó (ver limitaciones).
4. **Transcripción.** El audio se transcribió con faster-whisper
   (`large-v3-turbo`, CPU). Los tramos se clasificaron **a mano** en noticia o
   anuncio (`datos/radios.csv`) y en música, publicidad o ruido
   (`datos/radios_otros.csv`).
5. **Informe.** Dos páginas en LaTeX con la pregunta, las fuentes, una tabla de
   la Defensoría, una de las radios, un hallazgo y las limitaciones.
6. **Presentación.** Cuatro diapositivas hechas como artifact de Claude (tipo
   Slides): la pregunta, una tabla con las cifras exactas de los CSV, el hallazgo
   y un error de la fuente detectado al verificar (agosto 2025: las actividades
   socioambientales suman 100 con un TOTAL de 98) y cómo se detectó.

## De dónde vienen los datos

| Datos | Fuente |
|---|---|
| `insumos-clase2/pdfs-escaneados/` | Reportes mensuales de conflictos sociales N.º 258–269 (agosto 2025 – julio 2026, sin noviembre 2025 ni enero 2026) de la [Defensoría del Pueblo del Perú](https://www.defensoria.gob.pe/categorias_de_documentos/reportes/), 5 páginas cada uno convertidas a imagen. **No se incluyen en el repositorio** (ver `.gitignore`). |
| `insumos-clase2/radios.csv` | Catálogo de 348 radios del Perú con su señal en vivo, del proyecto [Tremor](https://github.com/nicosil02/tremor) de Nicolás Silva Andújar (licencia MIT). |
| `audio/` | Grabación propia de Radio Doble R 96.3 (Chachapoyas), 30/11/2026 21:20 h. **No se incluye en el repositorio.** |

## Estructura

```
insumos-clase2/     datos de partida (LEEME.md, radios.csv; los PDFs no se versionan)
scripts/
  ocr_pdfs.py           PDFs escaneados -> datos/ocr/
  extraer_cuadros.py    datos/ocr/ -> 6 CSV en datos/
  grabar_radios.py      radios.csv -> audio/
  transcribir_audios.py audio/ -> datos/transcripciones/
datos/
  ocr/                  texto (.txt) y cajas con coordenadas (.json) por página
  conflictos_por_region.csv             cuadro por estado, según región
  conflictos_por_autoridad_y_tipo.csv   cuadro por autoridad competente
  conflictos_por_tipo.csv               cuadro según tipo
  socioambientales_por_actividad.csv    cuadro según actividad
  conflictos_nuevos_por_mes.csv         nuevos de los últimos 13 meses (columna periodo)
  muertos_heridos_por_caso.csv          muertos y heridos por caso
  transcripciones/      transcripciones de los audios
  radios.csv            noticias y anuncios (vacío en esta muestra)
  radios_otros.csv      tramos de música, publicidad y ruido
informe/
  informe.tex, informe.pdf
presentacion/           fuente de la presentación (artifact Slides de Claude)
  deck.json             índice: título, orden de diapositivas, secciones y tipografías
  deck.css              estilos compartidos
  slides/               una diapositiva por archivo: pregunta, tabla, hallazgo, error
```

Los archivos de `presentacion/` son la fuente de la presentación tal como se
publicó en Claude; cada diapositiva es un `<section>` de HTML de 1920×1080 con sus
notas para el expositor en `<aside>`. Para verla se abre el artifact en Claude,
desde donde también se exporta a PowerPoint o PDF.

Los CSV de la Defensoría incluyen la fila `TOTAL` de cada cuadro; fíltrala si no
la necesitas.

## Cómo repetirlo

Probado en Windows 11, Python 3.13, CPU Intel sin GPU NVIDIA.

1. Crear el entorno e instalar dependencias:

   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. Copiar los PDFs escaneados en `insumos-clase2/pdfs-escaneados/`.

3. Ejecutar, desde la raíz del repositorio:

   ```powershell
   .\.venv\Scripts\python.exe scripts\ocr_pdfs.py            # ~35 min con 16 núcleos
   .\.venv\Scripts\python.exe scripts\extraer_cuadros.py     # segundos; imprime filas por mes y avisos
   .\.venv\Scripts\python.exe scripts\grabar_radios.py       # 5 min; --departamento --max --minutos
   .\.venv\Scripts\python.exe scripts\transcribir_audios.py  # ~2 min por 5 min de audio
   ```

   La primera vez se descargan los modelos de PaddleOCR (~0,1 GB) y de Whisper
   (~1,6 GB). Los scripts de OCR y transcripción se saltan lo ya procesado; usa
   `--rehacer` para repetir.

4. Clasificar a mano los tramos de las transcripciones en `datos/radios.csv` y
   `datos/radios_otros.csv`.

5. Compilar el informe (dos pasadas):

   ```powershell
   cd informe
   pdflatex informe.tex
   pdflatex informe.tex
   ```

## Limitaciones y problemas resueltos

- **PaddlePaddle 3.3 + oneDNN** falla en CPU (`ConvertPirAttribute2RuntimeAttribute
  not support`); `ocr_pdfs.py` desactiva oneDNN, por eso es lento.
- **OCR:** los guiones del original (= 0) se omiten o se leen como «=»; los
  encabezados de dos líneas salen desordenados. Los cuadros con huecos se leen por
  coordenadas y los guiones se guardan como 0.
- **Errores de la fuente** (el OCR los leyó bien): socioambientales de agosto 2025
  suman 100 con TOTAL 98; la fila TOTAL de víctimas de julio 2026 omite 7 heridos;
  mayo 2026 aparece con 8 conflictos nuevos en su reporte y con 4 en el de julio;
  Callao desaparece del cuadro por región desde abril 2026.
- **PyAV:** faster-whisper 1.2.1 no funciona con PyAV 19; se fijó `av==15.1.0`.
- **Whisper:** el filtro de voz (VAD) descarta el canto, así que está desactivado;
  las frases típicas que Whisper inventa sobre música («¡Gracias por ver!») se
  marcan como posible alucinación.
- **Radios:** las dos señales de zeno.fm devolvieron HTTP 401 desde el script
  (con curl sí responden), así que solo grabó una radio. La muestra es de 5
  minutos a las 21:20 h, sin noticiero: solo música.
- La clasificación de los tramos de radio es manual.

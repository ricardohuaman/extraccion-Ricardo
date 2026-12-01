"""OCR de los PDFs escaneados con PaddleOCR, en paralelo.

Para cada página guarda en datos/ocr/<nombre-del-pdf>/:
  pagina-NN.txt   texto renglón por renglón; las cajas que están a la misma
                  altura (p. ej. celdas de un cuadro) van en el mismo renglón,
                  separadas por tabulador.
  pagina-NN.json  cada caja detectada con su texto, confianza y coordenadas,
                  por si luego hace falta reconstruir los cuadros.

Uso (desde la raíz del repositorio):
  .venv\\Scripts\\python.exe scripts\\ocr_pdfs.py                 # todos los PDFs
  .venv\\Scripts\\python.exe scripts\\ocr_pdfs.py --solo reporte-258   # solo los que contengan ese texto
  Opciones: --workers N  --hilos N  --dpi N  --rehacer
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ENTRADA = RAIZ / "insumos-clase2" / "pdfs-escaneados"
SALIDA = RAIZ / "datos" / "ocr"

_ocr = None  # una instancia de PaddleOCR por proceso


def _iniciar_worker(hilos):
    """Se ejecuta una vez en cada proceso: limita hilos y carga el modelo."""
    global _ocr
    for var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ[var] = str(hilos)
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    import warnings
    warnings.filterwarnings("ignore")
    from paddleocr import PaddleOCR

    _ocr = PaddleOCR(
        lang="es",
        device="cpu",
        cpu_threads=hilos,
        # paddlepaddle 3.3 falla en CPU con oneDNN ("ConvertPirAttribute2RuntimeAttribute
        # not support"), así que se desactiva.
        enable_mkldnn=False,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )


def _renderizar(pdf, indice, dpi):
    import numpy as np
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf))
    try:
        img = doc[indice].render(scale=dpi / 72).to_pil().convert("RGB")
    finally:
        doc.close()
    return np.asarray(img)[:, :, ::-1].copy()  # RGB -> BGR, como espera PaddleOCR


def _agrupar_renglones(cajas):
    """Agrupa cajas que comparten altura en un mismo renglón, de arriba abajo."""
    cajas = sorted(cajas, key=lambda c: (c["caja"][1] + c["caja"][3]) / 2)
    renglones = []
    for c in cajas:
        x1, y1, x2, y2 = c["caja"]
        centro = (y1 + y2) / 2
        if renglones:
            r = renglones[-1]
            if r["y1"] <= centro <= r["y2"]:
                r["cajas"].append(c)
                r["y1"], r["y2"] = min(r["y1"], y1), max(r["y2"], y2)
                continue
        renglones.append({"y1": y1, "y2": y2, "cajas": [c]})
    return [
        "\t".join(c["texto"] for c in sorted(r["cajas"], key=lambda c: c["caja"][0]))
        for r in renglones
    ]


def procesar_pagina(pdf, indice, dpi, destino):
    t = time.time()
    imagen = _renderizar(pdf, indice, dpi)
    res = _ocr.predict(imagen)[0]
    cajas = [
        {"texto": txt, "confianza": round(float(sc), 4), "caja": [int(v) for v in box]}
        for txt, sc, box in zip(res["rec_texts"], res["rec_scores"], res["rec_boxes"])
        if txt.strip()
    ]
    renglones = _agrupar_renglones(cajas)

    destino.mkdir(parents=True, exist_ok=True)
    base = destino / f"pagina-{indice + 1:02d}"
    base.with_suffix(".txt").write_text("\n".join(renglones) + "\n", encoding="utf-8")
    base.with_suffix(".json").write_text(
        json.dumps(
            {"pdf": pdf.name, "pagina": indice + 1, "dpi": dpi, "cajas": cajas},
            ensure_ascii=False, indent=1,
        ),
        encoding="utf-8",
    )
    return pdf.name, indice + 1, len(renglones), time.time() - t


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--solo", help="procesar solo los PDFs cuyo nombre contenga este texto")
    ap.add_argument("--workers", type=int, default=4, help="procesos en paralelo (def. 4)")
    ap.add_argument("--hilos", type=int, default=max(1, (os.cpu_count() or 4) // 4),
                    help="hilos de CPU por proceso (def. núcleos/4)")
    ap.add_argument("--dpi", type=int, default=200, help="resolución de render (def. 200)")
    ap.add_argument("--rehacer", action="store_true", help="volver a procesar páginas ya hechas")
    args = ap.parse_args()

    import pypdfium2 as pdfium

    pdfs = sorted(ENTRADA.glob("*.pdf"))
    if args.solo:
        pdfs = [p for p in pdfs if args.solo in p.name]
    if not pdfs:
        sys.exit(f"No hay PDFs que procesar en {ENTRADA}")

    tareas = []
    for pdf in pdfs:
        destino = SALIDA / pdf.stem
        doc = pdfium.PdfDocument(str(pdf))
        n = len(doc)
        doc.close()
        for i in range(n):
            if args.rehacer or not (destino / f"pagina-{i + 1:02d}.txt").exists():
                tareas.append((pdf, i, args.dpi, destino))

    if not tareas:
        print("Todas las páginas ya estaban procesadas (usa --rehacer para repetir).")
        return

    workers = min(args.workers, len(tareas))
    print(f"{len(pdfs)} PDF(s), {len(tareas)} página(s); {workers} procesos x {args.hilos} hilos")
    t0 = time.time()
    errores = 0
    with ProcessPoolExecutor(workers, initializer=_iniciar_worker, initargs=(args.hilos,)) as ex:
        futuros = {ex.submit(procesar_pagina, *t): t for t in tareas}
        for f in as_completed(futuros):
            pdf, i = futuros[f][0], futuros[f][1]
            try:
                nombre, pag, nren, seg = f.result()
                print(f"  {nombre} p.{pag}: {nren} renglones ({seg:.1f}s)", flush=True)
            except Exception as e:
                errores += 1
                print(f"  ERROR {pdf.name} p.{i + 1}: {e}", flush=True)
    print(f"Listo en {time.time() - t0:.0f}s. Salida en {SALIDA}" + (f" — {errores} errores" if errores else ""))


if __name__ == "__main__":
    main()

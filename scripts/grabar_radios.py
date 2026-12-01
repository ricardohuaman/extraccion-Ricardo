"""Graba a la vez varias radios en vivo del catálogo insumos-clase2/radios.csv.

Elige hasta N radios de un departamento que respondieron en la prueba
(respondio_30nov = "si"), prefiriendo provincias distintas, y graba cada
señal durante los minutos indicados en audio/. Si una señal se corta, intenta
reconectarse hasta que se acabe el tiempo.

Uso (desde la raíz del repositorio):
  .venv\\Scripts\\python.exe scripts\\grabar_radios.py
  Opciones: --departamento Amazonas  --max 3  --minutos 5
"""
import argparse
import csv
import re
import threading
import time
import unicodedata
import urllib.request
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CATALOGO = RAIZ / "insumos-clase2" / "radios.csv"
SALIDA = RAIZ / "audio"
EXTENSIONES = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/aac": ".aac",
               "audio/aacp": ".aac", "audio/ogg": ".ogg", "application/ogg": ".ogg"}


def slug(texto):
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


def elegir(departamento, maximo):
    with CATALOGO.open(encoding="utf-8") as f:
        radios = [r for r in csv.DictReader(f)
                  if r["departamento"].lower() == departamento.lower()
                  and r["respondio_30nov"].strip().lower() == "si"]
    elegidas, provincias = [], set()
    for r in radios:  # primero una por provincia
        if r["provincia"] not in provincias and len(elegidas) < maximo:
            elegidas.append(r)
            provincias.add(r["provincia"])
    for r in radios:  # si faltan, completar con las demás
        if r not in elegidas and len(elegidas) < maximo:
            elegidas.append(r)
    return elegidas


def grabar(radio, segundos, marca, resultado):
    fin = time.time() + segundos
    nombre = f"{marca}_{slug(radio['medio'])}"
    ruta, total, conexiones, error = None, 0, 0, None
    while time.time() < fin:
        conexiones += 1
        try:
            req = urllib.request.Request(radio["stream"], headers={"User-Agent": "Mozilla/5.0", "Icy-MetaData": "0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                tipo = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
                if ruta is None:
                    ruta = SALIDA / (nombre + EXTENSIONES.get(tipo, ".mp3"))
                with ruta.open("ab") as f:
                    while time.time() < fin:
                        bloque = resp.read(16384)
                        if not bloque:
                            break
                        f.write(bloque)
                        total += len(bloque)
            error = None
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            time.sleep(3)
    resultado.update(ruta=ruta, bytes=total, conexiones=conexiones, error=error)


def duracion(ruta):
    """Duración real del audio en segundos, si PyAV puede leerlo."""
    try:
        import av
        with av.open(str(ruta)) as c:
            s = c.streams.audio[0]
            ultimo = 0.0
            for paquete in c.demux(s):
                if paquete.pts is not None:
                    ultimo = max(ultimo, float((paquete.pts + (paquete.duration or 0)) * s.time_base))
            return ultimo
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--departamento", default="Amazonas")
    ap.add_argument("--max", type=int, default=3)
    ap.add_argument("--minutos", type=float, default=5)
    args = ap.parse_args()

    radios = elegir(args.departamento, args.max)
    if not radios:
        raise SystemExit(f"No hay radios de {args.departamento} que hayan respondido.")
    SALIDA.mkdir(exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d-%H%M")
    segundos = args.minutos * 60

    print(f"Grabando {len(radios)} radio(s) de {args.departamento} durante {args.minutos:g} min:")
    for r in radios:
        print(f"  - {r['medio']} ({r['provincia']}) {r['stream']}")
    resultados = [dict() for _ in radios]
    hilos = [threading.Thread(target=grabar, args=(r, segundos, marca, res)) for r, res in zip(radios, resultados)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    print("\nResultado:")
    for r, res in zip(radios, resultados):
        dur = duracion(res["ruta"]) if res.get("bytes") else None
        ok = dur is not None and dur >= segundos * 0.9
        estado = "GRABÓ" if ok else ("INCOMPLETA" if res.get("bytes") else "NO GRABÓ")
        detalle = f"{res['bytes'] / 1e6:.1f} MB"
        if dur is not None:
            detalle += f", {dur / 60:.1f} min de audio"
        if res["conexiones"] > 1:
            detalle += f", {res['conexiones']} conexiones"
        if res.get("error"):
            detalle += f", último error: {res['error']}"
        archivo = res["ruta"].name if res.get("ruta") else "-"
        print(f"  {estado:10} {r['medio']}: {archivo} ({detalle})")


if __name__ == "__main__":
    main()

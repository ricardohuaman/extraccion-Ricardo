"""Extrae de datos/ocr/ los cuadros que se repiten en los diez reportes y
arma un CSV por cuadro en datos/, con una columna "mes" (AAAA-MM del reporte).

- Cuadros con todas las celdas llenas: se leen de pagina-NN.txt (renglón a renglón).
- Cuadros con celdas vacías o "-" (nuevos por mes, muertos y heridos): se leen de
  pagina-NN.json usando las coordenadas de cada caja para saber su columna.
  En el original "-" significa 0; el OCR a veces lo omite o lo lee como "=".

Al final comprueba que las filas sumen la fila TOTAL e imprime filas por mes.

Uso: .venv\\Scripts\\python.exe scripts\\extraer_cuadros.py
"""
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
OCR = RAIZ / "datos" / "ocr"
SALIDA = RAIZ / "datos"

MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Set", "Oct", "Nov", "Dic"]
RE_NUM = re.compile(r"^\d[\d.,]*%?$")
RE_GUION = re.compile(r"^[-=–—一_~]+$")  # "-" del original (= 0)

# Cuadros completos: título -> (archivo, nombre de la etiqueta, columnas numéricas)
CUADROS_TEXTO = {
    "region": (r"POR ESTADO, SEG[UÚ]N REGI", "conflictos_por_region.csv",
               "region", ["total", "pct", "activo", "latente"]),
    "autoridad": (r"AUTORIDAD COMPETENTE", "conflictos_por_autoridad_y_tipo.csv",
                  "tipo", ["total", "pct", "gobierno_nacional", "gobierno_regional",
                           "gobierno_local", "poder_judicial", "org_const_autonomo",
                           "poder_legislativo"]),
    "tipo": (r"CONFLICTOS SOCIALES, SEG[UÚ]N TIPO", "conflictos_por_tipo.csv",
             "tipo", ["casos", "pct"]),
    "actividad": (r"SOCIOAMBIENTALES, SEG[UÚ]N ACTIVIDAD", "socioambientales_por_actividad.csv",
                  "actividad", ["casos", "pct"]),
}
TITULO_NUEVOS = r"NUEVOS REGISTRADOS, POR MES"
TITULO_MUERTOS = r"MUERTOS Y/O HERIDOS"
COLS_MUERTOS = ["muertos_total", "muertos_civiles", "muertos_pnp_ffaa",
                "heridos_total", "heridos_civiles", "heridos_pnp_ffaa"]

avisos = []


def numero(txt):
    if RE_GUION.match(txt):
        return 0
    t = txt.replace("%", "").replace(",", "")
    return float(t) if "." in t else int(t)


def es_valor(txt):
    return bool(RE_NUM.match(txt) or RE_GUION.match(txt))


def paginas(reporte):
    for f in sorted(reporte.glob("pagina-*.json")):
        yield f, json.loads(f.read_text(encoding="utf-8"))["cajas"], \
            f.with_suffix(".txt").read_text(encoding="utf-8").splitlines()


def mes_de(reporte):
    m = re.search(r"reporte-\d+-(\d{4})-(\d{2})", reporte.name)
    return f"{m.group(1)}-{m.group(2)}"


# ---------- cuadros completos, desde el .txt ----------
def leer_cuadro_texto(lineas, titulo, ncols, donde):
    i = next((i for i, l in enumerate(lineas) if re.search(titulo, l)), None)
    if i is None:
        return None
    filas, dentro = [], False
    for l in lineas[i + 1:]:
        if l.startswith("Fuente"):
            break
        campos = [c.strip() for c in l.split("\t") if c.strip()]
        if campos and campos[0] == "TOTAL" and len(campos) > 1 and es_valor(campos[1]):
            dentro = True
        if not dentro:
            continue
        k = next((k for k, c in enumerate(campos) if es_valor(c)), len(campos))
        etiqueta, valores = " ".join(campos[:k]), campos[k:]
        if len(valores) != ncols:
            avisos.append(f"{donde}: fila '{etiqueta}' tiene {len(valores)} valores, se esperaban {ncols}")
            valores = (valores + ["-"] * ncols)[:ncols]
        filas.append([etiqueta] + [numero(v) for v in valores])
    return filas


# ---------- cuadros con huecos, desde el .json ----------
def zona(cajas, titulo):
    """Cajas entre el título del cuadro y su línea 'Fuente'."""
    t = next((c for c in cajas if re.search(titulo, c["texto"])), None)
    if t is None:
        return None
    y0 = t["caja"][3]
    fin = min((c["caja"][1] for c in cajas if c["texto"].startswith("Fuente") and c["caja"][1] > y0),
              default=1e9)
    return [c for c in cajas if c["caja"][1] >= y0 - 2 and c["caja"][3] <= fin + 2
            and not c["texto"].startswith("(Número")]


def cx(c):
    return (c["caja"][0] + c["caja"][2]) / 2


def cy(c):
    return (c["caja"][1] + c["caja"][3]) / 2


def leer_nuevos(cajas, mes, donde):
    z = zona(cajas, TITULO_NUEVOS)
    if z is None:
        return None
    cab = sorted([c for c in z if c["texto"] in MESES + ["Sep"]], key=cx)
    if len(cab) != 13:
        avisos.append(f"{donde}: cuadro de nuevos con {len(cab)} meses en la cabecera")
    y_cab = max(c["caja"][3] for c in cab)
    vals = [c for c in z if cy(c) > y_cab and es_valor(c["texto"])]
    ancho = (cx(cab[-1]) - cx(cab[0])) / max(1, len(cab) - 1)
    anio, m = int(mes[:4]), int(mes[5:])
    filas = []
    for k, c in enumerate(cab):
        cerca = [v for v in vals if abs(cx(v) - cx(c)) < ancho / 2]
        valor = numero(min(cerca, key=lambda v: abs(cx(v) - cx(c)))["texto"]) if cerca else 0
        idx = (anio * 12 + m - 1) - (len(cab) - 1 - k)
        periodo = f"{idx // 12}-{idx % 12 + 1:02d}"
        if c["texto"].replace("Sep", "Set") != MESES[idx % 12]:
            avisos.append(f"{donde}: mes '{c['texto']}' no coincide con {periodo}")
        filas.append([periodo, valor])
    return filas


def leer_muertos(cajas, donde):
    z = zona(cajas, TITULO_MUERTOS)
    if z is None:
        return None

    def cabecera(rx):
        return sorted([c for c in z if re.match(rx, c["texto"])], key=cx)

    tot, civ, pnp = cabecera(r"^Total$"), cabecera(r"^Civiles"), cabecera(r"^PNP")
    if len(pnp) < 2:
        pnp = cabecera(r"^FFAA")
    if not (len(tot) == len(civ) == len(pnp) == 2):
        avisos.append(f"{donde}: no se reconoció la cabecera de muertos/heridos")
        return None
    anclas = [cx(c) for c in (tot[0], civ[0], pnp[0], tot[1], civ[1], pnp[1])]
    limite_etiqueta = anclas[0] - (anclas[1] - anclas[0]) * 0.6

    # Los datos empiezan debajo de la cabecera (las cifras de una fila pueden
    # quedar unos píxeles más arriba que su etiqueta, así que se usa el centro).
    fin_cabecera = max(c["caja"][3] for c in tot + civ + pnp)
    datos = [c for c in z if cy(c) > fin_cabecera]
    etiquetas = sorted([c for c in datos if cx(c) < limite_etiqueta and not es_valor(c["texto"])], key=cy)
    valores = [c for c in datos if cx(c) >= limite_etiqueta and es_valor(c["texto"])]

    filas = []  # cada fila: [texto, y_arriba, y_abajo]
    for e in etiquetas:
        if re.match(r"^(TOTAL|CASO|Caso)", e["texto"]) or not filas:
            filas.append([e["texto"], e["caja"][1], e["caja"][3]])
        else:
            filas[-1][0] += " " + e["texto"]
            filas[-1][2] = e["caja"][3]
    # límite entre filas: punto medio entre el fondo de una y el tope de la siguiente
    cortes = [fin_cabecera] + [(filas[k][2] + filas[k + 1][1]) / 2 for k in range(len(filas) - 1)] + [1e9]
    salida = []
    for k, (texto, _, _) in enumerate(filas):
        y_ini, y_fin = cortes[k], cortes[k + 1]
        celdas = [0] * 6
        for v in valores:
            if y_ini <= cy(v) < y_fin:
                j = min(range(6), key=lambda j: abs(anclas[j] - cx(v)))
                celdas[j] = numero(v["texto"])
        texto = re.sub(r"^Caso:", "CASO:", texto).strip()
        salida.append([texto] + celdas)
    return salida


# ---------- comprobación ----------
def revisar_totales(nombre, filas_por_mes, cols):
    for mes, filas in filas_por_mes.items():
        tot = next((f for f in filas if f[0] == "TOTAL"), None)
        if tot is None:
            avisos.append(f"{nombre} {mes}: no tiene fila TOTAL")
            continue
        resto = [f for f in filas if f[0] != "TOTAL"]
        for j, col in enumerate(cols, start=1):
            if col == "pct":
                continue
            s = sum(f[j] for f in resto)
            if s != tot[j]:
                avisos.append(f"{nombre} {mes}: suma de '{col}' = {s}, pero TOTAL dice {tot[j]}")


def escribir(nombre, cabecera, filas_por_mes):
    ruta = SALIDA / nombre
    with ruta.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["mes"] + cabecera)
        for mes in sorted(filas_por_mes):
            for fila in filas_por_mes[mes]:
                w.writerow([mes] + fila)
    return ruta


def main():
    reportes = sorted(p for p in OCR.iterdir() if p.is_dir())
    if not reportes:
        sys.exit(f"No hay resultados de OCR en {OCR}")

    tablas = defaultdict(dict)  # clave -> {mes: filas}
    for rep in reportes:
        mes = mes_de(rep)
        for f, cajas, lineas in paginas(rep):
            donde = f"{rep.name}/{f.stem}"
            for clave, (titulo, _, _, cols) in CUADROS_TEXTO.items():
                filas = leer_cuadro_texto(lineas, titulo, len(cols), donde)
                if filas is not None:
                    tablas[clave][mes] = filas
            filas = leer_nuevos(cajas, mes, donde)
            if filas is not None:
                tablas["nuevos"][mes] = filas
            filas = leer_muertos(cajas, donde)
            if filas is not None:
                tablas["muertos"][mes] = filas

    meses = [mes_de(r) for r in reportes]
    salidas = []
    for clave, (_, archivo, etiqueta, cols) in CUADROS_TEXTO.items():
        revisar_totales(archivo, tablas[clave], cols)
        salidas.append((escribir(archivo, [etiqueta] + cols, tablas[clave]), tablas[clave]))
    salidas.append((escribir("conflictos_nuevos_por_mes.csv", ["periodo", "casos_nuevos"],
                             tablas["nuevos"]), tablas["nuevos"]))
    revisar_totales("muertos_heridos_por_caso.csv", tablas["muertos"], COLS_MUERTOS)
    salidas.append((escribir("muertos_heridos_por_caso.csv", ["lugar_caso"] + COLS_MUERTOS,
                             tablas["muertos"]), tablas["muertos"]))

    print("Filas por mes (incluida la fila TOTAL donde existe):")
    print(f"{'archivo':40}" + "".join(f"{m:>9}" for m in meses) + f"{'total':>8}")
    for ruta, por_mes in salidas:
        n = [len(por_mes.get(m, [])) for m in meses]
        print(f"{ruta.name:40}" + "".join(f"{x:>9}" for x in n) + f"{sum(n):>8}")
    if avisos:
        print("\nAvisos:")
        for a in avisos:
            print(" -", a)


if __name__ == "__main__":
    main()

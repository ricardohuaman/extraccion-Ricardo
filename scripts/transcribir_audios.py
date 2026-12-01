"""Transcribe con faster-whisper los audios de audio/.

Para cada audio guarda en datos/transcripciones/:
  <audio>.json  segmentos con inicio, fin y texto, más los huecos de 3 s o más
                sin texto (música instrumental, ruido o silencio)
  <audio>.txt   transcripción legible, un segmento por renglón con [mm:ss];
                las posibles alucinaciones de Whisper van marcadas con (?)

Los audios ya transcritos se saltan (usa --rehacer para repetir).

Uso (desde la raíz del repositorio):
  .venv\\Scripts\\python.exe scripts\\transcribir_audios.py
  Opciones: --modelo large-v3-turbo|medium|small  --hilos N  --rehacer
"""
import argparse
import json
import os
import re
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ENTRADA = RAIZ / "audio"
SALIDA = RAIZ / "datos" / "transcripciones"
EXT = {".mp3", ".aac", ".ogg", ".wav", ".m4a", ".opus", ".flac"}
# Frases que Whisper suele inventar sobre música instrumental o ruido
ALUCINACIONES = re.compile(r"gracias por ver|suscr[ií]bete|subt[ií]tulos|amara\.org|"
                           r"no olvides suscribirte|like y suscr", re.I)


def mmss(s):
    return f"{int(s // 60):02d}:{int(s % 60):02d}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modelo", default="large-v3-turbo",
                    help="modelo de Whisper (def. large-v3-turbo: preciso y rápido en CPU)")
    ap.add_argument("--hilos", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--rehacer", action="store_true")
    args = ap.parse_args()

    audios = sorted(p for p in ENTRADA.glob("*") if p.suffix.lower() in EXT)
    pendientes = [a for a in audios if args.rehacer or not (SALIDA / f"{a.stem}.json").exists()]
    if not pendientes:
        print("No hay audios nuevos que transcribir.")
        return

    from faster_whisper import WhisperModel

    print(f"Cargando modelo {args.modelo} (CPU, int8, {args.hilos} hilos)...")
    modelo = WhisperModel(args.modelo, device="cpu", compute_type="int8", cpu_threads=args.hilos)
    SALIDA.mkdir(parents=True, exist_ok=True)

    for audio in pendientes:
        t0 = time.time()
        segmentos, info = modelo.transcribe(
            str(audio),
            language="es",
            beam_size=5,
            # Sin filtro de voz (VAD): en radio casi todo va sobre música, y el VAD
            # descarta el canto y a veces la locución con fondo musical.
            vad_filter=False,
            condition_on_previous_text=False,  # evita que repita frases en bucle
        )
        segs = [{"inicio": round(s.start, 2), "fin": round(s.end, 2), "texto": s.text.strip(),
                 "prob_sin_voz": round(s.no_speech_prob, 3), "logprob": round(s.avg_logprob, 3),
                 "posible_alucinacion": bool(ALUCINACIONES.search(s.text))}
                for s in segmentos]

        # tramos sin voz: huecos de 3 s o más entre segmentos
        sin_voz, previo = [], 0.0
        for s in segs + [{"inicio": info.duration, "fin": info.duration}]:
            if s["inicio"] - previo >= 3:
                sin_voz.append({"inicio": round(previo, 2), "fin": round(s["inicio"], 2)})
            previo = max(previo, s["fin"])

        (SALIDA / f"{audio.stem}.json").write_text(json.dumps(
            {"audio": audio.name, "modelo": args.modelo, "duracion": round(info.duration, 2),
             "segmentos": segs, "sin_voz": sin_voz}, ensure_ascii=False, indent=1), encoding="utf-8")
        (SALIDA / f"{audio.stem}.txt").write_text(
            "\n".join(f"[{mmss(s['inicio'])}] {'(?) ' if s['posible_alucinacion'] else ''}{s['texto']}"
                      for s in segs) + "\n", encoding="utf-8")
        print(f"  {audio.name}: {len(segs)} segmentos, {len(sin_voz)} tramos sin voz, "
              f"{info.duration / 60:.1f} min de audio en {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()

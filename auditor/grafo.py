#!/usr/bin/env python3
"""Grafo · el grafo dibuja el camino.

Con Joern, sobre el directorio de la app: por cada fallo demostrado, la
consulta de flujo (camino.sc) desde request.args.get, en la función del
fichero y línea del hallazgo, hasta requests.get. Guarda los pasos con
fichero y línea. Si no hay fallo demostrado, no hay camino que dibujar.

    python auditor/grafo.py --app app --salidas salidas
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

RUIDO = re.compile(r"^(WARNING|INFO|\[INFO|Creating|Loading|Overlay|The graph|closing|Project with|executing|\s*$)")
COLOR = re.compile(r"\x1b\[[0-9;]*m")
AQUI = Path(__file__).parent


def joern(args: list[str], cwd: Path) -> list[str]:
    """Ejecuta un comando de Joern y devuelve sus líneas, sin el ruido ni los colores."""
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"grafo · Joern falló ({args[0]} {args[1]} {args[2]}):\n{r.stderr[-600:]}")
    return [COLOR.sub("", linea) for linea in r.stdout.splitlines() if not RUIDO.match(linea)]


def consultar(cpg: Path, fichero: str, linea: int, cwd: Path) -> tuple[list[str], list[str], list[list[str]]]:
    """Devuelve (cabecera del candidato, líneas de flujo, pasos) tal como los imprime camino.sc."""
    salida = joern(["joern", "--script", str(AQUI / "camino.sc"), "--param", f"cpgFile={cpg}",
                    "--param", f"fichero={fichero}", "--param", f"linea={linea}"], cwd)
    candidato = [l.split("\t")[1:] for l in salida if l.startswith("CANDIDATO\t")]
    flujos = [l.split("\t")[1:] for l in salida if l.startswith("FLUJO\t")]
    pasos = [l.split("\t")[1:] for l in salida if l.startswith("PASO\t")]
    return candidato[0], flujos, pasos


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True, type=Path)
    ap.add_argument("--salidas", required=True, type=Path)
    args = ap.parse_args()
    demostrados = [p for p in json.loads((args.salidas / "prueba.json").read_text(encoding="utf-8"))
                   if p["resultado"] == "demostrado"]
    if not demostrados:
        texto = "Grafo: ningún fallo demostrado; no hay camino que dibujar.\n"
        (args.salidas / "grafo.txt").write_text(texto)
        (args.salidas / "grafo.json").write_text(json.dumps({"caminos": []}, indent=2) + "\n")
        print(texto, end="")
        return

    trabajo = Path(tempfile.mkdtemp(prefix="grafo-"))
    caminos, texto = [], []
    try:
        t0 = time.perf_counter()
        joern(["joern-parse", "--language", "pythonsrc", str(args.app.resolve()), "-o", str(trabajo / "cpg.bin")], trabajo)
        t_parse = time.perf_counter() - t0
        t0 = time.perf_counter()
        for p in demostrados:
            cabecera, flujos, pasos = consultar(trabajo / "cpg.bin", p["fichero"], p["linea"], trabajo)
            funcion = cabecera[1:]
            caminos.append({
                "candidato": p["candidato"], "hallazgo": f"{p['fichero']}:{p['linea']}",
                "funcion": " ".join(funcion), "flujos": len(flujos),
                "camino": [{"fichero": s[1].split(":")[0], "linea": int(s[1].split(":")[1]),
                            "nodo": s[2], "metodo": s[3], "codigo": s[4]} for s in pasos if s[0] == "1"]})
            texto.append(f"candidato {p['candidato']} · {p['tipo']} en {p['fichero']}:{p['linea']} · función {' '.join(funcion)}")
            for f in flujos:
                texto.append(f"flujo {f[0]}: {f[1]} -> {f[2]} ({f[3]} pasos)")
            texto += [f"   {s[1]:<14} {s[2]:<20} metodo={s[3]:<18} {s[4]}" for s in pasos if s[0] == "1"]
            sitios = sorted({s[1] for s in pasos if s[0] == "1"}, key=lambda x: (x.split(":")[0], int(x.split(":")[1])))
            texto += ([f"sitios que toca el camino (fichero:línea): {', '.join(sitios)}"] if sitios
                      else ["flujo: ninguno (Joern no encuentra camino desde request.args.get hasta requests.get)"])
            texto.append("")
        t_consulta = time.perf_counter() - t0
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)

    cabecera = (f"Grafo · Joern sobre {args.app}/ · parse {t_parse:.1f} s · consulta {t_consulta:.1f} s · "
                f"{len(demostrados)} fallo(s) demostrado(s)")
    (args.salidas / "grafo.txt").write_text(cabecera + "\n" + "\n".join(texto))
    (args.salidas / "grafo.json").write_text(json.dumps({
        "parse_s": round(t_parse, 2), "consulta_s": round(t_consulta, 2), "caminos": caminos},
        ensure_ascii=False, indent=2) + "\n")
    print(cabecera + "\n" + "\n".join(texto))


if __name__ == "__main__":
    main()

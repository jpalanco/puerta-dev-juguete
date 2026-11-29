#!/usr/bin/env python3
"""Veredicto · el torno.

Escribe salidas/resumen.md con lo que la prueba decidió y sale con código 1
si hay algún fallo demostrado (el check falla y el merge queda bloqueado) o
con 0 si no. Solo cuenta lo que la prueba demostró: lo que el agente confirmó
sin prueba no cuenta, y lo que desmintió no se descarta si la prueba lo demuestra.

    python auditor/veredicto.py --salidas salidas
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def leer(salidas: Path, nombre: str, por_defecto):
    ruta = salidas / nombre
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else por_defecto


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--salidas", required=True, type=Path)
    args = ap.parse_args()
    s = args.salidas
    candidatos = leer(s, "candidatos.json", [])
    pruebas = {p["candidato"]: p for p in leer(s, "prueba.json", [])}
    caminos = {c["candidato"]: c for c in leer(s, "grafo.json", {"caminos": []})["caminos"]}
    uso = leer(s, "agente_uso.json", [])
    cielo = leer(s, "cielo.json", {})

    def estado(c: dict) -> str:
        return pruebas.get(c["id"], {}).get("resultado", "sin-prueba")

    demostrados = [c for c in candidatos if estado(c) == "demostrado"]
    no_demostrados = [c for c in candidatos if estado(c) == "no-demostrado"]
    sin_prueba = [c for c in candidatos if estado(c) == "sin-prueba"]
    desmentidos = [c for c in candidatos if not c["confirmado"]]
    desmentidos_y_demostrados = [c for c in desmentidos if c in demostrados]
    opinion = {True: "lo confirmó", False: "lo desmintió"}

    lineas = ["# puerta-dev · veredicto del pull request", ""]
    if demostrados:
        lineas += [f"**{len(demostrados)} fallo(s) demostrado(s): el merge queda bloqueado.**", "",
                   "| tipo | ruta | fichero:línea | lo demuestra | el validador |", "|---|---|---|---|---|"]
        for c in demostrados:
            p, g = pruebas[c["id"]], caminos.get(c["id"], {})
            sitio = f"`{c['fichero']}:{c['linea']}`"
            if g.get("camino"):
                sitio += f" → `{g['camino'][-1]['fichero']}:{g['camino'][-1]['linea']}` ({len(g['camino'])} pasos)"
            lineas.append(f"| {c['tipo']} | `GET {p['ruta']}` (`{p['parametro']}`) | {sitio} | `{p['formas'][0]}`"
                          + (f" (también {', '.join('`' + f + '`' for f in p['formas'][1:])})" if len(p["formas"]) > 1 else "")
                          + f" | {opinion[c['confirmado']]} |")
        lineas.append("")
        if desmentidos_y_demostrados:
            lineas += [f"El validador desmintió {len(desmentidos_y_demostrados)} de estos hallazgos; la prueba lo demostró igual.",
                       "Su opinión no impide la prueba: también es un modelo.", ""]
    else:
        lineas += ["**Ningún fallo demostrado: el merge puede seguir.**", ""]

    lineas.append(f"**Probados sin demostración (no cuentan): {len(no_demostrados)}**")
    for c in no_demostrados:
        lineas.append(f"- {c['tipo']} `{c['fichero']}:{c['linea']}` · {pruebas[c['id']]['motivo']}")
    lineas.append(f"\n**Sin prueba (no cuentan): {len(sin_prueba)}**")
    for c in sin_prueba:
        lineas.append(f"- {c['tipo']} `{c['fichero']}:{c['linea']}` · {pruebas[c['id']]['motivo']}")
    lineas.append(f"\n**El validador desmintió: {len(desmentidos)}**")
    for c in desmentidos:
        lineas.append(f"- {c['tipo']} `{c['fichero']}:{c['linea']}` · {c['motivo']}")

    tokens = sum((u["uso"] or {}).get("total_tokens", 0) for u in uso)
    segundos = sum(u["segundos"] for u in uso)
    t = cielo.get("tiempos", {})
    lineas += ["", f"cielo: {cielo.get('funciones', 0)} funciones, {len(cielo.get('tocadas', []))} tocadas, "
               f"{t.get('total_s', 0)} s · agente: {len(uso)} llamadas, {tokens} tokens, {segundos:.0f} s · "
               f"prueba: {len(no_demostrados) + len(demostrados)} probado(s) · grafo: "
               f"{sum(1 for c in caminos.values() if c['camino'])} camino(s)"]
    (s / "resumen.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("\n".join(lineas))
    raise SystemExit(1 if demostrados else 0)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Veredicto · el torno.

Escribe salidas/resumen.md con lo que la prueba decidió y sale con código 1
si hay algún fallo demostrado (el check falla y el merge queda bloqueado) o
con 0 si no. Lo que el agente confirmó sin prueba no cuenta.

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
    demostrados = [c for c in candidatos if pruebas.get(c["id"], {}).get("resultado") == "demostrado"]
    sin_prueba = [c for c in candidatos if c["confirmado"] and c not in demostrados]
    refutados = [c for c in candidatos if not c["confirmado"]]

    lineas = ["# puerta-dev · veredicto del pull request", ""]
    if demostrados:
        lineas += [f"**{len(demostrados)} fallo(s) demostrado(s): el merge queda bloqueado.**", "",
                   "| tipo | ruta | fichero:línea | lo demuestra |", "|---|---|---|---|"]
        for c in demostrados:
            p, g = pruebas[c["id"]], caminos.get(c["id"], {})
            ruta = f"`GET {p['ruta']}` (`{p['parametro']}`)" if p["resultado"] == "demostrado" else "—"
            sitio = f"`{c['fichero']}:{c['linea']}`"
            if g.get("camino"):
                sitio += f" → `{g['camino'][-1]['fichero']}:{g['camino'][-1]['linea']}` ({len(g['camino'])} pasos)"
            lineas.append(f"| {c['tipo']} | {ruta} | {sitio} | `{p['formas'][0]}`"
                          + (f" (también {', '.join('`' + f + '`' for f in p['formas'][1:])})" if len(p["formas"]) > 1 else "") + " |")
        lineas.append("")
    else:
        lineas += ["**Ningún fallo demostrado: el merge puede seguir.**", ""]

    lineas.append(f"**Confirmados sin prueba (no cuentan): {len(sin_prueba)}**")
    for c in sin_prueba:
        lineas.append(f"- {c['tipo']} `{c['fichero']}:{c['linea']}` · {pruebas.get(c['id'], {}).get('motivo', 'sin demostrar')}")
    lineas.append(f"\n**Desmentidos por el validador: {len(refutados)}**")
    for c in refutados:
        lineas.append(f"- {c['tipo']} `{c['fichero']}:{c['linea']}` · {c['motivo']}")

    tokens = sum((u["uso"] or {}).get("total_tokens", 0) for u in uso)
    segundos = sum(u["segundos"] for u in uso)
    t = cielo.get("tiempos", {})
    lineas += ["", f"cielo: {cielo.get('funciones', 0)} funciones, {len(cielo.get('tocadas', []))} tocadas, "
               f"{t.get('total_s', 0)} s · agente: {len(uso)} llamadas, {tokens} tokens, {segundos:.0f} s · "
               f"prueba: {len(pruebas)} candidato(s) · grafo: {sum(1 for c in caminos.values() if c['camino'])} camino(s)"]
    (s / "resumen.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("\n".join(lineas))
    raise SystemExit(1 if demostrados else 0)


if __name__ == "__main__":
    main()

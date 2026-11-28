#!/usr/bin/env python3
"""Puerta · orquesta las cinco piezas del auditor, en orden.

    cielo → agente → prueba → grafo → veredicto

Si una pieza falla, el job falla (y con él el check). El código de salida es
el del veredicto: 1 si hay algún fallo demostrado, 0 si no.

    python auditor/puerta.py --base origin/dev --head HEAD --app app --salidas salidas
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

PIEZAS = [  # cada pieza, con las opciones que recibe
    ("cielo.py", ["--repo", "--base", "--head", "--app", "--salidas"]),
    ("agente.py", ["--salidas"]),
    ("prueba.py", ["--app", "--salidas"]),
    ("grafo.py", ["--app", "--salidas"]),
    ("veredicto.py", ["--salidas"]),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".", help="la raíz del repositorio (por defecto, la actual)")
    ap.add_argument("--base", default="origin/dev", help="la rama de destino del pull request")
    ap.add_argument("--head", default="HEAD", help="la rama del pull request")
    ap.add_argument("--app", default="app", help="la carpeta con el código de la app")
    ap.add_argument("--salidas", default="salidas", help="donde se escriben las salidas del auditor")
    args = ap.parse_args()
    Path(args.salidas).mkdir(parents=True, exist_ok=True)
    aqui = Path(__file__).parent
    codigo = 0
    for pieza, opciones in PIEZAS:
        comando = [sys.executable, str(aqui / pieza)] + [f"--{o}={getattr(args, o)}" for o in opciones]
        print(f"\n=== {pieza} ===", flush=True)
        codigo = subprocess.run(comando).returncode
        if codigo and pieza != PIEZAS[-1][0]:
            sys.exit(codigo)  # una pieza rota falla el job; solo el veredicto decide con 1
    sys.exit(codigo)


if __name__ == "__main__":
    main()

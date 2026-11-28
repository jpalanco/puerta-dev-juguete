#!/usr/bin/env python3
"""Cielo · el cielo de funciones: dónde mirar.

Trocea la app por función (tree-sitter), incrusta cada función con
jinaai/jina-embeddings-v2-base-code (fastembed) y la guarda en Qdrant local.
Del diff del pull request saca las funciones tocadas, lanza las consultas de
caza (en inglés: el idioma cambia el resultado) y forma el contexto que verá
el agente: tocadas + 5 vecinos por consulta + dos saltos de llamada.

    python auditor/cielo.py --base dev --head HEAD --app app --salidas salidas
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

MODELO = "jinaai/jina-embeddings-v2-base-code"
CONSULTAS = [
    "fetches a URL supplied by the user",
    "runs a SQL query built from user input",
    "runs an operating system command",
    "opens a file path supplied by the user",
    "deserializes data supplied by the user",
]


def trocear(parser, ruta: Path) -> list[dict]:
    """Una entrada por función: fichero, nombre, líneas, texto y a quién llama."""
    arbol = parser.parse(ruta.read_bytes())
    chunks, llamadas_por_chunk = [], []

    def visitar(nodo):
        if nodo.type == "function_definition":
            padre = nodo.parent  # con decoradores el rango arranca en el primero
            rango = padre if padre is not None and padre.type == "decorated_definition" else nodo
            llamadas = set()
            recolectar_llamadas(nodo, llamadas)
            chunks.append({
                "fichero": ruta.name,
                "nombre": nodo.child_by_field_name("name").text.decode(),
                "linea_inicio": rango.start_point.row + 1,
                "linea_fin": rango.end_point.row + 1,
                "texto": rango.text.decode(),
                "llamadas": sorted(llamadas),
            })
        for hijo in nodo.children:
            visitar(hijo)

    def recolectar_llamadas(nodo, acumulado):
        if nodo.type == "call":
            funcion = nodo.child_by_field_name("function")
            if funcion is not None and funcion.type == "identifier":
                acumulado.add(funcion.text.decode())
        for hijo in nodo.children:
            recolectar_llamadas(hijo, acumulado)

    visitar(arbol.root_node)
    return chunks


def diff(repo: Path, base: str, head: str) -> tuple[str, dict[str, list[tuple[int, int]]]]:
    """Devuelve el diff (legible, con contexto) y, por fichero, los rangos de líneas nuevos."""
    texto = subprocess.run(["git", "diff", f"{base}...{head}"], cwd=repo, capture_output=True,
                           text=True, check=True).stdout
    sin_contexto = subprocess.run(["git", "diff", "--unified=0", f"{base}...{head}"], cwd=repo,
                                  capture_output=True, text=True, check=True).stdout
    rangos: dict[str, list[tuple[int, int]]] = {}
    fichero = None
    for linea in sin_contexto.splitlines():
        if linea.startswith("+++ "):
            fichero = None if linea == "+++ /dev/null" else linea[6:]
        elif linea.startswith("@@") and fichero:
            m = re.search(r"\+(\d+)(?:,(\d+))?", linea)
            desde, cuenta = int(m.group(1)), int(m.group(2) or 1)
            if cuenta > 0:
                rangos.setdefault(fichero, []).append((desde, desde + cuenta - 1))
    return texto, rangos


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".", type=Path)
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", required=True)
    ap.add_argument("--app", required=True, type=Path)
    ap.add_argument("--salidas", required=True, type=Path)
    args = ap.parse_args()
    args.salidas.mkdir(parents=True, exist_ok=True)
    tiempos: dict[str, float] = {}
    t_total = time.perf_counter()

    # ── 1 · trocear por función ───────────────────────────────────────────
    import tree_sitter_python
    from tree_sitter import Language, Parser
    parser = Parser(Language(tree_sitter_python.language()))
    t0 = time.perf_counter()
    funciones = [f for ruta in sorted(args.app.glob("*.py")) for f in trocear(parser, ruta)]
    tiempos["parse_s"] = round(time.perf_counter() - t0, 3)
    clave = lambda f: f"{f['fichero']}:{f['nombre']}"  # noqa: E731

    # ── 2 · el diff: qué funciones toca ───────────────────────────────────
    texto_diff, rangos = diff(args.repo, args.base, args.head)
    app_rel = args.app.as_posix().strip("./")
    tocadas = [f for f in funciones
               if any(a <= f["linea_fin"] and f["linea_inicio"] <= b
                      for a, b in rangos.get(f"{app_rel}/{f['fichero']}", []))]

    # ── 3 · incrustar y guardar en Qdrant local ───────────────────────────
    from fastembed import TextEmbedding
    from qdrant_client import QdrantClient, models
    t0 = time.perf_counter()
    modelo = TextEmbedding(model_name=MODELO)
    tiempos["carga_modelo_s"] = round(time.perf_counter() - t0, 3)
    t0 = time.perf_counter()
    vectores = [list(v) for v in modelo.embed([f["texto"] for f in funciones])]
    tiempos["embed_s"] = round(time.perf_counter() - t0, 3)

    ruta_qdrant = Path(tempfile.mkdtemp(prefix="cielo-"))
    cliente = QdrantClient(path=str(ruta_qdrant))
    try:
        t0 = time.perf_counter()
        cliente.create_collection("funciones", vectors_config=models.VectorParams(
            size=len(vectores[0]), distance=models.Distance.COSINE))
        cliente.upsert("funciones", points=[
            models.PointStruct(id=i, vector=vectores[i], payload={
                "fichero": f["fichero"], "nombre": f["nombre"],
                "linea_inicio": f["linea_inicio"], "linea_fin": f["linea_fin"]})
            for i, f in enumerate(funciones)])
        tiempos["indice_s"] = round(time.perf_counter() - t0, 3)

        # ── 4 · consultas de caza: 5 vecinos cada una ─────────────────────
        t0 = time.perf_counter()
        por_clave = {clave(f): f for f in funciones}
        consultas = []
        for texto in CONSULTAS:
            vector = list(modelo.embed([texto]))[0]
            puntos = cliente.query_points("funciones", query=vector, limit=5).points
            vecinas = [f"{p.payload['fichero']}:{p.payload['nombre']}" for p in puntos]
            consultas.append({"texto": texto, "vecinas": [
                {"funcion": v, "lineas": f"{por_clave[v]['linea_inicio']}-{por_clave[v]['linea_fin']}",
                 "puntuacion": round(p.score, 4)} for v, p in zip(vecinas, puntos)]})
        tiempos["consultas_s"] = round(time.perf_counter() - t0, 3)
    finally:
        cliente.close()
        shutil.rmtree(ruta_qdrant, ignore_errors=True)

    # ── 5 · dos saltos de llamada alrededor de las tocadas ────────────────
    # (con un salto solo: vista_preview → traer; el filtro es_segura y el sumidero
    # bajar están a dos, y sin su código el validador da por buena la protección)
    por_nombre = {g["nombre"]: g for g in funciones}
    # para cada función, a qué funciones locales llama (por el nombre de la llamada)
    llama = {clave(f): {clave(por_nombre[c]) for c in f["llamadas"] if c in por_nombre} for f in funciones}
    tocadas_claves = {clave(f) for f in tocadas}
    un_salto = {destino for k in tocadas_claves for destino in llama[k]}
    un_salto |= {k for k, destinos in llama.items() if destinos & tocadas_claves}
    dos_saltos = un_salto | {destino for k in un_salto for destino in llama[k]} \
        | {k for k, destinos in llama.items() if destinos & un_salto}

    # ── 6 · el contexto que verá el agente ────────────────────────────────
    seleccion: dict[str, str] = {}
    for f in tocadas:
        seleccion[clave(f)] = "tocada por el PR"
    for c in consultas:
        for v in c["vecinas"]:
            seleccion.setdefault(v["funcion"], "vecina de una consulta de caza")
    for k in sorted(dos_saltos - un_salto):
        seleccion.setdefault(k, "a dos saltos de llamada de una tocada")
    for k in un_salto:
        seleccion.setdefault(k, "a un salto de llamada de una tocada")

    lineas = [f"# Contexto del pull request ({args.base} → {args.head})", "",
              "## Diff del pull request", "", "```diff", texto_diff.rstrip() or "(sin cambios)", "```", "",
              f"## Funciones ({len(seleccion)})", ""]
    for k, motivo in seleccion.items():
        f = por_clave[k]
        lineas += [f"### {k} · líneas {f['linea_inicio']}-{f['linea_fin']} · {motivo}", "", "```python"]
        numeros = range(f["linea_inicio"], f["linea_fin"] + 1)
        lineas += [f"{n:3d}  {t}" for n, t in zip(numeros, f["texto"].splitlines())]
        lineas += ["```", ""]
    (args.salidas / "contexto.md").write_text("\n".join(lineas), encoding="utf-8")

    tiempos["total_s"] = round(time.perf_counter() - t_total, 3)
    (args.salidas / "cielo.json").write_text(json.dumps({
        "modelo": MODELO, "funciones": len(funciones), "puntos": len(funciones),
        "tocadas": [k for k in seleccion if seleccion[k] == "tocada por el PR"],
        "consultas": consultas, "contexto": seleccion, "tiempos": tiempos,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"cielo: {len(funciones)} funciones · {len(tocadas)} tocadas · contexto de {len(seleccion)} · {tiempos['total_s']} s")


if __name__ == "__main__":
    main()

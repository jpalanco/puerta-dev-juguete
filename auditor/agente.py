#!/usr/bin/env python3
"""Agente · el abogado del diablo.

Dos llamadas al modelo por HTTP (formato compatible con OpenAI):
  (a) el cazador: con el diff y el contexto, devuelve hasta 5 candidatos;
  (b) el validador: una llamada nueva por candidato, sin la conversación
      anterior, con el código: su trabajo es DESMENTIR el hallazgo.
Falla cerrado: si el modelo no responde o el JSON no se lee tras dos
intentos, este paso da error (y con él el job).

    python auditor/agente.py --salidas salidas
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

GATEWAY = os.environ.get("GATEWAY_URL", "http://localhost:18787/v1")
CLAVE = os.environ.get("GATEWAY_API_KEY", "local")
MODELO = os.environ.get("GATEWAY_MODEL", "glm-5.4")

CAZADOR = """Eres el cazador de una auditoría de código. Vas a recibir el diff de un pull request
y el contexto: las funciones que toca el cambio y las más cercanas por significado y por llamada.
Busca fallos de seguridad que el pull request introduce o vuelve alcanzables. Solo cuentan los
que pasan por líneas del diff; lo que ya estaba y el diff no toca, no.

Un candidato es una acusación, no un veredicto: si el fallo depende de una función cuyo código
no está en el contexto (un filtro, por ejemplo), propón el candidato igual; luego lo desmiente
el validador y lo decide la prueba. Un candidato por fallo: no repitas la misma ruta con otra
forma de explotarlo.

Responde SOLO con un JSON: {"candidatos": [...]} con cinco como máximo. Cada candidato:
{"tipo": "<el CWE, como CWE-NNN>", "fichero": "<nombre del fichero>", "linea": <número de línea>,
"descripcion": "<qué falla y por qué>", "source": "<dónde entra el dato del usuario>",
"sink": "<dónde se usa de forma peligrosa>", "ruta": "<ruta HTTP>" o null, "parametro": "<nombre>" o null}
- linea: la del source, donde entra el dato del usuario, según los números de línea del contexto.
- ruta y parametro: solo si se puede probar con una petición HTTP a la app; si no, null.
Si el diff no toca código o no hay fallo, responde {"candidatos": []}."""

VALIDADOR = """Eres el abogado del diablo de una auditoría de código. Otro agente ha propuesto el
hallazgo de abajo sobre el código del contexto. Tu trabajo es DESMENTIR este hallazgo: busca la
razón por la que NO es un fallo real (el dato no llega, un filtro lo corta, el sink no es
peligroso, no está en el diff). Solo si no lo consigues, dalo por confirmado.

Responde SOLO con un JSON: {"confirmado": "sí" | "no", "motivo": "una frase"}"""

uso: list[dict] = []


def registrar(paso: str, intento: int, t0: float, uso_api: dict | None, error: str | None, salidas: Path) -> None:
    llamada = {"paso": paso, "intento": intento, "modelo": MODELO,
               "segundos": round(time.perf_counter() - t0, 2), "uso": uso_api, "error": error}
    uso.append(llamada)
    (salidas / "agente_uso.json").write_text(json.dumps(uso, ensure_ascii=False, indent=2) + "\n")
    tokens = (uso_api or {}).get("total_tokens", "-")
    print(f"agente · {paso} · intento {intento} · {llamada['segundos']} s · {tokens} tokens"
          + (f" · {error}" if error else ""))


def llamar(mensajes: list[dict], paso: str, intento: int, salidas: Path) -> str:
    """Una petición al gateway; si no responde, el paso falla (fallo cerrado)."""
    cuerpo = {"model": MODELO, "messages": mensajes, "max_tokens": 4000, "temperature": 0}
    peticion = urllib.request.Request(
        f"{GATEWAY}/chat/completions", data=json.dumps(cuerpo).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {CLAVE}"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(peticion, timeout=600) as respuesta:
            datos = json.load(respuesta)
    except (urllib.error.URLError, TimeoutError, OSError, KeyError, ValueError) as e:
        registrar(paso, intento, t0, None, f"el gateway no respondió: {e}", salidas)
        raise SystemExit(f"agente · fallo cerrado: {paso}, el gateway no respondió ({e})")
    registrar(paso, intento, t0, datos.get("usage", {}), None, salidas)
    return datos["choices"][0]["message"].get("content") or ""


def json_de(texto: str):
    """El JSON de una respuesta que puede venir entre vallas ``` o con texto alrededor."""
    texto = re.sub(r"^```(?:json)?|```$", "", texto.strip(), flags=re.M).strip()
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        pass
    for abre, cierra in (("{", "}"), ("[", "]")):
        i, j = texto.find(abre), texto.rfind(cierra)
        if i != -1 and j > i:
            try:
                return json.loads(texto[i:j + 1])
            except json.JSONDecodeError:
                pass
    raise ValueError("sin JSON legible")


def preguntar(mensajes: list[dict], paso: str, salidas: Path) -> dict:
    """Hace la llamada y lee el JSON; dos intentos; si tampoco, el paso falla."""
    conversacion = list(mensajes)
    for intento in (1, 2):
        respuesta = llamar(conversacion, paso, intento, salidas)
        try:
            return json_de(respuesta)
        except ValueError:
            conversacion += [{"role": "assistant", "content": respuesta},
                             {"role": "user", "content": "Tu respuesta no era un JSON válido. Devuelve SOLO el JSON."}]
    raise SystemExit(f"agente · fallo cerrado: {paso}, sin JSON legible tras dos intentos")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--salidas", required=True, type=Path)
    args = ap.parse_args()
    contexto = (args.salidas / "contexto.md").read_text(encoding="utf-8")

    # ── (a) el cazador ────────────────────────────────────────────────────
    cazado = preguntar([{"role": "system", "content": CAZADOR}, {"role": "user", "content": contexto}],
                       "cazador", args.salidas)
    candidatos, vistos = [], set()
    for c in cazado.get("candidatos", [])[:5]:
        nuevo = {
            "id": len(candidatos) + 1, "tipo": str(c.get("tipo", "")).upper(),
            "fichero": str(c.get("fichero", "")).split("/")[-1],  # el nombre, sin la carpeta
            "linea": int(c.get("linea") or 0), "descripcion": c.get("descripcion", ""),
            "source": c.get("source", ""), "sink": c.get("sink", ""),
            "ruta": c.get("ruta"), "parametro": c.get("parametro"), "confirmado": False, "motivo": ""}
        huella = (nuevo["tipo"], nuevo["ruta"], nuevo["parametro"])
        if huella in vistos:
            continue  # el mismo fallo en la misma ruta cuenta una vez
        vistos.add(huella)
        candidatos.append(nuevo)

    # ── (b) el validador: una llamada nueva por candidato ─────────────────
    for c in candidatos:
        hallazgo = json.dumps({k: c[k] for k in ("tipo", "fichero", "linea", "descripcion", "source", "sink")},
                              ensure_ascii=False, indent=2)
        veredicto = preguntar([{"role": "system", "content": VALIDADOR},
                               {"role": "user", "content": f"## Hallazgo a desmentir\n```json\n{hallazgo}\n```\n\n{contexto}"}],
                              f"validador #{c['id']}", args.salidas)
        siono = veredicto.get("confirmado", "no")
        c["confirmado"] = siono if isinstance(siono, bool) else str(siono).strip().lower() in ("sí", "si", "s", "yes", "true")
        c["motivo"] = str(veredicto.get("motivo", ""))

    (args.salidas / "candidatos.json").write_text(json.dumps(candidatos, ensure_ascii=False, indent=2) + "\n")
    print(f"agente: {len(candidatos)} candidatos · {sum(c['confirmado'] for c in candidatos)} confirmados")


if __name__ == "__main__":
    main()

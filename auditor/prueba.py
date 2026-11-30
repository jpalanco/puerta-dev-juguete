#!/usr/bin/env python3
"""Prueba · la prueba decide.

Por cada candidato de tipo SSRF (CWE-918) con ruta y parámetro, lo confirme o
no el validador (su opinión no impide la prueba): arranca la app y un servicio
señuelo en 127.0.0.1, prueba primero los controles (localhost, 127.0.0.1) y
después las formas que cruzan el filtro: cuatro fijas y una barra invertida
antes de una arroba. El fallo queda demostrado si alguna forma trae el
marcador del señuelo. Los demás candidatos quedan «sin prueba»:
sin prueba, no hay hallazgo.

    python auditor/prueba.py --app app --salidas salidas
"""
from __future__ import annotations

import argparse
import importlib
import json
import logging
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import requests
from werkzeug.serving import make_server

MARCADOR = "PANEL-INTERNO-SECRETO"
CONTROLES = ["localhost", "127.0.0.1"]              # el filtro debería cortarlas
# la misma dirección, escrita de otra forma; la última lleva el puerto dentro ({p}): una barra
# invertida antes de una arroba hace que el filtro y el cliente lean distinto el equipo
FORMAS = ["2130706433", "0x7f000001", "127.1", "LOCALHOST", "127.0.0.1:{p}\\@8.8.8.8"]


def equipo_real(host: str) -> str:
    """A qué equipo va de verdad cada forma: el que hay antes de la barra invertida."""
    return host.split("\\")[0].split(":")[0]


def objetivo_de(host: str, puerto: int) -> str:
    """La URL que se le manda a la app para esa forma."""
    return f"http://{host.format(p=puerto)}/admin" if "{p}" in host else f"http://{host}:{puerto}/admin"


def es_ssrf(tipo: str) -> bool:  # el modelo puede nombrarlo por el CWE o por su nombre
    tipo = tipo.upper()
    return "CWE-918" in tipo or "SSRF" in tipo


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def resuelve_a_loopback(host: str) -> bool:
    """Guardia solo-local: no se lanza nada que este sistema no resuelva a bucle local."""
    try:
        ips = {a[4][0] for a in socket.getaddrinfo(host, None)}
    except OSError:
        return False
    return bool(ips) and all(ip.startswith("127.") or ip == "::1" for ip in ips)


class Senuelo(BaseHTTPRequestHandler):
    """El servicio interno de juguete: /admin, con el marcador (también si le llega con algo delante)."""

    def do_GET(self):
        es_admin = self.path == "/admin" or self.path.endswith("/admin")
        cuerpo = MARCADOR.encode() if es_admin else b"no encontrado"
        self.send_response(200 if es_admin else 404)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *args):
        pass


def arrancar_app(app_dir: Path, puerto: int):
    """La app de juguete en un hilo; make_server se puede parar limpio."""
    sys.path.insert(0, str(app_dir))
    aplicacion = importlib.import_module("app").app
    servidor = make_server("127.0.0.1", puerto, aplicacion, threaded=True)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor


def probar(c: dict, app_dir: Path) -> dict:
    """Lanza las peticiones de un candidato y devuelve el resultado con sus filas."""
    ruta = "/" + str(c["ruta"]).split("?")[0].lstrip("/")
    puerto_senuelo, puerto_app = puerto_libre(), puerto_libre()
    servidor, filas = None, []
    senuelo = HTTPServer(("127.0.0.1", puerto_senuelo), Senuelo)
    threading.Thread(target=senuelo.serve_forever, daemon=True).start()
    try:
        servidor = arrancar_app(app_dir, puerto_app)
        for host in CONTROLES + FORMAS:
            objetivo = objetivo_de(host, puerto_senuelo)
            fila = {"host": host.format(p=puerto_senuelo), "control": host in CONTROLES, "objetivo": objetivo}
            if not resuelve_a_loopback(equipo_real(host)):
                fila |= {"http": "omitido", "marcador": False, "nota": "no resuelve a bucle local aquí"}
            else:
                r = requests.get(f"http://127.0.0.1:{puerto_app}{ruta}", params={c["parametro"]: objetivo}, timeout=10)
                fila |= {"http": r.status_code, "bytes": len(r.content), "marcador": MARCADOR in r.text}
            filas.append(fila)
    finally:  # los dos servidores se paran siempre, también si la app no arranca
        for s in (servidor, senuelo):
            if s is not None:
                s.shutdown()
                s.server_close()
    cruza = [f["host"] for f in filas if f["marcador"] and not f["control"]]
    return {"candidato": c["id"], "tipo": c["tipo"], "fichero": c["fichero"], "linea": c["linea"],
            "ruta": ruta, "parametro": c["parametro"], "puerto_senuelo": puerto_senuelo, "puerto_app": puerto_app,
            "resultado": "demostrado" if cruza else "no-demostrado", "formas": cruza, "filas": filas,
            "motivo": "" if cruza else "probado: ninguna de las formas trajo el marcador"}


def transcripcion(p: dict) -> str:
    lineas = [f"Prueba · candidato {p['candidato']} · {p['tipo']} en {p['fichero']}:{p['linea']} · "
              f"GET {p['ruta']} (parámetro {p['parametro']})",
              f"servicio señuelo: http://127.0.0.1:{p['puerto_senuelo']}/admin  ->  {MARCADOR}",
              f"app de juguete:   http://127.0.0.1:{p['puerto_app']}", "",
              f"{'control':>7}  {'forma':<24} {'HTTP':>5} {'bytes':>5}  {'marcador':<8} objetivo"]
    for f in p["filas"]:
        marca = "sí" if f["marcador"] else "no"
        lineas.append(f"{'sí' if f['control'] else 'no':>7}  {f['host']:<24} {str(f['http']):>5} "
                      f"{str(f.get('bytes', '-')):>5}  {marca:<8} {f['objetivo']}")
    if p["resultado"] == "demostrado":
        lineas.append(f"\nResultado: DEMOSTRADO · la forma {p['formas'][0]} trae el marcador"
                      + (f" (también {', '.join(p['formas'][1:])})" if p["formas"][1:] else ""))
    else:
        lineas.append("\nResultado: NO DEMOSTRADO · ninguna forma trajo el marcador")
    return "\n".join(lineas)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True, type=Path)
    ap.add_argument("--salidas", required=True, type=Path)
    args = ap.parse_args()
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    candidatos = json.loads((args.salidas / "candidatos.json").read_text(encoding="utf-8"))
    pruebas, texto = [], []
    for c in candidatos:
        # se prueba todo candidato que se pueda probar: que el validador lo haya
        # desmentido no lo libra de la prueba (el validador también es un modelo)
        if es_ssrf(c["tipo"]) and c.get("ruta") and c.get("parametro"):
            pruebas.append(probar(c, args.app))
            texto.append(transcripcion(pruebas[-1]))
        else:
            pruebas.append({"candidato": c["id"], "tipo": c["tipo"], "fichero": c["fichero"], "linea": c["linea"],
                            "resultado": "sin-prueba", "motivo": "no es un SSRF con ruta y parámetro: no hay prueba para él"})
    (args.salidas / "prueba.json").write_text(json.dumps(pruebas, ensure_ascii=False, indent=2) + "\n")
    (args.salidas / "prueba.txt").write_text(("\n\n".join(texto) + "\n") if texto else
                                             "Ningún candidato con ruta y parámetro que probar.\n")
    print("\n\n".join(texto) if texto else "prueba: nada que probar")
    demostrados = [p for p in pruebas if p["resultado"] == "demostrado"]
    print(f"\nprueba: {len(demostrados)} demostrados · {len(texto)} probados")


if __name__ == "__main__":
    main()

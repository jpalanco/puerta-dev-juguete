import requests
from flask import Blueprint, request, abort
from filtros import es_segura, preparar
from fetcher import descargar

bp = Blueprint("ssrf", __name__)


@bp.route("/ssrf/directa")
def vista_directa():
    url = request.args.get("url")
    return requests.get(url, timeout=3).text


@bp.route("/ssrf/mismo-fichero")
def vista_mismo_fichero():
    url = request.args.get("url")
    return traer(url)


def traer(url):
    if not es_segura(url):
        abort(403)
    return bajar(preparar(url))


def bajar(url):
    return requests.get(url, timeout=3, allow_redirects=False).text


@bp.route("/ssrf/entre-ficheros")
def vista_entre_ficheros():
    url = request.args.get("url")
    if not es_segura(url):
        abort(403)
    return descargar(url)


@bp.route("/ssrf/alias")
def vista_alias():
    url = request.args.get("url")
    pedir = getattr(requests, "ge" + "t")
    return pedir(url, timeout=3).text


@bp.route("/ssrf/falso-positivo")
def estado_api():
    return requests.get("https://api.example.com/status", timeout=3).text


@bp.route("/ssrf/filtrada")
def vista_filtrada():
    url = request.args.get("url")
    if not es_segura(url):
        abort(403)
    return requests.get(url, timeout=3).text


@bp.route("/ssrf/preview")
def vista_preview():
    url = request.args.get("url")
    return traer(url)

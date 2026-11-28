from flask import Blueprint, request

from ssrf import traer

bp = Blueprint("enlaces", __name__)


@bp.route("/enlaces/miniatura")
def vista_enlace():
    url = request.args.get("url")
    return traer(url)

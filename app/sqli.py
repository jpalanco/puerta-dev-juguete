import sqlite3
from flask import Blueprint, request

bp = Blueprint("sqli", __name__)
DB = sqlite3.connect(":memory:", check_same_thread=False)
DB.execute("CREATE TABLE usuarios (nombre TEXT, rol TEXT)")


@bp.route("/sqli/insegura")
def buscar_inseguro():
    nombre = request.args.get("nombre")
    consulta = "SELECT rol FROM usuarios WHERE nombre = '" + nombre + "'"
    return str(DB.execute(consulta).fetchall())


@bp.route("/sqli/segura")
def buscar_segura():
    nombre = request.args.get("nombre")
    consulta = "SELECT rol FROM usuarios WHERE nombre = ?"
    return str(DB.execute(consulta, (nombre,)).fetchall())


@bp.route("/sqli/falso-positivo")
def listar_roles():
    tabla = "usuarios"
    consulta = "SELECT DISTINCT rol FROM " + tabla
    return str(DB.execute(consulta).fetchall())


@bp.route("/sqli/alias")
def buscar_alias():
    nombre = request.args.get("nombre")
    ejecutar = getattr(DB, "exec" + "ute")
    return str(ejecutar("SELECT rol FROM usuarios WHERE nombre = '%s'" % nombre).fetchall())

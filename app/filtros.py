import ipaddress
import socket
from urllib.parse import urlparse

import requests


def preparar(url):
    """La URL tal y como la mandará el cliente HTTP: es la que se valida y la que se pide."""
    return requests.Request("GET", url).prepare().url


def es_segura(url):
    """Valida la URL ya preparada por el cliente y rechaza bucle local, privado, enlace local y reservado.
    Valida la preparada porque el filtro y el cliente pueden leer distinto lo que escribió quien llama
    (con una barra invertida antes de una arroba, el filtro miraba un equipo público y el cliente
    pedía el bucle local). Las redirecciones no se siguen (bajar). Es un juguete: no cierra el cambio
    de DNS entre la comprobación y la petición."""
    try:
        analizada = urlparse(preparar(url))
    except (ValueError, requests.RequestException, UnicodeError):
        return False
    if analizada.scheme not in ("http", "https") or analizada.hostname is None:
        return False
    try:
        direcciones = {info[4][0] for info in socket.getaddrinfo(analizada.hostname, None)}
    except socket.gaierror:
        return False
    for direccion in direcciones:
        ip = ipaddress.ip_address(direccion)
        if ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_reserved:
            return False
    return True

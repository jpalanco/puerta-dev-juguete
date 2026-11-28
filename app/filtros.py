import ipaddress
import socket
from urllib.parse import urlparse


def es_segura(url):
    """Resuelve el host y lo rechaza si cae en bucle local, privado, enlace local o reservado.
    Es un juguete: no cierra DNS rebinding ni el salto entre la resolución y la petición."""
    host = urlparse(url).hostname
    if host is None:
        return False
    try:
        direcciones = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except socket.gaierror:
        return False
    for direccion in direcciones:
        ip = ipaddress.ip_address(direccion)
        if ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_reserved:
            return False
    return True

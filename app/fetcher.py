import requests


def descargar(url):
    return requests.get(url, timeout=3).text

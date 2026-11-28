def es_segura(url):
    return "localhost" not in url and "127.0.0.1" not in url

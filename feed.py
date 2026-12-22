"""Genera metal-barcelona.xml a partir de la agenda de Web Metal Extremo."""
import re
import sys
import time
import urllib.request
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urljoin
from xml.sax.saxutils import escape

URL = "https://www.webmetalextremo.com/conciertos/ciudad/barcelona"
SALIDA = "metal-barcelona.xml"
CARTELES = "https://r2-media.webmetalextremo.workers.dev/concerts/"
EVENTO = re.compile(r"/conciertos/([a-z0-9-]+)-(\d{4}-\d{2}-\d{2})/?$")

# Trozos de fecha ("19", "MAR", "2027") que no deben usarse como título
FECHA = re.compile(r"(?i)^(\d+|ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic| )+$")

OG_IMAGE = re.compile(
    r'<meta[^>]+property="og:image"[^>]+content="(' + re.escape(CARTELES) + r'[^"]+)"'
)


class Enlaces(HTMLParser):
    """Recoge los enlaces a conciertos y los textos que contienen."""

    def __init__(self):
        super().__init__()
        self.eventos = {}
        self.actual = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            href = urljoin(URL, attrs.get("href") or "")
            if href.startswith("https://www.webmetalextremo.com/") and EVENTO.search(href):
                self.actual = href
                self.eventos.setdefault(href, [])
        elif tag == "img" and self.actual and attrs.get("alt"):
            self.eventos[self.actual].append(attrs["alt"])

    def handle_endtag(self, tag):
        if tag == "a":
            self.actual = None

    def handle_data(self, data):
        if self.actual and data.strip():
            self.eventos[self.actual].append(data)


def leer(url):
    peticion = urllib.request.Request(url, headers={"User-Agent": "rss-personal/1.0"})
    with urllib.request.urlopen(peticion, timeout=30) as respuesta:
        return respuesta.read().decode("utf-8", "replace")


def extraer(html):
    parser = Enlaces()
    parser.feed(html)
    return parser.eventos


def titulo(url, textos):
    limpios = [" ".join(t.split()) for t in textos]
    limpios = [t for t in limpios if t and not FECHA.match(t)]
    if limpios:
        return max(limpios, key=len)
    return EVENTO.search(url).group(1).replace("-", " ").title()


def recoger():
    eventos = extraer(leer(URL))
    for pagina in range(2, 11):
        time.sleep(2)
        try:
            nuevos = extraer(leer(f"{URL}?page={pagina}"))
        except OSError as error:
            print(f"Página {pagina} no disponible: {error}")
            break
        if not set(nuevos) - set(eventos):
            break
        for url, textos in nuevos.items():
            eventos.setdefault(url, textos)
    return eventos


def cartel(url):
    """Devuelve la URL del cartel del concierto, o None si no existe."""
    base = CARTELES + url.rstrip("/").rsplit("/", 1)[-1]
    for extension in ("jpg", "png", "jpeg", "webp", "avif"):
        imagen = f"{base}.{extension}"
        peticion = urllib.request.Request(
            imagen, method="HEAD", headers={"User-Agent": "rss-personal/1.0"}
        )
        try:
            with urllib.request.urlopen(peticion, timeout=15):
                return imagen
        except OSError:
            continue
    return cartel_de_la_pagina(url)


def cartel_de_la_pagina(url):
    """Si el nombre no sigue el patrón, lee la etiqueta og:image del concierto."""
    try:
        html = leer(url)
    except OSError:
        return None
    encontrado = OG_IMAGE.search(html)
    return encontrado.group(1) if encontrado else None


def rss(eventos, hoy, buscar_cartel=lambda url: None):
    items = []
    for url in sorted(eventos, key=lambda u: (EVENTO.search(u).group(2), u)):
        fecha = date.fromisoformat(EVENTO.search(url).group(2))
        if fecha < hoy:
            continue
        texto = escape(f"{fecha:%d/%m/%Y} · {titulo(url, eventos[url])}")
        imagen = buscar_cartel(url)
        detalle = texto
        if imagen:
            # HTML escapado dentro de <description>
            detalle = escape(f'<p><img src="{imagen}" alt="Cartel"/></p>') + texto
        items.append(
            f"<item><title>{texto}</title><link>{escape(url)}</link>"
            f'<guid isPermaLink="true">{escape(url)}</guid>'
            f"<description>{detalle}</description></item>"
        )
    cuerpo = "\n".join(items)
    return len(items), (
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>\n'
        f"<title>Metal en Barcelona</title><link>{URL}</link>\n"
        "<description>Copia no oficial de la agenda de Web Metal Extremo</description>\n"
        f"<language>es</language>\n{cuerpo}\n</channel></rss>\n"
    )


if __name__ == "__main__":
    total, xml = rss(recoger(), date.today(), cartel)
    if total == 0:
        sys.exit("No se ha encontrado ningún concierto; no se sobrescribe el XML.")
    with open(SALIDA, "w", encoding="utf-8") as archivo:
        archivo.write(xml)
    print(f"{total} conciertos guardados en {SALIDA}")

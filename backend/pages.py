"""Rendu des pages du PDF et localisation des passages cités."""
import ctypes
import io
import threading
import unicodedata
from functools import lru_cache

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from . import config

_lock = threading.Lock()  # pdfium n'est pas thread-safe


@lru_cache(maxsize=1)
def _document():
    return pdfium.PdfDocument(config.PDF_PATH)


def page_count():
    with _lock:
        return len(_document())


@lru_cache(maxsize=24)
def render_page(number):
    """Page `number` (à partir de 1) en PNG."""
    with _lock:
        image = _document()[number - 1].render(scale=2.4).to_pil()
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "PNG")
    return buffer.getvalue()


def _normalize(text):
    return "".join(
        c for c in unicodedata.normalize("NFKD", text).lower() if c.isalnum()
    )


def _to_image(page, x, y):
    """Point du PDF en fraction de l'image ; pdfium applique rotation et recadrage."""
    size = 100_000
    px, py = ctypes.c_int(), ctypes.c_int()
    pdfium_c.FPDF_PageToDevice(page, 0, 0, size, size, 0, x, y, px, py)
    return px.value / size, py.value / size


@lru_cache(maxsize=24)
def _page_chars(number):
    """Texte normalisé de la page, et la boîte (en fraction) de chaque caractère."""
    with _lock:
        page = _document()[number - 1]
        textpage = page.get_textpage()
        text, boxes = [], []
        for i in range(textpage.count_chars()):
            normalized = _normalize(chr(pdfium_c.FPDFText_GetUnicode(textpage, i)))
            if not normalized:
                continue
            x0, y0, x1, y1 = textpage.get_charbox(i, loose=True)
            (ax, ay), (bx, by) = _to_image(page, x0, y0), _to_image(page, x1, y1)
            box = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
            text.append(normalized)
            boxes.extend([box] * len(normalized))
    return "".join(text), boxes


def _merge(boxes):
    """Regroupe les caractères voisins d'une même ligne en rectangles."""
    merged = []
    for x0, y0, x1, y1 in boxes:
        if merged:
            last = merged[-1]
            middle = (y0 + y1) / 2
            if last[1] <= middle <= last[3] and -0.002 <= x0 - last[2] <= 0.02:
                last[1], last[3] = min(last[1], y0), max(last[3], y1)
                last[2] = max(last[2], x1)
                continue
        merged.append([x0, y0, x1, y1])
    return [[round(v, 4) for v in box] for box in merged]


def locate(number, passage):
    """Rectangles couvrant `passage` ; liste vide s'il est introuvable."""
    text, boxes = _page_chars(number)
    whole = _normalize(passage)
    if not whole:
        return []
    start = text.find(whole)
    if start >= 0:
        return _merge(boxes[start : start + len(whole)])
    # pypdf et pdfium n'ordonnent pas toujours le texte pareil : ligne par ligne.
    found = []
    for line in passage.splitlines():
        needle = _normalize(line)
        start = text.find(needle) if len(needle) >= 12 else -1
        if start >= 0:
            found.extend(_merge(boxes[start : start + len(needle)]))
    return found

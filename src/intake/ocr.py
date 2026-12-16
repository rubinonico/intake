"""OCR for scanned pages and images: render with pymupdf, read with RapidOCR (local, no service).

Text layer wins when present, OCR is the fallback, and the same schema extraction runs on whatever
text comes back, so downstream code does not care which path produced it.

A binary file that is neither a PDF nor a picture is not read as text. It used to be, which meant a
JPEG arrived as 591,422 characters of mojibake and the classifier simply said "unknown": no crash,
no error, nothing to notice.
"""
from pathlib import Path

import pymupdf
from rapidocr_onnxruntime import RapidOCR

DPI = 200
# A picture opened as a page is already 1:1 at 72 dpi. Rendering it larger only upsamples: measured
# on the Kaggle W-2 corpus, 200 dpi found 62 boxes where native found 184, and the small printed box
# labels came back only at native size.
IMAGE_DPI = 72
IMAGES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
_engine = None


def engine():
    global _engine
    if _engine is None:
        _engine = RapidOCR()
    return _engine


def _ocr_page(page, dpi=DPI):
    pix = page.get_pixmap(dpi=dpi)
    result, _ = engine()(pix.tobytes("png"))
    if not result:
        return []
    # RapidOCR returns [box, text, score]; keep reading order
    return [t[1] for t in result]


def _ocr_boxes(page, dpi=DPI):
    """Same read, keeping the four corners of every box so geometry can be matched later."""
    pix = page.get_pixmap(dpi=dpi)
    result, _ = engine()(pix.tobytes("png"))
    out = []
    for item in result or []:
        quad, text, score = item[0], item[1], item[2]
        xs = [float(pt[0]) for pt in quad]
        ys = [float(pt[1]) for pt in quad]
        out.append({"text": text, "score": float(score),
                    "x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys)})
    return out


def ocr_pdf(path, dpi=DPI):
    out = []
    with pymupdf.open(path) as doc:
        for page in doc:
            out.extend(_ocr_page(page, dpi))
    return "\n".join(out)


def ocr_pdf_boxes(path, dpi=DPI):
    out = []
    with pymupdf.open(path) as doc:
        for page in doc:
            out.extend(_ocr_boxes(page, dpi))
    return out


def ocr_image(path, dpi=IMAGE_DPI):
    with pymupdf.open(path) as doc:      # pymupdf opens a picture as a one-page document
        return "\n".join(_ocr_page(doc[0], dpi))


def ocr_image_boxes(path):
    with pymupdf.open(path) as doc:
        return _ocr_boxes(doc[0], IMAGE_DPI)


def has_text_layer(path, min_chars=40):
    with pymupdf.open(path) as doc:
        return sum(len(p.get_text().strip()) for p in doc) >= min_chars


def looks_binary(path, sniff=4096):
    try:
        with open(path, "rb") as fh:
            return b"\x00" in fh.read(sniff)
    except OSError:
        return True


def read(path, force_ocr=False):
    """Return (text, source): 'text-layer', 'ocr', 'text-stream' or 'unsupported'."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in IMAGES:
        return ocr_image(p), "ocr"
    if suffix != ".pdf":
        if looks_binary(p):
            return "", "unsupported"
        return p.read_text(encoding="utf-8", errors="replace"), "text-stream"
    if not force_ocr and has_text_layer(p):
        with pymupdf.open(p) as doc:
            return "\n".join(pg.get_text() for pg in doc), "text-layer"
    return ocr_pdf(p), "ocr"


def read_boxes(path, force_ocr=False):
    """Return (text, source, boxes). Boxes are empty when the text came from a text layer."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in IMAGES:
        # two scales, because they are good at different things: the printed box labels only come
        # back at native size, and the classifier's two-anchor rule scores better on the 200 dpi
        # read. Measured on the 30-document Kaggle sample: native alone classifies 12 of 30.
        boxes = ocr_image_boxes(p)
        return ocr_image(p, dpi=DPI), "ocr", boxes
    if suffix != ".pdf":
        text, source = read(p, force_ocr)
        return text, source, []
    if not force_ocr and has_text_layer(p):
        with pymupdf.open(p) as doc:
            return "\n".join(pg.get_text() for pg in doc), "text-layer", []
    boxes = ocr_pdf_boxes(p)
    return "\n".join(b["text"] for b in boxes), "ocr", boxes


if __name__ == "__main__":
    import sys
    text, src = read(sys.argv[1], force_ocr="--force" in sys.argv)
    print(f"[{src}] {len(text)} chars")
    print(text[:800])

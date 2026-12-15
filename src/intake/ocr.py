"""OCR for scanned pages: render with pymupdf, read with RapidOCR (local ONNX, no service).

Text layer wins when present — OCR is the fallback, and the same schema extraction runs on
whatever text comes back, so the downstream code does not care which path produced it.
"""
from pathlib import Path

import pymupdf
from rapidocr_onnxruntime import RapidOCR

DPI = 200
_engine = None


def engine():
    global _engine
    if _engine is None:
        _engine = RapidOCR()
    return _engine


def ocr_pdf(path, dpi=DPI):
    out = []
    with pymupdf.open(path) as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            img = pix.tobytes("png")
            result, _ = engine()(img)
            if not result:
                continue
            # RapidOCR returns [box, text, score]; keep reading order
            out.extend(t[1] for t in result)
    return "\n".join(out)


def has_text_layer(path, min_chars=40):
    with pymupdf.open(path) as doc:
        return sum(len(p.get_text().strip()) for p in doc) >= min_chars


def read(path, force_ocr=False):
    """Return (text, source) where source is 'text-layer' or 'ocr'."""
    p = Path(path)
    if p.suffix.lower() != ".pdf":
        return p.read_text(encoding="utf-8", errors="replace"), "text-stream"
    if not force_ocr and has_text_layer(p):
        with pymupdf.open(p) as doc:
            return "\n".join(pg.get_text() for pg in doc), "text-layer"
    return ocr_pdf(p), "ocr"


if __name__ == "__main__":
    import sys
    p = sys.argv[1]
    text, src = read(p, force_ocr="--force" in sys.argv)
    print(f"[{src}] {len(text)} chars")
    print(text[:800])

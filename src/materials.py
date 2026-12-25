"""只处理本地已缓存的资源，不请求外部下载。"""

from functools import lru_cache
import hashlib, zipfile
from xml.etree import ElementTree as ET
import re


def sheet(path):
    with zipfile.ZipFile(path) as z:

        def xml(name):
            raw = z.read(name)
            if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
                raise ValueError()
            return ET.fromstring(raw)

        if sum(i.file_size for i in z.infolist()) > 16000000:
            raise ValueError()
        strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            strings = ["".join(i.itertext()) for i in xml("xl/sharedStrings.xml")]
        for name in z.namelist():
            if not re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name):
                continue
            for row in xml(name).findall(".//{*}row"):
                cells = []
                for c in row.findall("{*}c"):
                    v = c.findtext("{*}v", "")
                    if c.get("t") == "s":
                        v = strings[int(v)]
                    if c.get("t") == "inlineStr":
                        v = "".join(c.itertext())
                    cells.append(v)
                yield "\t".join(cells)


@lru_cache(40)
def read(path, stamp):
    ext = path.suffix.lower()
    pdf_gap = ""
    if ext == ".pdf":
        from pypdf import PdfReader

        f = PdfReader(path)
        if f.is_encrypted or len(f.pages) > 80:
            return {}
        pages = [p.extract_text() or "" for p in f.pages]
        text = "\n".join(pages)
        method = "PDF 文字层"
        # Text on a page does not establish that its image content was read.
        # Preserve the text for inspection, but withhold automatic credit.
        try:
            if any(page.images for page in f.pages):
                pdf_gap = "PDF 含未核验的图片，仅提取文字层"
        except Exception:
            pdf_gap = "PDF 图片范围无法确认，仅提取文字层"
        review = bool(pdf_gap) or any(not s.strip() for s in pages)
    elif ext == ".xlsx":
        text = "\n".join(sheet(path))
        method = "Excel 单元格"
        review = True
    elif ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        import window_text as w
        from PIL import Image
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR

        with Image.open(path) as im:
            if im.width * im.height > 10000000:
                return {}
            im.thumbnail((1800, 1800))
            pixels = np.asarray(im.convert("RGB"))[:, :, ::-1].copy()
        with w._LOCK:
            if w._MODEL is None:
                w._MODEL = RapidOCR(use_angle_cls=False)
            result, _ = w._MODEL(pixels)
        text = "\n".join(x[1] for x in result or [])
        method = "本机 OCR"
        review = True
    else:
        return {}
    if not text.strip():
        return {}
    return dict(
        正文=text[:80000],
        已读取=len(text) <= 80000 and not pdf_gap,
        提取方式=method,
        需复核=review or len(text) > 80000,
        原因="正文截断"
        if len(text) > 80000
        else pdf_gap or "提取结果请核对原件"
        if review
        else "",
    )


def extract(path, cid, mid, key):
    base = path.parent.parent / "飞书附件"
    d = base / hashlib.sha256((cid + "/" + mid + "/" + key).encode()).hexdigest()[:24]
    try:
        if (
            not d.is_dir()
            or d.resolve().parent != base.resolve()
            or base.resolve().parent != path.parent.parent.resolve()
        ):
            return {}
        for p in d.iterdir():
            if p.is_file() and not p.is_symlink() and p.stat().st_size <= 16000000:
                return read(p, p.stat().st_mtime_ns)
    except Exception:
        return dict(已读取=False, 原因="本机无法完整解析，请人工核对")
    return {}

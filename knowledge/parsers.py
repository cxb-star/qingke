"""多格式文件 → 纯文本提取。标准库优先，可选依赖（openpyxl/pdfplumber）缺失时降级。

支持：.txt .md .csv .tsv .json .html .htm .xlsx .xls（降级）.pdf
不支持的格式返回 (None, "unsupported:xxx")，由调用方决定拒绝策略。
"""
from __future__ import annotations

import csv
import html as _html
import io
import json
import re


SUPPORTED_EXTS = (".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".html", ".htm", ".xlsx", ".pdf")


def extract_text(data: bytes, filename: str) -> tuple[str | None, str]:
    """返回 (text, error)。text 为 None 表示解析失败，error 给原因。"""
    name = (filename or "").lower()
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    try:
        if ext in (".txt", ".md", ".markdown"):
            text = data.decode("utf-8", errors="replace")
            return (text.strip() or None, "") if text.strip() else (None, "empty content")

        if ext in (".csv", ".tsv"):
            delimiter = "\t" if ext == ".tsv" else ","
            rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace")), delimiter=delimiter))
            if not rows:
                return None, "empty csv"
            header = " | ".join(rows[0])
            body = "\n".join(" | ".join(r) for r in rows[1:])
            text = f"{header}\n{body}".strip()
            return (text or None, "") if text else (None, "empty csv")

        if ext == ".json":
            obj = json.loads(data.decode("utf-8-sig", errors="replace"))
            # 结构化 JSON 直接序列化为可读文本，保证切块后语义完整
            text = json.dumps(obj, ensure_ascii=False, indent=1)
            return (text.strip() or None, "") if text.strip() else (None, "empty json")

        if ext in (".html", ".htm"):
            raw = data.decode("utf-8-sig", errors="replace")
            raw = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
            raw = re.sub(r"(?s)<[^>]+>", " ", raw)
            text = re.sub(r"\s+", " ", _html.unescape(raw)).strip()
            return (text or None, "") if text else (None, "no text in html")

        if ext == ".xlsx":
            return _extract_xlsx(data)

        if ext == ".pdf":
            return _extract_pdf(data)

        return None, f"unsupported extension: {ext or '(none)'}"
    except Exception as e:
        return None, f"parse failed: {e.__class__.__name__}: {e}"


def _extract_xlsx(data: bytes) -> tuple[str | None, str]:
    try:
        import openpyxl
    except ImportError:
        return None, "xlsx requires openpyxl (pip install openpyxl)"
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts = []
    for ws in wb.worksheets:
        rows = [
            "\t".join("" if c is None else str(c) for c in row)
            for row in ws.iter_rows(values_only=True)
        ]
        rows = [r for r in rows if r.strip("\t ")]
        if rows:
            parts.append(f"# {ws.title}\n" + "\n".join(rows))
    text = "\n\n".join(parts).strip()
    return (text or None, "") if text else (None, "empty xlsx")


def _extract_pdf(data: bytes) -> tuple[str | None, str]:
    try:
        import pdfplumber
    except ImportError:
        return None, "pdf requires pdfplumber (pip install pdfplumber)"
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        parts = [page.extract_text() or "" for page in pdf.pages]
    text = "\n".join(parts).strip()
    return (text or None, "") if text else (None, "no text in pdf (scanned?)")

"""Scan tracked text files for likely credential values."""

import pathlib
import re
import sys


patterns = {
    "api_key": re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    "bearer_token": re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}"),
    "long_hex_secret": re.compile(r"(?:API_KEY|SECRET|TOKEN|PASSWORD)=[A-Fa-f0-9]{32,}"),
    "qdrant_key": re.compile(r"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9\.[A-Za-z0-9._-]+"),
}


def scan(paths):
    findings = []
    for path in paths:
        if "node_modules" in path.parts or ".git" in path.parts:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for name, pattern in patterns.items():
            for match in pattern.finditer(text):
                findings.append((str(path), name, match.group(0)))
    return findings


if __name__ == "__main__":
    root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    files = [p for p in root.rglob("*") if p.is_file()]
    results = scan(files)
    for path, kind, value in results:
        print(f"{path}:{kind}:{value[:12]}...")
    raise SystemExit(1 if results else 0)

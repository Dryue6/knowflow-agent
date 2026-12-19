"""Download the selected public filings into the ignored local pdf/ directory."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
PDF = ROOT / "pdf"
MAX_BYTES = 30 * 1024 * 1024


def fetch(row):
    name, url = row["filename"], row["url"]
    if name != Path(name).name or not name.endswith(".pdf"):
        raise ValueError("invalid PDF filename")
    if not url.startswith("https://static.cninfo.com.cn/finalpage/"):
        raise ValueError("unexpected source")
    target = PDF / name
    if target.is_file():
        with target.open("rb") as f:
            if f.read(5) == b"%PDF-":
                f.seek(0)
                return hashlib.sha256(f.read()).hexdigest(), "cached"
    request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/pdf"})
    with urlopen(request, timeout=40) as response:
        if not response.geturl().startswith("https://static.cninfo.com.cn/"):
            raise ValueError("unexpected redirect")
        data = response.read(MAX_BYTES + 1)
    if not data.startswith(b"%PDF-") or len(data) > MAX_BYTES or b"%%EOF" not in data[-2048:]:
        raise ValueError("expected a complete PDF within 30 MiB")
    with tempfile.NamedTemporaryFile(dir=PDF, delete=False) as tmp:
        temporary = Path(tmp.name)
        try:
            tmp.write(data)
        except BaseException:
            tmp.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return hashlib.sha256(data).hexdigest(), "downloaded"


def main():
    records = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    PDF.mkdir(exist_ok=True)
    errors = 0
    for row in records:
        try:
            digest, status = fetch(row)
            print(f'{status:10} {row["id"]:8} {digest}')
        except (OSError, ValueError) as exc:
            errors += 1
            print(f'{row["id"]}: {exc}', file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())

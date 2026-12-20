"""Generate SHA256SUMS.txt for a release/install folder (ATHRIX 2.0.0).

Cross-platform twin of Write-Sha256Sums.ps1, for building release zips:
    python desktop/make_sha256sums.py <folder> [output]
Verify later with:  sha256sum -c SHA256SUMS.txt   (or Get-FileHash on Windows)
Note: the 2.0.0 installer itself downloads only two files, both checksum
verified before use (Python embeddable zip: official MD5 from python.org;
pip wheel: pinned SHA256 from PyPI). Everything else ships in the zip,
whose integrity this file covers.
"""
import hashlib
import sys
from pathlib import Path

VERSION = "2.0.0"


def sha256sums(root: Path, out: Path) -> list[str]:
    lines = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.resolve() == out.resolve():
            continue
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.relative_to(root).as_posix()}")
    out.write_text("\n".join(lines) + "\n", encoding="ascii")
    return lines


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(2)
    root = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else root / "SHA256SUMS.txt"
    print(f"ATHRIX {VERSION}: wrote {len(sha256sums(root, out))} sums to {out}")

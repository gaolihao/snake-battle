"""Build the public page, for playing with other people or alone.

python scripts/build_page.py site [address] [server]

It's the normal screen, told where the server is, plus the Python files for playing alone.
If the server doesn't answer, the page plays alone. Without a server it always does.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = "https://github.com/gaolihao/snake-battle"
ADDRESS = "https://gaolihao.github.io/snake-battle/"
SERVER = "https://18-191-237-195.sslip.io"
PREVIEW = """<meta property="og:type" content="website" />
    <meta property="og:title" content="Snake Battle" />
    <meta property="og:description" content="Outsmart snakes that taught themselves to play." />
    <meta property="og:url" content="{ADDRESS}" />
    <meta property="og:image" content="{ADDRESS}preview.jpg" />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="630" />
    <meta name="twitter:card" content="summary_large_image" />
"""
MORE = '<button id="open-scores" type="button">Best snakes</button>'


def main() -> None:
    site = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "site")
    preview = PREVIEW.replace("{ADDRESS}", sys.argv[2] if len(sys.argv) > 2 else ADDRESS)
    # Another address is another website, which the server only lets in if it's told to.
    server = sys.argv[3] if len(sys.argv) > 3 else "" if len(sys.argv) > 2 else SERVER
    if site.exists():
        raise SystemExit(f"{site} already exists. Delete it first.")
    shutil.copytree(ROOT / "web", site)
    page = (site / "index.html").read_text(encoding="utf-8")
    for old, new in (
        ('<html lang="en">', f'<html lang="en" data-server="{server}">'),
        ("    <title>", f"    {preview}    <title>"),  # shown when someone shares the link
        (MORE, f'{MORE}<a href="{CODE}">See the code</a>'),
    ):
        if page.count(old) != 1:
            raise SystemExit(f"index.html has changed: {old}")
        page = page.replace(old, new)
    (site / "index.html").write_text(page, encoding="utf-8", newline="\n")
    worker = (site / "solo-worker.js").read_text(encoding="utf-8")
    names = re.findall(r"'([\w.]+)'", re.search(r"FILES = \[(.*?)\]", worker, re.S)[1])
    (site / "python" / "snake").mkdir(parents=True)
    for name in names:
        shutil.copy(ROOT / "snake" / name, site / "python" / "snake" / name)
    shutil.copy(ROOT / "docs" / "preview.jpg", site)
    (site / ".nojekyll").touch()  # GitHub would skip files that start with _
    print(f"built {site} with {len(names)} Python files")


if __name__ == "__main__":
    main()

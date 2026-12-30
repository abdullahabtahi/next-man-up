"""The page and its files must travel together: a saved old script on a new page draws nonsense."""

import hashlib
import re
from pathlib import Path

SITE = Path(__file__).parents[1] / "site"


def test_every_script_and_style_carries_its_own_fingerprint():
    page = (SITE / "index.html").read_text(encoding="utf-8")
    found = dict(re.findall(r'(?:src|href)="([\w.-]+\.(?:js|css))(?:\?v=(\w+))?"', page))
    files = [path for path in SITE.iterdir() if path.suffix in {".js", ".css"}]
    assert found == {path.name: hashlib.sha256(path.read_bytes()).hexdigest()[:8] for path in files}

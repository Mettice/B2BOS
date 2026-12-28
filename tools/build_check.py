"""Validate the Python application and inline browser JavaScript without starting services."""
import compileall
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
assert compileall.compile_dir(str(root / "backend/app"), quiet=1)
count = 0
for page in (root / "backend/app/static").glob("*.html"):
    for script in re.findall(r"<script(?:\s[^>]*)?>(.*?)</script>", page.read_text(encoding="utf-8"), re.S):
        if not script.strip():
            continue
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "check.js"
            path.write_text(script, encoding="utf-8")
            subprocess.run(["node", "--check", str(path)], check=True)
        count += 1
print(f"Build checks passed: Python application compiled; {count} inline JavaScript blocks validated.")

"""The toolkit, operator kit, governing documents and docs must match the original zip byte for byte."""
import hashlib
from pathlib import Path

from conftest import REAL_WS

BASELINE = Path(__file__).with_name("protected_baseline.sha256")


def test_protected_files_unchanged_against_zip():
    rows = [l.split("  ", 1) for l in BASELINE.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(rows) > 50
    changed = [rel for sha, rel in rows if hashlib.sha256((REAL_WS / rel).read_bytes()).hexdigest() != sha]
    assert changed == []

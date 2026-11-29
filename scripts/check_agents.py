#!/usr/bin/env python3
"""检查每个目录是否有合规的 AGENTS.md。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", "__pycache__", "data", "node_modules", ".venv", ".pytest_cache", ".ruff_cache"}
REQUIRED = ["系统技术架构-v1.md", "## 3. 相关目录", "## 4. 修改规则", "## 2. 文件清单"]

errors = []
for path in ROOT.rglob("*"):
    if not path.is_dir():
        continue
    if any(part in SKIP for part in path.parts):
        continue
    agents = path / "AGENTS.md"
    if not agents.exists():
        errors.append(f"missing AGENTS.md: {path.relative_to(ROOT)}")
        continue
    text = agents.read_text(encoding="utf-8")
    for needle in REQUIRED:
        if needle not in text:
            errors.append(f"{agents.relative_to(ROOT)}: missing '{needle}'")
    if path != ROOT and "../AGENTS.md" not in text:
        errors.append(f"{agents.relative_to(ROOT)}: missing parent link")

for e in errors:
    print("ERROR", e)
print(f"agents check: {len(errors)} errors")
sys.exit(1 if errors else 0)

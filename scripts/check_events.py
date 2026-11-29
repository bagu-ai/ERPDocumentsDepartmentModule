#!/usr/bin/env python3
"""校验代码里 emit 的事件名是否已在 docs/contracts/events.md 登记。"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "docs" / "contracts" / "events.md"
ADDONS = ROOT / "addons"

EVENT_RE = re.compile(r"emit\(\s*[\"']([a-z][a-z0-9_.]+)[\"']")
ROW_RE = re.compile(r"^\|\s*([a-z][a-z0-9_.]+)\s*\|")


def load_catalog() -> set[str]:
    names = set()
    for line in CATALOG.read_text(encoding="utf-8").splitlines():
        m = ROW_RE.match(line)
        if m and "." in m.group(1):
            names.add(m.group(1))
    return names


def main() -> int:
    catalog = load_catalog()
    used = {}
    for path in ADDONS.rglob("*.py"):
        for m in EVENT_RE.finditer(path.read_text(encoding="utf-8")):
            used.setdefault(m.group(1), []).append(str(path.relative_to(ROOT)))
    missing = sorted(name for name in used if name not in catalog)
    for name in missing:
        print(f"ERROR event not in catalog: {name} ({', '.join(used[name])})")
    unused = sorted(catalog - set(used))
    for name in unused:
        print(f"WARN  catalog event not emitted yet: {name}")
    print(f"events: {len(used)} used, {len(catalog)} catalog, {len(missing)} missing")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())

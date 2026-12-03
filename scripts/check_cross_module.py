#!/usr/bin/env python3
"""跨模块边界检查：三个部门模块不能互相依赖，也不能直接读写对方的表。

允许：通过对方模块的公开只读服务取数（get_* / ledger_* / find_* / on_*），
      且调用方自己保证“模块未安装时降级”。
禁止：互相 depends、直接 import、直接 ORM 写/查对方表、直接建关系字段、SQL 写对方表。
"""
import ast
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
ADDONS = ROOT / "addons"
DEPTS = ("qa_docs", "qa_flavor", "qa_capsule")
MODEL_PREFIX = {
    "qa_docs": "qa.doc.",
    "qa_flavor": "qa.fla.",
    "qa_capsule": "qa.cap.",
}
PUBLIC_METHOD_PREFIXES = ("get_", "ledger_", "find_", "on_")
PUBLIC_METHOD_NAMES = {"ledger_summary"}

errors = []


def is_public_method(name):
    return name in PUBLIC_METHOD_NAMES or name.startswith(PUBLIC_METHOD_PREFIXES)


for dept in DEPTS:
    manifest_path = ADDONS / dept / "__manifest__.py"
    if not manifest_path.exists():
        errors.append(f"缺少模块：{dept}")
        continue
    manifest = ast.literal_eval(manifest_path.read_text(encoding="utf-8"))
    depends = manifest.get("depends", [])
    for other in DEPTS:
        if other != dept and other in depends:
            errors.append(f"{dept}: 禁止依赖 {other}（depends={depends}）")

    for py in (ADDONS / dept).rglob("*.py"):
        if "__pycache__" in py.parts:
            continue
        text = py.read_text(encoding="utf-8", errors="replace")
        rel = py.relative_to(ROOT)

        for other in DEPTS:
            if other == dept:
                continue
            prefix = MODEL_PREFIX[other]
            if re.search(rf"from\s+odoo\.addons\.{other}\b", text):
                errors.append(f"{rel}: 直接 import {other}")

            # 直接建立关系字段 / 继承：硬耦合
            if re.search(
                rf"(?:fields\.\w+\(\s*|comodel_name\s*=\s*|_inherit\s*=\s*)[\"']{re.escape(prefix)}",
                text,
            ):
                errors.append(f"{rel}: 直接引用 {other} 的模型字段 {prefix}*")

            # 通过 env 访问对方模型：只允许公开只读方法
            for match in re.finditer(
                rf"env\[[\"']({re.escape(prefix)}[\w.]+)[\"']\]\.(\w+)\s*\(",
                text,
            ):
                model, method = match.group(1), match.group(2)
                if not is_public_method(method):
                    errors.append(
                        f"{rel}: 直接调用 {model}.{method}()，请改用公开只读服务"
                    )

            # SQL 直接写对方表
            table = prefix.replace(".", "_")
            if re.search(
                rf"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+[^;]*\b{table}\b",
                text,
                re.IGNORECASE,
            ):
                errors.append(f"{rel}: SQL 直接写 {table}")

if errors:
    print("跨模块边界检查失败：")
    for error in errors:
        print(" -", error)
    sys.exit(1)

print("跨模块边界检查通过：三个部门模块互不依赖，未直接读写对方模型或表。")

#!/usr/bin/env python3
"""检查 addon 的模型/字段命名：前缀、长度、保留字、蛇形。CI 里跑，不通过不能合并。"""
import ast
import re
import sys
from pathlib import Path

PREFIX = {
    "platform_core": "plat",
    "qa_base": "qa",
    "qa_capsule": "qa_cap",
    "qa_flavor": "qa_fla",
    "qa_docs": "qa_doc",
    "agent_core": "agt",
    "qa_integration": "qa_int",
}
RESERVED = {
    "user", "order", "group", "select", "table", "column", "check", "default",
    "index", "key", "value", "type", "data", "row", "limit", "offset",
    "constraint", "references", "primary", "unique", "join", "left", "right",
    "inner", "outer", "union", "case", "when", "then", "end", "from", "where",
    "having", "grant", "trigger", "function", "return", "begin", "commit",
    "lock", "share", "nothing", "conflict", "returning", "array", "binary",
    "collate", "cross", "full", "natural", "only", "placing", "window", "with",
}
MAX_TABLE = 63
RECOMMEND_TABLE = 40
SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")

errors: list[str] = []
warnings: list[str] = []


def check_table(table: str, module: str, where: str) -> None:
    if not SNAKE.match(table):
        errors.append(f"{where}: table '{table}' 不是小写蛇形")
    prefix = PREFIX.get(module)
    if prefix and not table.startswith(prefix + "_"):
        errors.append(f"{where}: table '{table}' 未使用前缀 '{prefix}_'")
    if len(table) > MAX_TABLE:
        errors.append(f"{where}: table '{table}' 超过 PostgreSQL 63 字节上限")
    elif len(table) > RECOMMEND_TABLE:
        warnings.append(f"{where}: table '{table}' 超过建议长度 {RECOMMEND_TABLE}")
    if table in RESERVED:
        errors.append(f"{where}: table '{table}' 是 SQL 保留字")


def check_column(name: str, where: str) -> None:
    if not SNAKE.match(name):
        errors.append(f"{where}: 字段 '{name}' 不是小写蛇形")
    if name in RESERVED:
        errors.append(f"{where}: 字段 '{name}' 是 SQL 保留字")
    if len(name) > MAX_TABLE:
        errors.append(f"{where}: 字段 '{name}' 超过 63 字节")


def scan(path: Path, module: str) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        model_name = None
        for stmt in node.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                target = stmt.targets[0]
                if (
                    isinstance(target, ast.Name)
                    and target.id == "_name"
                    and isinstance(stmt.value, ast.Constant)
                ):
                    model_name = stmt.value.value
        if model_name:
            check_table(model_name.replace(".", "_"), module, f"{path}:{node.lineno} model {model_name}")
        for stmt in node.body:
            if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
                continue
            target = stmt.targets[0]
            if not isinstance(target, ast.Name) or target.id.startswith("_"):
                continue
            value = stmt.value
            if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Attribute):
                continue
            base = value.func.value
            if isinstance(base, ast.Name) and base.id == "fields":
                check_column(target.id, f"{path}:{stmt.lineno}")


def main() -> int:
    root = Path(__file__).resolve().parents[1] / "addons"
    for addon in sorted(p for p in root.iterdir() if p.is_dir()):
        module = addon.name
        if module not in PREFIX:
            warnings.append(f"{addon}: 模块未登记前缀，跳过")
            continue
        models_dir = addon / "models"
        if not models_dir.is_dir():
            continue
        for path in sorted(models_dir.glob("*.py")):
            scan(path, module)
    for item in warnings:
        print("WARN ", item)
    for item in errors:
        print("ERROR", item)
    print(f"checked: {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

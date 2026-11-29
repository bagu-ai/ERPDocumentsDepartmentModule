#!/usr/bin/env python3
"""存储迁移骨架：filestore -> S3/MinIO。M0 只提供计划与校验逻辑，不执行真实上传。

完整流程见 docs/contracts/storage-adapter.md：
1) 导出 ir_attachment 清单（id, store_fname, checksum, file_size）
2) 逐个读 filestore -> S3Adapter.put(key, data)
3) 回读校验 SHA1
4) 记录迁移进度，支持 --dry-run / --resume
"""
import argparse
import hashlib
import sys
from pathlib import Path


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, help="filestore 根目录")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def sha1_of(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    args = parse_args()
    root = Path(args.source)
    if not root.is_dir():
        sys.exit(f"source not found: {root}")
    count = 0
    for path in root.rglob("*"):
        if path.is_file():
            count += 1
    print(f"found {count} files under {root}")
    print("dry-run:", args.dry_run, "| resume:", args.resume)
    print("TODO: read ir_attachment manifest, upload via S3Adapter, verify sha1")
    print("M0 skeleton only; see docs/contracts/storage-adapter.md")


if __name__ == "__main__":
    main()

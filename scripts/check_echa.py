# -*- coding: utf-8 -*-
"""ECHA 连通性自检：拿几条 CAS 现查一遍，看看 EC 号/分类/SCL/M 因子能不能拿到。

用法（在 erp-qc 根目录）：
    D:\odoo20\venv\Scripts\python.exe scripts\check_echa.py 4940-11-8 78-70-6 9002-18-0

不传参数就查下面这三条（乙基麦芽酚 / 芳樟醇 / 琼脂）：
    4940-11-8 → Acute Tox. 4 (Oral) H302
    78-70-6   → 皮肤刺激/眼刺激/皮肤致敏 + SCL 30%≤C<100%
    9002-18-0 → 未分类（琼脂）
"""
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "addons", "qa_docs"))
from services import echa  # noqa: E402


def main(argv):
    cases = argv or ["4940-11-8", "78-70-6", "9002-18-0"]
    for cas in cases:
        try:
            rec = echa.lookup(cas)
        except echa.EchaError as exc:
            print("%-12s 连不上：%s" % (cas, exc))
            continue
        print("%-12s ok=%-5s ec=%-12s SCL=%-12s M=%-6s"
              % (cas, rec.get("ok"), rec.get("ec") or "-",
                 rec.get("scl") or "-", rec.get("mf") or "-"))
        clp = (rec.get("clp_en") or rec.get("note") or "").replace("\n", " / ")
        print("             %s" % (clp or "（空）"))
        if rec.get("source"):
            print("             来源：%s" % rec["source"])


if __name__ == "__main__":
    main(sys.argv[1:])

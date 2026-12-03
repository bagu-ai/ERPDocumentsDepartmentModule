import os
import tempfile

from odoo.tests.common import TransactionCase

from odoo.addons.qa_docs.services import hazard as hz
from odoo.addons.qa_docs.services.docx_writer import msds


class TestMsdsWriter(TransactionCase):
    """MSDS 四份版式：四份都在、填入器能按同一套数据写出第 2/3/9/11 部分。

    真正的「与工作台逐格一致」在 2026-12-04 用工作台 msds.py 对照做过
    （同一套输入 → 段落 0 差异 / 表格行 0 差异），这里守的是回归。
    """

    def test_templates_exist(self):
        got = msds.templates()
        self.assertEqual([x["key"] for x in got],
                         ["customer_ch", "customer_en", "customs_ch", "customs_en"])
        for item in got:
            self.assertTrue(item["exists"], "%s 版式文件不在：%s" % (item["key"], item["path"]))

    def test_fill_customer_ch(self):
        rows = [
            msds.MsdsRow(name="琼脂", cas="9002-18-0", pct="5.000-10.000",
                         ec="232-658-1", index="-", clp="未分类", scl="-", wt=6.253),
            msds.MsdsRow(name="叶醇", cas="928-96-1", pct="0.100-1.000",
                         ec="213-192-8", index="-", clp="易燃液体3 H226\n眼刺激性2 H319",
                         scl="-", wt=0.36),
            msds.MsdsRow(name="L-薄荷醇", cas="2216-51-5", pct="15.000-20.000",
                         ec="218-690-9", index="-", clp="皮肤刺激性2 H315\n眼刺激性2 H319",
                         scl="C > 25.0 %", wt=16.2),
        ]
        comps = [
            hz.Comp(name="叶醇", weight=0.36, clp="Flam. Liq. 3 H226 / Eye Irrit. 2 H319"),
            hz.Comp(name="L-薄荷醇", weight=16.2, clp="Skin Irrit. 2 H315 / Eye Irrit. 2 H319",
                    scl_map={"Skin Irrit. 2": "C > 25.0 %"}),
        ]
        res = hz.classify(comps)
        tox = {
            "928-96-1": {"oral_ch": ">5000mg/kg(鼠)", "oral_en": ">5000mg/kg(Rat)",
                         "dermal_ch": ">5000mg/kg(兔)", "dermal_en": ">5000mg/kg(Rabbit)",
                         "inhal_ch": "无数据", "inhal_en": "No Data",
                         "fish_ch": "LC50(96h)15.6mg/L", "fish_en": "LC50(96h)15.6mg/L",
                         "daph_ch": "EC50(48h)26.6mg/L", "daph_en": "EC50(48h)26.6mg/L",
                         "algae_ch": "EC50(72h)20mg/L", "algae_en": "EC50(72h)20mg/L"},
        }
        out = os.path.join(tempfile.mkdtemp(), "msds.docx")
        result = msds.fill(msds.template_path("customer_ch"), rows, msds.Path(out),
                           hazard_res=res,
                           physical={"density": "1.02", "solubility": "4.10",
                                     "cap_mg": "21.63", "appearance": "青绿色", "ph": "7.1"},
                           tox=tox, ident={"code": "HU-72164-2", "flavor": "Apple香"},
                           sign={"by": "李国澳"})
        self.assertEqual(result.rows, 3)
        self.assertEqual(result.missing, 0)          # 三行都给了 EC 与分类
        self.assertTrue(os.path.exists(out))

        from docx import Document

        doc = Document(out)
        # 第 2 部分：判成哪些类
        sec2 = " ".join(c.text for t in doc.tables for r in t.rows for c in r.cells)
        self.assertIn("皮肤腐蚀/刺激", sec2)
        # 第 1 部分：其他名称按商品名（在表格里，不在正文段落）
        all_text = " ".join(c.text for t in doc.tables for r in t.rows for c in r.cells)
        self.assertIn("HU-72164-2芳香胶囊", all_text)
        # 第 3 部分：组分表里 CAS/EC/分类/SCL 都写进去了
        tbl3 = msds.find_table(doc)
        flat = " ".join(c.text for r in tbl3.rows for c in r.cells)
        self.assertIn("CAS:928-96-1", flat)
        self.assertIn("EC:218-690-9", flat)
        self.assertIn("C > 25.0 %", flat)
        # 第 11 部分：给的那几项写进去，没给的写无数据（在第 11 部分那张表里）
        self.assertIn(">5000mg/kg(鼠)", all_text)
        self.assertIn("无数据", all_text)

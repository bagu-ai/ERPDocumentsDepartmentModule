"""按客户/发货商分版式：qa.doc.template.partner_id + qa.doc.template.resolve()。

版式三级回退，谁都不绑的时候跟以前一模一样（现有 118 条测试就是这条基线）：
  1. 这一家的专属版式（partner_id = 该客户/发货商）
  2. 通用版式（partner_id 为空）
  3. 模块内置版式（static/docx 里那几份）
"""

import os

from psycopg2 import IntegrityError

from odoo.tests.common import TransactionCase
from odoo.tools import mute_logger

MODULE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DOCX = os.path.join(MODULE_DIR, "static", "docx")


def _docx_bytes(rel="coa.docx"):
    with open(os.path.join(STATIC_DOCX, rel), "rb") as fh:
        return fh.read()


class TestTemplatePartner(TransactionCase):
    """模板的「谁家的版式」这一维：唯一性、回退顺序、写进产物的说明文字。"""

    def setUp(self):
        super().setUp()
        self.Template = self.env["qa.doc.template"]
        self.alice = self.env["res.partner"].create({"name": "客户甲"})
        self.bob = self.env["res.partner"].create({"name": "客户乙"})
        self.coa_bytes = _docx_bytes("coa.docx")

    # ---- 造数据 -------------------------------------------------------- #
    def _tpl(self, doc_type="coa", partner=None, version="v1", name=None, content=None):
        attachment = self.env["ir.attachment"].create({
            "name": "%s-%s.docx" % (doc_type, version),
            "raw": content if content is not None else self.coa_bytes,
        })
        return self.Template.create({
            "name": name or "%s %s" % (doc_type, partner.name if partner else "通用"),
            "doc_type": doc_type,
            "version": version,
            "partner_id": partner.id if partner else False,
            "attachment_id": attachment.id,
        })

    # ---- 回退顺序 ------------------------------------------------------ #
    def test_builtin_when_nothing_bound(self):
        """一条模板都没建 → 还是内置那份，行为跟改动前完全一致。"""
        src, label, rec = self.Template.resolve("coa")
        self.assertIsInstance(src, str)
        self.assertTrue(src.endswith(os.path.join("static", "docx", "coa.docx")))
        self.assertTrue(label.startswith("内置版式（"))
        self.assertIn("coa.docx", label)
        self.assertFalse(rec)

    def test_generic_template_used_when_no_partner(self):
        """挂了通用版式 → 谁来了都用它（不再走内置）。"""
        tpl = self._tpl(doc_type="coa", name="CoA 通用版", version="v2")
        src, label, rec = self.Template.resolve("coa", self.alice)
        self.assertTrue(hasattr(src, "getvalue"))
        self.assertEqual(src.getvalue(), self.coa_bytes)
        self.assertEqual(rec, tpl)
        self.assertNotIn("专用版式", label)
        self.assertIn("CoA 通用版", label)
        self.assertIn("v2", label)

    def test_partner_template_wins_over_generic(self):
        """专属版式排通用版式前面：同一 doc_type 两家各有各的，互不顶替。"""
        self._tpl(doc_type="coa", name="CoA 通用版", version="v1")
        alice_tpl = self._tpl(doc_type="coa", partner=self.alice,
                              name="CoA 客户甲版", version="v1")
        src, label, rec = self.Template.resolve("coa", self.alice)
        self.assertEqual(rec, alice_tpl)
        self.assertIn("「客户甲」专用版式", label)
        self.assertIn("CoA 客户甲版", label)
        # 乙没专属版式 → 退回通用版式，不会拿到甲的
        _src, label_b, rec_b = self.Template.resolve("coa", self.bob)
        self.assertNotEqual(rec_b, alice_tpl)
        self.assertNotIn("专用版式", label_b)

    def test_partner_template_used_alone(self):
        """只建了甲家的专属版式 → 甲用专属，乙退回内置。"""
        alice_tpl = self._tpl(doc_type="coa", partner=self.alice, name="CoA 客户甲版")
        self.assertEqual(self.Template.resolve("coa", self.alice)[2], alice_tpl)
        src_b, label_b, rec_b = self.Template.resolve("coa", self.bob)
        self.assertIsInstance(src_b, str)
        self.assertFalse(rec_b)
        self.assertIn("内置版式", label_b)

    def test_template_without_file_falls_back(self):
        """模板建了但没挂附件 → 当作没绑，继续往下退（不会拿空文件去填）。"""
        self.Template.create({"name": "空模板", "doc_type": "coa", "partner_id": self.alice.id})
        src, label, _rec = self.Template.resolve("coa", self.alice)
        self.assertIsInstance(src, str)
        self.assertIn("内置版式", label)

    def test_archived_template_ignored(self):
        """归档的版式不参与挑选。"""
        tpl = self._tpl(doc_type="coa", partner=self.alice, name="旧版")
        tpl.state = "archived"
        src, _label, _rec = self.Template.resolve("coa", self.alice)
        self.assertIsInstance(src, str)

    def test_latest_version_first(self):
        """同一家挂了多个版本 → 取最新那版（version 倒序）。"""
        self._tpl(doc_type="coa", partner=self.alice, version="v1", name="甲版 一")
        newest = self._tpl(doc_type="coa", partner=self.alice, version="v3", name="甲版 三")
        self.assertEqual(self.Template.resolve("coa", self.alice)[2], newest)

    # ---- 唯一性 -------------------------------------------------------- #
    def test_same_version_two_partners_ok(self):
        """同一 doc_type + 同一 version，两家客户各挂一条 = 允许（旧约束下不可能）。"""
        one = self._tpl(doc_type="coa", partner=self.alice, version="v1")
        two = self._tpl(doc_type="coa", partner=self.bob, version="v1")
        self.assertNotEqual(one, two)
        # 通用版式也是独立的一条
        plain = self._tpl(doc_type="coa", version="v1")
        # 只数这三条（v1 全库还有友民自带的那条 CoA 版式，不掺进来）
        self.assertEqual(self.Template.search_count([
            ("doc_type", "=", "coa"), ("version", "=", "v1"),
            ("partner_id", "in", [False, self.alice.id, self.bob.id]),
        ]), 3)
        self.assertFalse(plain.partner_id)

    def test_duplicate_for_same_partner_blocked(self):
        """同一家 + 同一 doc_type + 同一 version 再建一条 → 数据库报唯一冲突。"""
        self._tpl(doc_type="coa", partner=self.alice, version="v1")
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            with self.env.cr.savepoint():
                self._tpl(doc_type="coa", partner=self.alice, version="v1")

    # ---- 落进产物：template_text --------------------------------------- #
    def test_template_text_recorded_on_pct(self):
        """出了文档要知道「按谁的版式印的」：PCT 记录的 template_text 带客户名。"""
        product = self.env["product.product"].create(
            {"name": "HU-99077-1", "default_code": "HU-99077-1"}
        )
        batch = self.env["qa.batch"].create({
            "batch_type": "capsule", "product_id": product.id,
            "lot_no": "261208-001", "production_date": "2026-12-08",
            "customer_id": self.alice.id, "state": "running",
        })
        work = self.env["qa.doc.batch"].create({
            "batch_id": batch.id, "flavor_name": "Apple 香", "flavor_code": "SS-99077-1",
            "particle_size": "3.50mm", "unit_weight": "21.00±1.50mg",
        })
        # 客户跟着生产批次走过来
        self.assertEqual(work.customer_id, self.alice)
        formula = self.env["qa.doc.formula"].create({
            "name": "PCT 分版式配方", "product_id": product.id,
            "flavor_code": "SS-99077-1", "variant": "customer", "version": "v1",
            "dosage_rate": 0.9, "state": "approved",
        })
        self.env["qa.doc.ingredient"].create([
            {"formula_id": formula.id, "seq": 1, "material_name_cn": "叶醇",
             "material_name_en": "cis-3-Hexenol", "cas_no": "928-96-1",
             "pct_flavor": 0.15, "pct_finished": 0.135},
        ])
        rec = self.env["qa.doc.pct"].run_for_work(work, "customer")
        self.assertIn("内置版式", rec.template_text)
        # 给甲家挂一份 PCT 客户版专属版式，重出 → 记录改成专属版式的说明
        self._tpl(doc_type="pct_customer", partner=self.alice,
                  name="PCT 客户甲版", content=_docx_bytes("pct_customer.docx"))
        rec2 = self.env["qa.doc.pct"].run_for_work(work, "customer")
        self.assertIn("「客户甲」专用版式", rec2.template_text)
        self.assertIn("PCT 客户甲版", rec2.template_text)

    # ---- 出厂预置的客户/发货商（20.0.1.206.0）------------------------- #
    def test_seeded_shippers_exist(self):
        """预置两家：菲莫国际（现行全量路线）、韩国-友民（等样例）。"""
        fimo = self.env.ref("qa_docs.partner_fimo")
        woomin = self.env.ref("qa_docs.partner_woomin")
        self.assertEqual(fimo.name, "菲莫国际")
        self.assertEqual(woomin.name, "韩国-友民")
        self.assertTrue(fimo.qa_doc_is_shipper)
        self.assertTrue(woomin.qa_doc_is_shipper)

    def test_shipper_list_only_shows_shippers(self):
        """资料模块「客户/发货商」菜单只该列客户，不该混进 OdooBot / 我的公司。"""
        woomin = self.env.ref("qa_docs.partner_woomin")
        shown = self.env["res.partner"].search([("qa_doc_is_shipper", "=", True)])
        self.assertIn(woomin, shown)
        self.assertNotIn(self.env.ref("base.partner_root"), shown)
        self.assertNotIn(self.env.ref("base.main_partner"), shown)

    def test_shipper_template_count_and_button(self):
        """列表上的「专用版式」计数 = 绑到这一家的在用版式数；按钮只出这一家的。"""
        woomin = self.env.ref("qa_docs.partner_woomin")
        # 友民自带一条 CoA 客户版式（211.0 起随模块装进来），在它上面加
        baseline = woomin.qa_doc_template_count
        self.assertGreaterEqual(baseline, 1)
        tpl = self._tpl(doc_type="pct_customer", partner=woomin, name="友民 PCT 客户版",
                        content=_docx_bytes("pct_customer.docx"))
        woomin.invalidate_recordset()  # 计数是算出来的，换了数据要让缓存失效
        self.assertEqual(woomin.qa_doc_template_count, baseline + 1)
        action = woomin.action_open_qa_doc_templates()
        self.assertEqual(action["domain"], [("partner_id", "=", woomin.id)])
        # 归档后不再算专用版式
        tpl.state = "archived"
        woomin.invalidate_recordset()
        self.assertEqual(woomin.qa_doc_template_count, baseline)
        # 「配了专用版式」筛选走的就是这个计数的 search
        self.assertIn(woomin, self.env["res.partner"].search(
            [("qa_doc_template_count", ">", 0)]))
        self.assertNotIn(self.alice, self.env["res.partner"].search(
            [("qa_doc_template_count", ">", 0)]))

    def test_woomin_route_independent_from_fimo(self):
        """两家的版式互不串台：只给友民挂了，菲莫国际还是内置那几份。"""
        woomin = self.env.ref("qa_docs.partner_woomin")
        fimo = self.env.ref("qa_docs.partner_fimo")
        # 自带的 v1 之上再加一版 v2：取版式按版本倒序，拿到的是新的这版
        tpl = self._tpl(doc_type="coa", partner=woomin, name="友民 CoA 版", version="v2")
        self.assertEqual(self.Template.resolve("coa", woomin)[2], tpl)
        src, label, rec = self.Template.resolve("coa", fimo)
        self.assertIsInstance(src, str)
        self.assertFalse(rec)
        self.assertIn("内置版式", label)

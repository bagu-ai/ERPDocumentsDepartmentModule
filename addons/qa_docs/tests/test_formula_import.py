import os
import tempfile

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

from odoo.addons.qa_docs.services import formula_sheet

HEADER = ["编号及英文品名", "香精编号", "香精中文成分", "英文名称", "成分比例（%）", "CAS号", "成分比例（%）"]


def _write_book(rows, title_row=None, sheet_name="最终"):
    """写一份最小的成分表：rows 是最终表的数据行。"""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name
    if title_row:
        ws.append([title_row])
    ws.append(HEADER)
    for row in rows:
        ws.append(list(row))
    path = os.path.join(tempfile.mkdtemp(), "成分表.xlsx")
    wb.save(path)
    return path


class TestFormulaSheetParse(TransactionCase):
    """成分表解析：块状前填充、口径后缀、合计行、表头不在第一行。"""

    def _rows(self):
        return [
            ["HU-1 Apple胶囊", "SS-1\n客户", "叶醇", "LEAF ALCOHOL", 0.135, "928-96-1", 0.15],
            ["", "", "L-薄荷醇", "L-Menthol", 15.552, "2216-51-5", 17.28],
            ["", "", "合计", "", 90, "", 100],
            ["HU-1 Apple胶囊", "SS-1\n海关", "叶醇", "LEAF ALCOHOL", 0.135, "928-96-1", 0.15],
            ["", "", "合计", "", 90, "", 100],
            ["HU-2 Cherry胶囊", "SS-2", "丁酸异戊酯", "ISOAMYL BUTYRATE", 0.999, "106-27-4", 1.11],
        ]

    def test_blocks_and_sums(self):
        path = _write_book(self._rows())
        try:
            book = formula_sheet.load(path)
        finally:
            os.remove(path)
        self.assertEqual(book["sheet"], "最终")
        self.assertEqual(book["sheets"], ["最终"])
        self.assertEqual(len(book["blocks"]), 3)
        by_scope = {(b["code"], b["scope"]): b for b in book["blocks"]}
        cust = by_scope[("SS-1", "客户")]
        self.assertEqual(cust["count"], 2)                    # 合计行不算成分
        self.assertAlmostEqual(cust["pct_finished_sum"], 15.687, places=3)
        self.assertAlmostEqual(cust["pct_flavor_sum"], 17.43, places=3)
        self.assertEqual(cust["missing_en"], 0)
        self.assertEqual(cust["missing_cas"], 0)
        self.assertEqual(cust["rows"][0]["en_raw"], "LEAF ALCOHOL")
        self.assertEqual(cust["rows"][1]["cas"], "2216-51-5")
        # 没写口径后缀的块 scope 为空（导入时会让补，不猜）
        self.assertEqual(by_scope[("SS-2", "")]["count"], 1)

    def test_header_not_on_first_row(self):
        path = _write_book(self._rows(), title_row="某某公司 2026 年成分表")
        try:
            book = formula_sheet.load(path)
        finally:
            os.remove(path)
        self.assertEqual(len(book["blocks"]), 3)

    def test_bad_columns(self):
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.title = "最终"
        ws.append(["随便", "写点", "什么"])
        ws.append(["a", "b", "c"])
        path = os.path.join(tempfile.mkdtemp(), "bad.xlsx")
        wb.save(path)
        try:
            with self.assertRaises(ValueError):
                formula_sheet.load(path)
        finally:
            os.remove(path)


class TestFormulaImport(TransactionCase):
    """成分表 → 配方行：客户版/海关版各一套，干跑不落库，重跑不重复。"""

    def setUp(self):
        super().setUp()
        self.product = self.env["product.product"].create(
            {"name": "成分表测试产品", "default_code": "HU-99003-1"}
        )
        self.batch = self.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": self.product.id,
                "lot_no": "201026-011",
                "production_date": "2026-10-20",
                "state": "running",
            }
        )
        self.work = self.env["qa.doc.batch"].create(
            {
                "batch_id": self.batch.id,
                "flavor_name": "Apple 香",
                "flavor_code": "SS-99003-1",
                "particle_size": "3.50mm",
                "unit_weight": "21.00±1.50mg",
            }
        )
        # 库里已有一版客户配方，其中辛癸酸甘油酯被标成载体：重导后要保住这个 kind
        self.formula = self.env["qa.doc.formula"].create(
            {
                "name": "手录的客户版",
                "product_id": self.product.id,
                "flavor_code": "SS-99003-1",
                "variant": "customer",
                "version": "v1",
                "state": "approved",
            }
        )
        self.env["qa.doc.ingredient"].create(
            [
                {"formula_id": self.formula.id, "seq": 1, "material_name_cn": "辛癸酸甘油酯",
                 "pct_flavor": 78.52, "pct_finished": 70.668, "kind": "carrier"},
            ]
        )

    def _make_file(self):
        rows = [
            ["HU-99003-1 Apple胶囊", "SS-99003-1\n客户", "叶醇", "LEAF ALCOHOL", 0.135, "928-96-1", 0.15],
            ["", "", "辛癸酸甘油酯", "Capric Triglyceride", 70.668, "73398-61-5", 78.52],
            ["", "", "合计", "", 70.803, "", 78.67],
            ["HU-99003-1 Apple胶囊", "SS-99003-1\n海关", "L-薄荷醇", "L-Menthol", 15.552, "2216-51-5", 17.28],
            ["", "", "合计", "", 15.552, "", 17.28],
        ]
        return _write_book(rows)

    def test_draft_order_binds_batch(self):
        """草稿单（还没批次）导入成分表：自动认产品 + 香精编号，建批次挂上。"""
        draft = self.env["qa.doc.batch"].create({"flavor_name": "Apple 香"})
        self.assertFalse(draft.batch_id)
        path = self._make_file()
        try:
            summary = draft.import_formula_sheet(
                path, apply=True, file_name="成分表.xlsx",
                lot_no="261204-001", production_date="2026-12-04",
            )
        finally:
            os.remove(path)
        self.assertTrue(draft.batch_id)
        self.assertEqual(draft.product_id.default_code, "HU-99003-1")
        self.assertEqual(draft.lot_no, "261204-001")
        self.assertEqual(str(draft.prod_date), "2026-12-04")
        self.assertEqual(draft.flavor_code, "SS-99003-1")
        self.assertEqual(len(summary["variants"]), 2)

    def test_draft_dry_run_creates_nothing(self):
        """预览（dry run）不许建批次/绑单——预览跑一次就多一个批次是事故。"""
        draft = self.env["qa.doc.batch"].create({"flavor_name": "Apple 香"})
        path = self._make_file()
        try:
            summary = draft.import_formula_sheet(path, apply=False, file_name="成分表.xlsx",
                                                 lot_no="261204-002")
        finally:
            os.remove(path)
        self.assertEqual(len(summary["variants"]), 2)
        self.assertFalse(draft.batch_id)
        self.assertFalse(self.env["qa.batch"].search([("lot_no", "=", "261204-002")]))

    def test_force_block_binds_that_product(self):
        """选配方窗口里点定的一块：按它认产品/香精编号，不再猜。"""
        draft = self.env["qa.doc.batch"].create({})
        rows = [
            ["HU-99005-1 Qwapple胶囊", "SS-99005-1\n客户", "叶醇", "LEAF ALCOHOL", 1, "928-96-1", 1],
            ["HU-99006-1 Zworp胶囊", "SS-99006-1\n客户", "叶醇", "LEAF ALCOHOL", 1, "928-96-1", 1],
        ]
        path = _write_book(rows)
        try:
            summary = draft.import_formula_sheet(
                path, apply=True, lot_no="261204-003",
                force_product="HU-99006-1 Zworp胶囊", force_code="SS-99006-1",
            )
        finally:
            os.remove(path)
        self.assertTrue(draft.batch_id)
        self.assertEqual(draft.product_id.default_code, "HU-99006-1")
        self.assertEqual(draft.flavor_code, "SS-99006-1")
        self.assertEqual(len(summary["variants"]), 1)

    def test_draft_order_refuses_multiple_recipes(self):
        """草稿单 + 成分表里有多套配方 → 停下来让人填香精编号，别乱认。"""
        draft = self.env["qa.doc.batch"].create({})
        rows = [
            ["HU-99004-1 Apple胶囊", "SS-99004-1\n客户", "叶醇", "LEAF ALCOHOL", 1, "928-96-1", 1],
            ["HU-99005-1 Cherry胶囊", "SS-99005-1\n客户", "叶醇", "LEAF ALCOHOL", 1, "928-96-1", 1],
        ]
        path = _write_book(rows)
        try:
            with self.assertRaises(UserError) as ctx:
                draft.import_formula_sheet(path, apply=True, lot_no="1")
        finally:
            os.remove(path)
        self.assertIn("认不准", str(ctx.exception))
        self.assertFalse(draft.batch_id)

    def test_draft_choice_names_the_given_code(self):
        """填了香精编号但对不上：报错要说「没有这个编号」，不能再说「还没填编号」。"""
        rows = [
            ["HU-99004-1 Apple胶囊", "SS-99004-1\n客户", "叶醇", "LEAF ALCOHOL", 1, "928-96-1", 1],
            ["HU-99005-1 Cherry胶囊", "SS-99005-1\n客户", "叶醇", "LEAF ALCOHOL", 1, "928-96-1", 1],
        ]
        draft = self.env["qa.doc.batch"].create({"flavor_code": "TB-99008-9"})
        path = _write_book(rows)
        # 这里不用 assertRaises：Odoo 的 assertRaises 会开 savepoint 并回滚，
        # 回滚会把 _draft_choice 落在作业单上的候选块一起丢掉
        try:
            try:
                draft.import_formula_sheet(path, apply=False)
                self.fail("多套配方应该报错，不能猜")
            except UserError as exc:
                msg = str(exc)
        finally:
            os.remove(path)
        self.assertIn("TB-99008-9", msg)          # 说的是用户填的那个编号
        self.assertIn("认不准用哪一套", msg)        # 控制器靠这句转成候选块
        self.assertNotIn("还没有香精编号", msg)
        # 全量候选留给网页点选（每个候选带产品/香精编号/行数）
        self.assertEqual(len(draft.formula_candidates), 2)
        self.assertTrue(all(c["rows"] == 1 for c in draft.formula_candidates))

    def test_draft_choice_code_matches_two_products(self):
        """同一个香精编号挂在两个产品上：说明「对上 N 套」，别说成没填编号。"""
        rows = [
            ["HU-99009-1 Apple胶囊", "SS-99009-1\n客户", "叶醇", "LEAF ALCOHOL", 1, "928-96-1", 1],
            ["HU-99010-1 Cherry胶囊", "SS-99009-1\n客户", "叶醇", "LEAF ALCOHOL", 1, "928-96-1", 1],
        ]
        draft = self.env["qa.doc.batch"].create({"flavor_code": "SS-99009-1"})
        path = _write_book(rows)
        try:
            with self.assertRaises(UserError) as ctx:
                draft.import_formula_sheet(path, apply=False)
        finally:
            os.remove(path)
        msg = str(ctx.exception)
        self.assertIn("对上 2 套配方", msg)
        self.assertNotIn("还没有香精编号", msg)

    def test_dry_run_writes_nothing(self):
        path = self._make_file()
        try:
            summary = self.work.import_formula_sheet(path, apply=False, file_name="成分表.xlsx")
        finally:
            os.remove(path)
        self.assertFalse(summary["applied"])
        self.assertEqual(len(summary["variants"]), 2)
        self.assertEqual(self.formula.ingredient_ids.mapped("material_name_cn"), ["辛癸酸甘油酯"])
        self.assertFalse(
            self.env["qa.doc.formula"].search(
                [("product_id", "=", self.product.id), ("variant", "=", "customs")]
            )
        )

    def test_apply_replaces_and_keeps_kind(self):
        path = self._make_file()
        try:
            summary = self.work.import_formula_sheet(path, apply=True, file_name="成分表.xlsx")
        finally:
            os.remove(path)
        self.assertTrue(summary["applied"])
        variants = {v["market"]: v for v in summary["variants"]}
        self.assertEqual(variants["customer"]["rows"], 2)
        self.assertEqual(variants["customer"]["formula_id"], self.formula.id)
        self.assertTrue(variants["customs"]["created"])

        cust = self.formula
        self.assertEqual(
            cust.ingredient_ids.sorted("seq").mapped("material_name_cn"), ["叶醇", "辛癸酸甘油酯"]
        )
        carrier = cust.ingredient_ids.filtered(lambda r: r.material_name_cn == "辛癸酸甘油酯")
        self.assertEqual(carrier.kind, "carrier")            # 载体标号没被冲掉
        leaf = cust.ingredient_ids.filtered(lambda r: r.material_name_cn == "叶醇")
        self.assertEqual(leaf.material_name_en, "LEAF ALCOHOL")
        self.assertEqual(leaf.cas_no, "928-96-1")
        self.assertAlmostEqual(leaf.pct_finished, 0.135, places=3)
        self.assertAlmostEqual(leaf.pct_flavor, 0.15, places=3)

        customs = self.env["qa.doc.formula"].browse(variants["customs"]["formula_id"])
        self.assertEqual(customs.variant, "customs")
        self.assertEqual(customs.ingredient_ids.mapped("material_name_cn"), ["L-薄荷醇"])
        self.assertEqual(self.work.formula_customer_id, cust)
        self.assertEqual(self.work.formula_customs_id, customs)

        # 再导一次：还是这两行，不重复
        path = self._make_file()
        try:
            self.work.import_formula_sheet(path, apply=True, file_name="成分表.xlsx")
        finally:
            os.remove(path)
        self.assertEqual(len(cust.ingredient_ids), 2)
        self.assertEqual(
            self.env["qa.doc.formula"].search_count(
                [("product_id", "=", self.product.id), ("variant", "=", "customer")]
            ),
            1,
        )

    def test_suffixed_product_matches_base_block(self):
        """作业单产品是 HU-99003-1B（同产品另一批），成分表里只有 HU-99003-1：按基础编号认。"""
        other = self.env["product.product"].create(
            {"name": "HU-99003-1B", "default_code": "HU-99003-1B"}
        )
        batch = self.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": other.id,
                "lot_no": "201026-099",
                "production_date": "2026-10-20",
                "state": "running",
            }
        )
        work = self.env["qa.doc.batch"].create(
            {"batch_id": batch.id, "flavor_code": "SS-99003-1", "particle_size": "3.50mm",
             "unit_weight": "21.00±1.50mg"}
        )
        path = self._make_file()
        try:
            summary = work.import_formula_sheet(path, apply=True, file_name="成分表.xlsx")
        finally:
            os.remove(path)
        self.assertEqual(len(summary["variants"]), 2)
        variants = {v["market"]: v for v in summary["variants"]}
        self.assertEqual(variants["customer"]["rows"], 2)
        # 新产品的配方挂到新产品名下，不碰原产品那份
        formula = self.env["qa.doc.formula"].browse(variants["customer"]["formula_id"])
        self.assertEqual(formula.product_id, other)
        self.assertEqual(self.formula.ingredient_ids.mapped("material_name_cn"), ["辛癸酸甘油酯"])

    def test_flavor_mismatch_is_reported(self):
        self.work.flavor_code = "SS-9999"
        path = self._make_file()
        try:
            with self.assertRaises(UserError) as ctx:
                self.work.import_formula_sheet(path, apply=False)
        finally:
            os.remove(path)
        self.assertIn("SS-99003-1", str(ctx.exception))

    def test_missing_scope_is_reported(self):
        rows = [
            ["HU-99003-1 Apple胶囊", "SS-99003-1", "叶醇", "LEAF ALCOHOL", 0.135, "928-96-1", 0.15],
        ]
        path = _write_book(rows)
        try:
            with self.assertRaises(UserError) as ctx:
                self.work.import_formula_sheet(path, apply=False)
        finally:
            os.remove(path)
        self.assertIn("客户", str(ctx.exception))


class TestSpecDefaults(TransactionCase):
    """香型按产品名推、粒径/单粒重沿用同产品上一张单（20.0.1.38.0）。"""

    def test_spec_defaults(self):
        product = self.env["product.product"].create(
            {"name": "[HU-99020-1] Apricot胶囊", "default_code": "HU-99020-1"}
        )
        batch = self.env["qa.batch"].create({
            "batch_type": "capsule", "product_id": product.id,
            "lot_no": "260101-001", "state": "running",
        })
        old = self.env["qa.doc.batch"].create({
            "batch_id": batch.id, "particle_size": "3.50mm", "unit_weight": "21.00±1.50mg",
        })
        batch2 = self.env["qa.batch"].create({
            "batch_type": "capsule", "product_id": product.id,
            "lot_no": "260102-001", "state": "running",
        })
        new = self.env["qa.doc.batch"].create({"batch_id": batch2.id, "flavor_name": "Apricot 香"})
        upd = new._fill_spec_defaults()
        self.assertEqual(new.particle_size, "3.50mm")
        self.assertEqual(new.unit_weight, "21.00±1.50mg")
        self.assertIn("particle_size", upd)

    def test_flavor_name_from_product(self):
        product = self.env["product.product"].create(
            {"name": "[HU-99021-1] Zworp胶囊", "default_code": "HU-99021-1"}
        )
        batch = self.env["qa.batch"].create({
            "batch_type": "capsule", "product_id": product.id,
            "lot_no": "260103-001", "state": "running",
        })
        work = self.env["qa.doc.batch"].create({"batch_id": batch.id})
        work._fill_spec_defaults()
        self.assertEqual(work.flavor_name, "Zworp 香")

    def test_flavor_name_from_parenthesized_product(self):
        """「芳香胶囊（Apple）」这种产品名：香型取括号里的词，不是整串。"""
        product = self.env["product.product"].create(
            {"name": "[HU-99022-1] 芳香胶囊（Apple）", "default_code": "HU-99022-1"}
        )
        batch = self.env["qa.batch"].create({
            "batch_type": "capsule", "product_id": product.id,
            "lot_no": "260104-001", "state": "running",
        })
        work = self.env["qa.doc.batch"].create({"batch_id": batch.id})
        work._fill_spec_defaults()
        self.assertEqual(work.flavor_name, "Apple 香")

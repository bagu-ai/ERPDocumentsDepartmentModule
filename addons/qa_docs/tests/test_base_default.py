from odoo.tests.common import TransactionCase


BASE = [
    {"cn": "琼脂", "en": "Agar", "pct": 6.253, "cas": "9002-18-0"},
    {"cn": "洁冷胶", "en": "Gellan Gum", "pct": 3.681, "cas": "71010-52-1"},
    {"cn": "亮蓝", "en": "Erioglaucine Disodium Salt", "pct": 0.012, "cas": "3844-45-9"},
    {"cn": "柠檬黄", "en": "Tartrazine", "pct": 0.054, "cas": "1934-21-0"},
]


class TestBaseDefault(TransactionCase):
    """产品默认基础料：新建作业单自动带出、改默认值不动老单、差异能提示。"""

    def setUp(self):
        super().setUp()
        self.product = self.env["product.product"].create(
            {"name": "默认基础料测试产品", "default_code": "HU-99005-1"}
        )

    def _new_work(self, lot="201026-013"):
        batch = self.env["qa.batch"].create(
            {
                "batch_type": "capsule",
                "product_id": self.product.id,
                "lot_no": lot,
                "production_date": "2026-10-20",
                "state": "running",
            }
        )
        return self.env["qa.doc.batch"].create({"batch_id": batch.id})

    def test_save_default_and_snapshot(self):
        Default = self.env["qa.doc.base.default"]
        default = Default.save_rows(self.product, "customer", BASE, source="excel", note="色素配方表")
        self.assertEqual(default.line_count, 4)
        self.assertAlmostEqual(default.total_ratio, 10.0, places=3)
        self.assertTrue(default.total_ok)

        work = self._new_work()
        base = self.env["qa.doc.base"].find_for(work, "customer")
        self.assertTrue(base, "新建作业单应自动带出产品默认基础料")
        self.assertEqual(base.line_count, 4)
        self.assertAlmostEqual(base.total_ratio, 10.0, places=3)
        self.assertEqual(base.source, "excel")
        self.assertIn("按产品默认值带出", base.note or "")

    def test_default_change_does_not_touch_old_work(self):
        Default = self.env["qa.doc.base.default"]
        Default.save_rows(self.product, "customer", BASE, source="manual")
        old = self._new_work("201026-014")
        old_base = self.env["qa.doc.base"].find_for(old, "customer")
        old_rows = [(l.name_cn, round(l.ratio, 3)) for l in old_base.line_ids]

        # 产品默认值改了（色素配比调整）
        changed = [dict(r) for r in BASE]
        changed[0]["pct"] = 6.300
        changed[3]["pct"] = 0.007
        Default.save_rows(self.product, "customer", changed, source="manual")

        old_base.invalidate_recordset()
        self.assertEqual([(l.name_cn, round(l.ratio, 3)) for l in old_base.line_ids], old_rows)

        # 新单拿新的
        new = self._new_work("201026-015")
        new_base = self.env["qa.doc.base"].find_for(new, "customer")
        self.assertAlmostEqual(
            new_base.line_ids.filtered(lambda l: l.name_cn == "琼脂").ratio, 6.300, places=3
        )

    def test_diff_from_default(self):
        Default = self.env["qa.doc.base.default"]
        Default.save_rows(self.product, "customer", BASE, source="manual")
        work = self._new_work()
        Base = self.env["qa.doc.base"]
        self.assertEqual(Base.diff_from_default(work, "customer"), [])

        Base.save_rows(
            work, "customer",
            [{"cn": "琼脂", "en": "Agar", "pct": 6.100, "cas": "9002-18-0"}],
            source="manual",
        )
        diffs = Base.diff_from_default(work, "customer")
        self.assertTrue(any("琼脂" in d and "6.1" in d for d in diffs), diffs)
        self.assertTrue(any("被删掉" in d for d in diffs), diffs)

    def test_no_default_no_snapshot(self):
        work = self._new_work()
        self.assertFalse(self.env["qa.doc.base"].find_for(work, "customer"))
        self.assertEqual(self.env["qa.doc.base"].diff_from_default(work, "customer"), [])

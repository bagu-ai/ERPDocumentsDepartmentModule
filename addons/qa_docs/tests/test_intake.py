# -*- coding: utf-8 -*-
"""导入资料：拖进来的文件与识别结果要存进数据库，随时能看、能下载。"""

from odoo.tests.common import TransactionCase


class TestIntakeArchive(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env["product.product"].create(
            {"name": "导入资料测试", "default_code": "HU-99002-1"}
        )
        cls.batch = cls.env["qa.batch"].create({
            "batch_type": "capsule",
            "product_id": cls.product.id,
            "lot_no": "201026-011",
            "production_date": "2026-10-20",
            "state": "running",
        })
        cls.work = cls.env["qa.doc.batch"].create({
            "batch_id": cls.batch.id,
            "flavor_name": "Apple 香",
            "flavor_code": "SS-99002-1",
            "particle_size": "3.50mm",
            "unit_weight": "21.00±1.50mg",
        })

    def test_archive_saves_file_and_parsed_data(self):
        rec = self.env["qa.doc.intake"].archive(
            self.work, "formula", "成分表.xlsx", b"abc123",
            parsed={"blocks": 3}, marker="仅预览",
        )
        self.assertEqual(rec.file_size, 6)
        self.assertEqual(len(rec.sha256), 64)
        self.assertTrue(rec.attachment_id)
        self.assertEqual(rec.attachment_id.res_model, "qa.doc.batch")
        self.assertEqual(rec.attachment_id.res_id, self.work.id)
        self.assertEqual(rec.parsed, {"blocks": 3})
        self.assertIn("/web/content/", rec.action_view()["url"])
        self.assertIn("download=true", rec.action_download()["url"])

    def test_intake_shows_on_work(self):
        self.env["qa.doc.intake"].archive(self.work, "lab", "检测记录表.jpg", b"img")
        self.assertEqual(len(self.work.intake_ids), 1)
        self.assertEqual(self.work.intake_ids.kind, "lab")

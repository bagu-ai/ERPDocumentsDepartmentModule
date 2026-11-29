from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes


class TestDocBanlist(TransactionCase):
    """禁用清单：多版本、CAS 规范化、CAS 优先/名称兜底。"""

    def setUp(self):
        super().setUp()
        attachment = self.env["ir.attachment"].create(
            {"name": "ban.xlsx", "raw": BinaryBytes(b"ban", filename="ban.xlsx")}
        )
        self.source = self.env["qa.doc.source"].create(
            {
                "name": "测试禁用清单",
                "kind": "xlsx_banlist",
                "attachment_id": attachment.id,
                "file_name": "ban.xlsx",
                "file_sha256": "sha-ban-test",
                "provider": "法规",
            }
        )
        self.banlist = self.env["qa.doc.banlist"].create(
            {
                "name": "测试 RU 清单",
                "list_code": "TEST-RU",
                "version_label": "test-v1",
                "source_id": self.source.id,
                "state": "active",
            }
        )
        Line = self.env["qa.doc.banlist.line"]
        Line.create(
            {
                "banlist_id": self.banlist.id,
                "seq": 1,
                "cas_no": "4940-11-8",
                "cas_raw": "4940-11-08 00:00:00",
                "name_cn": "乙基麦芽酚",
                "match_type": "both",
            }
        )
        Line.create(
            {
                "banlist_id": self.banlist.id,
                "seq": 2,
                "name_cn": "伞菌酸",
                "match_type": "name",
            }
        )

    def test_normalize_cas(self):
        Banlist = self.env["qa.doc.banlist"]
        self.assertEqual(Banlist.normalize_cas("4940-11-08 00:00:00"), "4940-11-8")
        self.assertEqual(Banlist.normalize_cas("2305-05-07"), "2305-05-7")
        self.assertFalse(Banlist.normalize_cas("N/A"))

    def test_find_by_cas(self):
        lines = self.env["qa.doc.banlist"].find_matches(
            cas_no="4940-11-08 00:00:00", list_codes=["TEST-RU"]
        )
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines.name_cn, "乙基麦芽酚")

    def test_find_by_name(self):
        lines = self.env["qa.doc.banlist"].find_matches(
            name_cn="伞菌酸", list_codes=["TEST-RU"]
        )
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines.match_type, "name")

    def test_not_found(self):
        lines = self.env["qa.doc.banlist"].find_matches(
            cas_no="123-45-6", list_codes=["TEST-RU"]
        )
        self.assertFalse(lines)

    def test_version_unique(self):
        with self.assertRaises(Exception), self.env.cr.savepoint():
            self.env["qa.doc.banlist"].create(
                {
                    "name": "重复版本",
                    "list_code": "TEST-RU",
                    "version_label": "test-v1",
                    "source_id": self.source.id,
                }
            )

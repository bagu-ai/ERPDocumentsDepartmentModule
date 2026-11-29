from odoo.tests.common import TransactionCase
from odoo.tools.binary import BinaryBytes


class TestFlavorSource(TransactionCase):
    """资料版本：必须有原件；同公司同内容不重复登记。"""

    def _attachment(self, name="ledger.xlsx", content=b"abc"):
        return self.env["ir.attachment"].create(
            {"name": name, "raw": BinaryBytes(content, filename=name)}
        )

    def _source(self, sha="sha-1", name="车间台账 v1"):
        return self.env["qa.fla.source"].create(
            {
                "name": name,
                "kind": "workshop_ledger",
                "attachment_id": self._attachment(content=sha.encode()).id,
                "file_name": "ledger.xlsx",
                "file_sha256": sha,
            }
        )

    def test_source_requires_attachment(self):
        source = self._source()
        self.assertTrue(source.attachment_id)
        self.assertEqual(source.state, "active")

    def test_same_sha_not_duplicated(self):
        self._source()
        with self.assertRaises(Exception), self.env.cr.savepoint():
            self._source(name="重复版本")

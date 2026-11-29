import json

from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user


class TestAgentActions(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.session = cls.env["agt.chat.session"].create({"name": "t"})
        cls.pending = cls.env["agt.pending.action"].create(
            {
                "session_id": cls.session.id,
                "summary": "查询批次",
                "tool": "search_read",
                "model_name": "qa.batch",
                "args_json": json.dumps({"domain": [], "fields": ["name"], "limit": 5}),
            }
        )

    def test_execute_as_user(self):
        result = self.pending.execute()
        self.assertEqual(self.pending.state, "done")
        self.assertIsInstance(result, list)
        log = self.env["agt.action.log"].search([("model_name", "=", "qa.batch")], limit=1)
        self.assertTrue(log)

    def test_no_permission(self):
        user = new_test_user(self.env, login="agt_no_perm", groups="base.group_user")
        pending = self.env["agt.pending.action"].create(
            {
                "session_id": self.session.id,
                "user_id": user.id,
                "summary": "查询批次",
                "tool": "search_read",
                "model_name": "qa.batch",
                "args_json": json.dumps({"domain": [], "fields": ["name"], "limit": 5}),
            }
        )
        with self.assertRaises(AccessError):
            pending.with_user(user).execute()

    def test_other_user_cannot_execute(self):
        user = new_test_user(self.env, login="agt_other", groups="base.group_user")
        with self.assertRaises(AccessError):
            self.pending.with_user(user).execute()

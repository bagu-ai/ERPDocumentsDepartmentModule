from odoo.tests.common import TransactionCase, new_test_user


class TestQaPermissions(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.dept_a = cls.env["plat.department"].create(
            {"name": "品管 A", "code": "QA-A", "company_id": cls.company.id}
        )
        cls.dept_b = cls.env["plat.department"].create(
            {"name": "品管 B", "code": "QA-B", "company_id": cls.company.id}
        )
        cls.product = cls.env["product.product"].create({"name": "Test Capsule"})
        cls.user_a = new_test_user(
            cls.env, login="qa_user_a", groups="base.group_user,qa_base.group_qa_user", department_id=cls.dept_a.id
        )
        cls.user_b = new_test_user(
            cls.env, login="qa_user_b", groups="base.group_user,qa_base.group_qa_user", department_id=cls.dept_b.id
        )
        cls.manager_a = new_test_user(
            cls.env, login="qa_manager_a", groups="base.group_user,qa_base.group_qa_manager", department_id=cls.dept_a.id, clearance_level=3
        )
        cls.secret_batch = cls.env["qa.batch"].create(
            {
                "product_id": cls.product.id,
                "lot_no": "LOT-SECRET",
                "company_id": cls.company.id,
                "department_id": cls.dept_a.id,
                "security_level": 3,
            }
        )
        cls.batch_a = cls.env["qa.batch"].create(
            {
                "product_id": cls.product.id,
                "lot_no": "LOT-A",
                "company_id": cls.company.id,
                "department_id": cls.dept_a.id,
            }
        )

    def test_department_isolation(self):
        domain = [("lot_no", "=", "LOT-A")]
        self.assertEqual(self.env["qa.batch"].search_count(domain), 1)
        self.assertEqual(
            self.env["qa.batch"].with_user(self.user_a).search_count(domain), 1
        )
        self.assertEqual(
            self.env["qa.batch"].with_user(self.user_b).search_count(domain), 0
        )
        self.assertEqual(
            self.env["qa.batch"].with_user(self.manager_a).search_count(domain), 1
        )
        secret = [("lot_no", "=", "LOT-SECRET")]
        self.assertEqual(self.env["qa.batch"].with_user(self.user_a).search_count(secret), 0)
        self.assertEqual(self.env["qa.batch"].with_user(self.manager_a).search_count(secret), 1)

    def test_readonly_cannot_write(self):
        readonly = new_test_user(
            self.env,
            login="qa_readonly",
            groups="base.group_user,qa_base.group_qa_readonly",
            department_id=self.dept_a.id,
        )
        with self.assertRaises(Exception):
            self.env["qa.batch"].with_user(readonly).create(
                {"product_id": self.product.id, "lot_no": "LOT-X"}
            )

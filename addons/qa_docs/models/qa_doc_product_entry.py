from odoo import api, fields, models
from odoo.exceptions import AccessError

DOCS_GROUP = "qa_docs.group_docs_user"


class ProductTemplate(models.Model):
    """产品表单上的「资料事实」入口。

    口径（docs/contracts/events.md §3.2）：事实的值必须真实测算后由使用者录入，
    商品名由使用者选定。所以这里只做**入口与计数**，绝不替使用者生成事实。
    """

    _inherit = "product.template"

    qa_doc_fact_count = fields.Integer(
        string="资料事实", compute="_compute_qa_doc_fact_count"
    )

    def _qa_docs_may_read(self):
        """资料组、系统管理员、超级用户（含 sudo）可读事实；其他部门看到 0，不抛权限栈。

        与 security/ir.access.csv 中 base.group_system 那条 crud 授权保持一致。
        """
        return (
            self.env.su
            or self.env.user.has_group(DOCS_GROUP)
            or self.env.user.has_group("base.group_system")
        )

    @api.depends("product_variant_id")
    def _compute_qa_doc_fact_count(self):
        # 产品表单是三个部门共用的界面；非资料组用户不能读 qa.doc.fact，
        # 这里先判组给 0，避免在产品页上抛 AccessError。
        allowed = self._qa_docs_may_read()
        Fact = self.env["qa.doc.fact"]
        for tmpl in self:
            tmpl.qa_doc_fact_count = (
                Fact.search_count([("product_id.product_tmpl_id", "=", tmpl.id)])
                if allowed
                else 0
            )

    def action_open_qa_doc_facts(self):
        """打开该商品的事实列表；新建时带商品与业务键默认值。"""
        self.ensure_one()
        if not self._qa_docs_may_read():
            raise AccessError("只有资料组可以查看资料事实。")
        ctx = {
            "default_entity_type": "product",
            # 业务键默认取商品编码；没有编码时退回名称，使用者仍可改
            "default_entity_key": self.default_code or self.name,
        }
        # 只有单变体商品能定到具体 variant；多变体交给使用者在表单里选
        if self.product_variant_count == 1 and self.product_variant_id:
            ctx["default_product_id"] = self.product_variant_id.id
        return {
            "type": "ir.actions.act_window",
            "name": "资料事实 · %s" % (self.default_code or self.name),
            "res_model": "qa.doc.fact",
            "view_mode": "list,form",
            "domain": [("product_id.product_tmpl_id", "=", self.id)],
            "context": ctx,
            "help": (
                '<p class="o_view_nocontent_smiling_face">该商品还没有资料事实</p>'
                "<p>点「新建」录入：先选字段编码（F01 商品名 / F06 粒径 / "
                "F07 单粒重 / F25 压破力…），再填真实测算值或原文。</p>"
            ),
        }

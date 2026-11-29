from odoo import fields, models


class QaDocCheckSummary(models.Model):
    """文档判定汇总：一份文档一行，给"待核/覆盖"视图用。

    不是物理表，是 SQL 视图；汇总只统计有实测的判定，待核单独计数。
    """

    _name = "qa.doc.check.summary"
    _description = "文档判定汇总"
    _auto = False
    _rec_name = "document_name"
    _order = "document_id desc"

    document_id = fields.Many2one("qa.doc.document", string="文档", readonly=True)
    document_name = fields.Char(string="文档号", readonly=True)
    product_id = fields.Many2one("product.product", string="产品", readonly=True)
    batch_id = fields.Many2one("qa.batch", string="批次", readonly=True)
    variant = fields.Selection(
        [("customer", "客户版"), ("customs", "海关版"), ("none", "不分版")],
        string="版本",
        readonly=True,
    )
    state = fields.Selection(
        [("draft", "草稿"), ("issued", "已签发"), ("void", "已作废")],
        string="文档状态",
        readonly=True,
    )
    total_count = fields.Integer(string="总项数", readonly=True)
    tested_count = fields.Integer(string="已测项数", readonly=True)
    pass_count = fields.Integer(string="合格项数", readonly=True)
    fail_count = fields.Integer(string="不合格项数", readonly=True)
    pending_count = fields.Integer(string="待核项数", readonly=True)
    na_count = fields.Integer(string="不判定项数", readonly=True)
    pending_items = fields.Text(string="待核项目", readonly=True)
    pending_reasons = fields.Text(string="待核原因", readonly=True)
    summary_text = fields.Char(string="汇总", compute="_compute_summary")

    def _compute_summary(self):
        for rec in self:
            rec.summary_text = (
                "共 %s 项，已测 %s 项，%s 项合格，%s 项不合格，%s 项待核"
                % (
                    rec.total_count,
                    rec.tested_count,
                    rec.pass_count,
                    rec.fail_count,
                    rec.pending_count,
                )
            )

    def init(self):
        """重建 SQL 视图；判定/文档表结构变更后随模块升级刷新。"""
        self.env.cr.execute("DROP VIEW IF EXISTS qa_doc_check_summary")
        self.env.cr.execute(
            """
            CREATE VIEW qa_doc_check_summary AS
            SELECT d.id AS id,
                   d.id AS document_id,
                   d.name AS document_name,
                   d.product_id AS product_id,
                   d.batch_id AS batch_id,
                   d.variant AS variant,
                   d.state AS state,
                   COUNT(c.id) AS total_count,
                   COUNT(c.id) FILTER (WHERE c.result IN ('pass', 'fail')) AS tested_count,
                   COUNT(c.id) FILTER (WHERE c.result = 'pass') AS pass_count,
                   COUNT(c.id) FILTER (WHERE c.result = 'fail') AS fail_count,
                   COUNT(c.id) FILTER (WHERE c.result = 'pending') AS pending_count,
                   COUNT(c.id) FILTER (WHERE c.result = 'na') AS na_count,
                   string_agg(
                       CASE
                           WHEN c.result = 'pending' OR c.null_reason <> 'none'
                           THEN c.name
                       END,
                       ', '
                   ) AS pending_items,
                   string_agg(
                       CASE
                           WHEN c.result = 'pending' OR c.null_reason <> 'none'
                           THEN COALESCE(
                               NULLIF(c.reason, ''),
                               CASE c.null_reason
                                   WHEN 'na' THEN '不适用'
                                   WHEN 'not_detected' THEN '未检出'
                                   WHEN 'not_provided' THEN '未提供'
                                   WHEN 'technical_failure' THEN '技术失败'
                                   ELSE '待核'
                               END
                           )
                       END,
                       ', '
                   ) AS pending_reasons
              FROM qa_doc_document d
              LEFT JOIN qa_doc_check c ON c.document_id = d.id
             GROUP BY d.id
            """
        )

from odoo import fields, models


class QaCapRetentionLedger(models.Model):
    _name = "qa.cap.retention.ledger"
    _description = "留样台账（Excel）"
    _order = "id desc"

    seq = fields.Integer(string="序号")
    customer_name = fields.Char(string="客户名称")
    flavor_code = fields.Char(string="香精编号")
    product_code = fields.Char(string="产品编号", index=True)
    product_name = fields.Char(string="产品名称")
    delivery_qty = fields.Char(string="发货数量")
    capsule_color = fields.Char(string="胶囊颜色")
    production_date = fields.Date(string="生产日期")
    retention_date = fields.Date(string="留样时间")
    retention_qty = fields.Char(string="留样数量")
    location = fields.Char(string="存放地点")
    retention_person = fields.Char(string="留样人")
    days = fields.Integer(string="距今天数")
    stored = fields.Char(string="是否入库")
    match_record = fields.Char(string="实物与记录是否相符")
    label_ok = fields.Char(string="标签是否完好")
    seal_ok = fields.Char(string="封存是否完好")
    leak = fields.Char(string="有无渗漏")
    mold = fields.Char(string="有无霉变")
    temp_ok = fields.Char(string="温湿度是否达标")
    env_ok = fields.Char(string="环境卫生是否达标")
    shelf_ok = fields.Char(string="是否在保质期内")
    destroyed = fields.Char(string="是否销毁")
    destroy_date = fields.Date(string="销毁时间")
    destroy_person = fields.Char(string="销毁人")
    use_purpose = fields.Char(string="调用用途")
    caller = fields.Char(string="调用人")
    call_time = fields.Datetime(string="调用时间")
    approver = fields.Char(string="品管审批人")
    returned = fields.Char(string="是否归还")
    return_date = fields.Date(string="归还时间")
    recorder = fields.Char(string="记录人")


class QaCapLabelCheckLedger(models.Model):
    _name = "qa.cap.label.check.ledger"
    _description = "产品标识与标签核对记录（Excel）"
    _order = "id desc"

    seq = fields.Integer(string="序号")
    check_date = fields.Date(string="核对日期")
    customer = fields.Char(string="客户")
    product_code = fields.Char(string="产品编号", index=True)
    product_name = fields.Char(string="产品名称")
    flavor_code = fields.Char(string="香精编号")
    diameter = fields.Char(string="粒径")
    color_standard = fields.Char(string="颜色标样编号")
    printer = fields.Char(string="标签打印人员")
    internal_checker = fields.Char(string="内部核对人")
    internal_result = fields.Text(string="内部核对结果（名称/批号/标识）")
    qc_label = fields.Text(string="品管打标签（拍照发品销群）")
    check_result = fields.Text(string="核对结果（名称/批号/标识）")
    conclusion = fields.Char(string="核对结论")
    market_checker = fields.Char(string="市场服务部核对人")
    qc_confirmer = fields.Char(string="品管确认人")


class QaCapLabelIssueLedger(models.Model):
    _name = "qa.cap.label.issue.ledger"
    _description = "标签领用记录（Excel）"
    _order = "id desc"

    seq = fields.Integer(string="序号")
    product_code = fields.Char(string="产品编号", index=True)
    product_name = fields.Char(string="产品名称")
    diameter = fields.Char(string="粒径")
    production_batch = fields.Char(string="生产批次")
    detail = fields.Text(string="标签领用详细")
    issuer = fields.Char(string="发放人")
    receiver = fields.Char(string="领用人")
    issue_date = fields.Date(string="领用日期")
    note = fields.Char(string="备注")

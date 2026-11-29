import base64
import json
import re
from datetime import datetime

import urllib.request
from odoo import fields, models
from odoo.exceptions import UserError
from odoo.tools.binary import BinaryBytes

PROMPT = (
    "这是一张胶囊检测单据/小票。请识别表头和中间数据表，只输出 JSON："
    '{"code":"TB-60349-5","name":"Blueberry","flavor":"SS-101123-1","prod_date":"2026-11-04",'
    '"lot_no":"20261101","qty_kg":605,"diameter_text":"3.4-3.6","diameter":3.5,"rows":[[1,1.490,2.78,1.25,42.83]]}'
    "。code=胶囊编号（TB-…）；rows 列顺序：No | 压力kgf | 直径mm | 压陷mm | 压比%。"
    "序号 1..N 连续；数值只写数字；粒径取排产计划/牌号里的值（范围如 3.4-3.6 原文放 diameter_text，中间值放 diameter）。看不清的字段写 null。只输出 JSON。"
)


def _date(text):
    text = str(text or "").strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return False


class QaCapsuleImageLine(models.TransientModel):
    _name = "qa.cap.image.line"
    _description = "图片识别预览行"
    _order = "sequence"

    wizard_id = fields.Many2one("qa.cap.image.import", required=True, ondelete="cascade")
    sequence = fields.Integer(required=True)
    pressure = fields.Float(digits=(10, 3))
    diameter = fields.Float(digits=(8, 3))
    indentation = fields.Float(digits=(8, 3))
    ratio = fields.Float(digits=(8, 2))


class QaCapsuleImageImport(models.TransientModel):
    _name = "qa.cap.image.import"
    _description = "检测数据图片识别（预览+确认）"

    image = fields.Binary()
    filename = fields.Char()
    order_id = fields.Many2one("qa.cap.order", string="订单")
    code = fields.Char(string="识别胶囊编号")
    name = fields.Char(string="识别名称")
    flavor = fields.Char(string="识别香精")
    prod_date = fields.Date(string="识别生产日期")
    lot_no = fields.Char(string="识别批号")
    qty_kg = fields.Float(string="识别数量(kg)")
    diameter_text = fields.Char(string="识别粒径原文")
    diameter = fields.Float(string="识别粒径(mm)")
    line_ids = fields.One2many("qa.cap.image.line", "wizard_id", string="预览明细")
    state = fields.Selection(
        [("draft", "待识别"), ("preview", "已识别待确认"), ("done", "已写入")], default="draft"
    )
    log = fields.Text(readonly=True)
    truth_test_id = fields.Many2one("qa.test", string="校验用真实检验单")

    def _config(self):
        icp = self.env["ir.config_parameter"].sudo()
        url = icp.get_str("agent.vision.url", "") or icp.get_str("agent.llm.url", "")
        key = icp.get_str("agent.vision.key", "") or icp.get_str("agent.llm.key", "")
        model = icp.get_str("agent.vision.model", "") or icp.get_str("agent.llm.model", "local-model")
        if not url:
            raise UserError("未配置视觉模型地址（agent.vision.url 或 agent.llm.url）")
        return url.rstrip("/"), key, model

    def action_extract(self):
        url, key, model = self._config()
        image = base64.b64decode(bytes(self.image))
        b64 = base64.b64encode(image).decode()
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": PROMPT},
                        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}},
                    ],
                }
            ],
            "temperature": 0,
            "max_tokens": 8000,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        chat_url = url if url.endswith("/chat/completions") else url + "/chat/completions"
        req = urllib.request.Request(
            chat_url,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer %s" % key},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=180) as resp:
                data = json.loads(resp.read().decode())
        except Exception as exc:  # noqa: BLE001
            raise UserError("视觉模型调用失败：%s" % exc) from exc
        message = (data.get("choices") or [{}])[0].get("message") or {}
        content = message.get("content") or message.get("reasoning") or ""
        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        m = re.search(r"\{.*\}", content, re.S)
        if not m:
            self.log = "模型返回非 JSON：%s" % content[:500]
            return self._reopen()
        parsed = json.loads(m.group(0))
        self.write(
            {
                "code": parsed.get("code"),
                "name": parsed.get("name"),
                "flavor": parsed.get("flavor"),
                "prod_date": _date(parsed.get("prod_date")),
                "lot_no": parsed.get("lot_no"),
                "qty_kg": parsed.get("qty_kg") or 0,
                "diameter_text": parsed.get("diameter_text"),
                "diameter": parsed.get("diameter") or 0,
                "state": "preview",
            }
        )
        rows = parsed.get("rows") or []
        self.line_ids.unlink()
        self.env["qa.cap.image.line"].create(
            [
                {
                    "wizard_id": self.id,
                    "sequence": i,
                    "pressure": float(r[1] or 0),
                    "diameter": float(r[2] or 0),
                    "indentation": float(r[3] or 0) if len(r) > 3 else 0,
                    "ratio": float(r[4] or 0) if len(r) > 4 else 0,
                }
                for i, r in enumerate(rows, 1)
                if isinstance(r, (list, tuple)) and len(r) >= 3
            ]
        )
        if not self.order_id and self.code:
            domain = [("capsule_code", "=", self.code)]
            if self.prod_date:
                domain.append(("production_date", "=", self.prod_date))
            order = self.env["qa.cap.order"].search(domain, limit=1)
            if not order:
                order = self.env["qa.cap.order"].search([("capsule_code", "=", self.code)], limit=1)
            self.order_id = order.id if order else False
        self.log = "识别 %s 行；匹配订单：%s" % (len(self.line_ids), self.order_id.capsule_code or "未匹配，确认时新建")
        return self._reopen()

    def action_confirm(self):
        self.ensure_one()
        if self.state != "preview" or not self.line_ids:
            raise UserError("没有可写入的识别结果")
        Order = self.env["qa.cap.order"]
        order = self.order_id
        vals = {
            "capsule_code": self.code or (order.capsule_code if order else False),
            "capsule_name": self.name or (order.capsule_name if order else False),
            "flavor_code": self.flavor or (order.flavor_code if order else False),
            "production_date": self.prod_date or (order.production_date if order else False),
            "lot_no": self.lot_no or (order.lot_no if order else False),
            "qty": self.qty_kg or (order.qty if order else 0),
            "diameter": self.diameter or (order.diameter if order else 0),
            "diameter_range": self.diameter_text or (order.diameter_range if order else False),
        }
        if not order:
            if not vals["capsule_code"]:
                raise UserError("未识别到胶囊编号，无法建单")
            vals["customer_name"] = "待补客户"
            order = Order.create(vals)
        else:
            order.write({k: v for k, v in vals.items() if v})
        if order.state == "draft":
            order.action_confirm()
        if not order.batch_id:
            order.action_create_batch()
        batch = order.batch_id
        group_no = (max(batch.test_ids.mapped("group_no")) if batch.test_ids else 0) + 1
        test = self.env["qa.test"].create(
            {"batch_id": batch.id, "order_id": order.id, "test_type": "physical", "group_no": group_no}
        )
        test.write(
            {
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "sequence": line.sequence,
                            "pressure": line.pressure,
                            "diameter": line.diameter,
                            "indentation": line.indentation,
                            "ratio": line.ratio,
                        },
                    )
                    for line in self.line_ids
                ]
            }
        )
        test.action_compute_judgement()
        jmap = {j.indicator: j for j in test.judgement_ids}
        stat_vals = {}
        if "pressure" in jmap:
            j = jmap["pressure"]
            stat_vals.update({"pressure_mean": j.mean, "pressure_sd": j.sd, "pressure_cv": j.cv, "pressure_rate": j.pass_rate})
        if "diameter" in jmap:
            j = jmap["diameter"]
            stat_vals.update({"diameter_mean": j.mean, "diameter_sd": j.sd, "diameter_rate": j.pass_rate})
        if "ratio" in jmap:
            stat_vals["ratio_mean"] = jmap["ratio"].mean
        if stat_vals:
            order.write(stat_vals)
        if self.image:
            image = base64.b64decode(bytes(self.image))
            att = self.env["ir.attachment"].create(
                {
                    "name": self.filename or "检测数据图片.png",
                    "raw": BinaryBytes(image, self.filename or "检测数据图片.png"),
                    "res_model": "qa.cap.order",
                    "res_id": order.id,
                }
            )
            order.write({"attachment_ids": [(4, att.id)]})
        self.state = "done"
        self.log = "已写入订单 %s / 第%s组 / %s 行 / 判定 %s" % (
            order.capsule_code,
            group_no,
            len(self.line_ids),
            test.result,
        )
        return self._reopen()

    def action_compare(self):
        self.ensure_one()
        if not self.truth_test_id:
            raise UserError("请选择校验用真实检验单")
        truth = {line.sequence: line for line in self.truth_test_id.line_ids}
        fields = ["pressure", "diameter", "indentation", "ratio"]
        compared = matched = 0
        errors = []
        total_abs = 0.0
        for line in self.line_ids:
            ref = truth.get(line.sequence)
            if not ref:
                continue
            for f in fields:
                a, b = getattr(line, f), getattr(ref, f)
                compared += 1
                total_abs += abs(a - b)
                if abs(a - b) <= 0.01:
                    matched += 1
                elif len(errors) < 20:
                    errors.append("第%s行 %s：识别 %s / 真实 %s" % (line.sequence, f, a, b))
        if not compared:
            raise UserError("没有可对比的行（序号不匹配）")
        self.log = "对比 %s 个数值，命中 %s（%.1f%%），平均绝对误差 %.4f\n%s" % (
            compared,
            matched,
            matched * 100.0 / compared,
            total_abs / compared,
            "\n".join(errors),
        )
        return self._reopen()

    def _reopen(self):
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.cap.image.import",
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

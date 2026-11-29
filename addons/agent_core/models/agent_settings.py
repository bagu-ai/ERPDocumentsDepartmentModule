import urllib.request

from odoo import fields, models


class AgtSettings(models.TransientModel):
    _name = "agt.settings"
    _description = "AI 助手设置"

    url = fields.Char(string="API 地址", help="OpenAI 兼容的 /v1/chat/completions 地址")
    api_key = fields.Char(string="API Key")
    model = fields.Char(string="模型名称", default="local-model")
    status = fields.Text(string="状态", readonly=True)

    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        icp = self.env["ir.config_parameter"].sudo()
        res.update(
            {
                "url": icp.get_str("agent.llm.url", ""),
                "api_key": icp.get_str("agent.llm.key", ""),
                "model": icp.get_str("agent.llm.model", "local-model"),
            }
        )
        return res

    def action_save(self):
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_str("agent.llm.url", (self.url or "").strip())
        icp.set_str("agent.llm.key", (self.api_key or "").strip())
        icp.set_str("agent.llm.model", (self.model or "local-model").strip())
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"title": "已保存", "message": "AI 模型配置已保存", "type": "success"},
        }

    def action_test(self):
        self.action_save()
        url = (self.url or "").rstrip("/")
        if not url:
            self.status = "未填写 API 地址"
            return self._reopen()
        if url.endswith("/chat/completions"):
            base_url = url[: -len("/chat/completions")]
        elif url.endswith("/v1"):
            base_url = url
        else:
            base_url = url
        try:
            req = urllib.request.Request(
                base_url + "/models",
                headers={"Authorization": "Bearer %s" % (self.api_key or "")},
            )
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(req, timeout=20) as resp:
                body = resp.read().decode()[:800]
            self.status = "连接成功：" + body
        except Exception as exc:  # noqa: BLE001
            self.status = "连接失败：%s" % exc
        return self._reopen()

    def _reopen(self):
        return {
            "type": "ir.actions.act_window",
            "res_model": "agt.settings",
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

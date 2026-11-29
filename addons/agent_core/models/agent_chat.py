import json
import logging

from odoo import fields, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)


class AgtChatSession(models.Model):
    _name = "agt.chat.session"
    _table = "agt_chat_session"
    _description = "AI 会话"
    _order = "id desc"

    name = fields.Char(default="新会话")
    user_id = fields.Many2one("res.users", required=True, default=lambda self: self.env.user, index=True)
    message_ids = fields.One2many("agt.chat.message", "session_id", string="消息")


class AgtChatMessage(models.Model):
    _name = "agt.chat.message"
    _table = "agt_chat_message"
    _description = "AI 消息"
    _order = "id"

    session_id = fields.Many2one("agt.chat.session", required=True, ondelete="cascade", index=True)
    role = fields.Selection([("user", "用户"), ("assistant", "AI"), ("system", "系统")], required=True)
    content = fields.Text()
    pending_id = fields.Many2one("agt.pending.action", string="待确认操作")


class AgtPendingAction(models.Model):
    _name = "agt.pending.action"
    _table = "agt_pending_action"
    _description = "AI 待确认操作"
    _order = "id desc"

    session_id = fields.Many2one("agt.chat.session", required=True, ondelete="cascade", index=True)
    user_id = fields.Many2one("res.users", required=True, default=lambda self: self.env.user, index=True)
    summary = fields.Char(required=True)
    tool = fields.Selection(
        [
            ("search_read", "查询"),
            ("read", "读取"),
            ("create", "新建"),
            ("write", "修改"),
        ],
        required=True,
    )
    model_name = fields.Char(required=True)
    args_json = fields.Text(required=True)
    state = fields.Selection(
        [("pending", "待确认"), ("done", "已执行"), ("cancelled", "已取消"), ("failed", "失败")],
        default="pending",
        required=True,
    )
    result_json = fields.Text()

    def execute(self):
        self.ensure_one()
        if self.user_id != self.env.user:
            raise AccessError("只能执行自己的操作")
        if self.state != "pending":
            raise UserError("该操作已处理")
        try:
            model = self.env[self.model_name]
        except KeyError as exc:
            raise UserError("模型不存在：%s" % self.model_name) from exc
        op = {"search_read": "read", "read": "read", "create": "create", "write": "write"}[self.tool]
        if not model.has_access(op):
            raise AccessError("当前账号没有 %s 的 %s 权限" % (self.model_name, op))
        args = json.loads(self.args_json or "{}")
        if self.tool == "search_read":
            result = model.search_read(
                domain=args.get("domain") or [],
                fields=args.get("fields") or [],
                limit=args.get("limit") or 20,
            )
        elif self.tool == "read":
            result = model.browse(args.get("ids") or []).read(args.get("fields") or [])
        elif self.tool == "create":
            record = model.create(args.get("values") or {})
            result = {"id": record.id, "display_name": record.display_name}
        else:
            model.browse(args.get("ids") or []).write(args.get("values") or {})
            result = {"ok": True}
        self.write(
            {
                "state": "done",
                "result_json": json.dumps(result, ensure_ascii=False, default=str)[:60000],
            }
        )
        self.env["agt.action.log"].create(
            {
                "user_id": self.env.user.id,
                "model_name": self.model_name,
                "method": self.tool,
                "args_json": self.args_json,
                "result_json": self.result_json,
                "state": "done",
            }
        )
        return result

    def cancel(self):
        self.ensure_one()
        if self.user_id != self.env.user:
            raise AccessError("只能取消自己的操作")
        self.state = "cancelled"


class AgtActionLog(models.Model):
    _name = "agt.action.log"
    _table = "agt_action_log"
    _description = "AI 操作日志"
    _order = "id desc"

    user_id = fields.Many2one("res.users", required=True, index=True)
    model_name = fields.Char()
    method = fields.Char()
    args_json = fields.Text()
    result_json = fields.Text()
    state = fields.Char()

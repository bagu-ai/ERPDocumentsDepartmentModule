import uuid

from odoo import api, fields, models


class PlatEvent(models.Model):
    _name = "plat.event"
    _description = "事件 Outbox"
    _order = "id"

    event_id = fields.Char(default=lambda self: str(uuid.uuid4()), required=True, index=True)
    event_type = fields.Char(required=True, index=True)
    version = fields.Integer(default=1, required=True)
    occurred_at = fields.Datetime(default=fields.Datetime.now, required=True)
    producer = fields.Char(required=True)
    company_id = fields.Many2one("res.company")
    department_id = fields.Many2one("plat.department")
    actor_id = fields.Many2one("res.users")
    aggregate_model = fields.Char()
    aggregate_id = fields.Integer()
    payload = fields.Json()
    trace_id = fields.Char(index=True)
    idempotency_key = fields.Char(index=True)
    state = fields.Selection(
        [("pending", "待投递"), ("dispatched", "已投递"), ("failed", "失败")],
        default="pending",
        required=True,
        index=True,
    )
    attempts = fields.Integer(default=0)
    last_error = fields.Text()

    _idem_uniq = models.Constraint(
        "unique (event_type, idempotency_key)",
        "同一事件类型的幂等键不能重复",
    )

    @api.model
    def emit(
        self,
        event_type,
        payload=None,
        aggregate_model=None,
        aggregate_id=0,
        idempotency_key=None,
        version=1,
        producer=None,
        company_id=None,
        department_id=None,
        trace_id=None,
    ):
        event_id = str(uuid.uuid4())
        vals = {
            "event_id": event_id,
            "event_type": event_type,
            "version": version,
            "producer": producer or self._producer_name(),
            "company_id": company_id or self.env.company.id,
            "department_id": department_id
            or (self.env.user.department_id.id if self.env.user.department_id else False),
            "actor_id": self.env.uid,
            "aggregate_model": aggregate_model,
            "aggregate_id": aggregate_id or 0,
            "payload": payload or {},
            "trace_id": trace_id,
            "idempotency_key": idempotency_key or event_id,
        }
        return self.sudo().create(vals)

    @api.model
    def _producer_name(self):
        module = (self._context.get("module") or "").split(".")[0]
        return module or "unknown"

    @api.model
    def dispatch_pending(self, limit=200):
        events = self.sudo().search([("state", "=", "pending")], limit=limit, order="id")
        consumers = self.env["plat.event.consumer"].sudo().search([("active", "=", True)])
        logs = self.env["plat.event.log"].sudo()
        for event in events:
            matched = consumers.filtered(lambda c: c.event_type == event.event_type)
            failed = False
            for consumer in matched:
                done = logs.search_count(
                    [("event_id", "=", event.event_id), ("consumer_id", "=", consumer.id)]
                )
                if done:
                    continue
                try:
                    handler = getattr(self.env[consumer.model_name], consumer.method_name)
                    handler(event.payload or {})
                except Exception as exc:  # noqa: BLE001
                    failed = True
                    logs.create(
                        {
                            "event_id": event.event_id,
                            "consumer_id": consumer.id,
                            "state": "failed",
                            "error": str(exc)[:2000],
                        }
                    )
                else:
                    logs.create(
                        {
                            "event_id": event.event_id,
                            "consumer_id": consumer.id,
                            "state": "done",
                        }
                    )
            if failed:
                event.attempts += 1
                event.last_error = "dispatch failed, see plat.event.log"
                if event.attempts >= 5:
                    event.state = "failed"
            else:
                event.state = "dispatched"
        return True


class PlatEventConsumer(models.Model):
    _name = "plat.event.consumer"
    _description = "事件订阅"
    _order = "event_type"

    name = fields.Char(required=True)
    event_type = fields.Char(required=True, index=True)
    model_name = fields.Char(required=True)
    method_name = fields.Char(required=True)
    active = fields.Boolean(default=True)

    _uniq = models.Constraint(
        "unique (event_type, model_name, method_name)",
        "同一事件+处理方法的订阅不能重复",
    )


class PlatEventLog(models.Model):
    _name = "plat.event.log"
    _description = "事件消费日志"
    _order = "id desc"

    event_id = fields.Char(required=True, index=True)
    consumer_id = fields.Many2one("plat.event.consumer", required=True, ondelete="cascade")
    state = fields.Selection([("done", "完成"), ("failed", "失败")], required=True)
    error = fields.Text()

    _uniq = models.Constraint(
        "unique (event_id, consumer_id)",
        "同一事件+订阅只能有一条消费记录",
    )

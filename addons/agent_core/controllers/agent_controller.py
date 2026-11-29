import json
import logging
import re
import urllib.request

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

MODEL_HINTS = [
    ("批次", "qa.batch", "胶囊批次"),
    ("检验", "qa.test", "检验单"),
    ("香精", "qa.fla.material", "香精档案"),
    ("排产", "qa.cap.schedule", "生产排产"),
    ("留样", "qa.cap.retention", "留样台账"),
    ("标签", "qa.cap.label.issue", "标签领用"),
    ("规格", "qa.spec", "内控规格"),
    ("内控", "qa.spec", "内控规格"),
]
FIELDS = {
    "qa.batch": ["name", "capsule_code", "flavor_code", "production_date", "state", "qty"],
    "qa.test": ["name", "batch_id", "test_type", "result", "test_date"],
    "qa.fla.material": ["code", "name"],
    "qa.cap.schedule": ["workshop", "order_ref", "product_code", "flavor_code", "machine"],
    "qa.cap.retention": ["batch_id", "retention_date", "qty", "location"],
    "qa.cap.label.issue": ["batch_id", "label_type", "qty", "issue_date"],
    "qa.spec": ["customer_name", "diameter_text", "pressure_text", "ratio_text", "min_particles"],
}
CODE_FIELDS = {
    "qa.batch": ["capsule_code", "flavor_code", "name"],
    "qa.test": ["name"],
    "qa.fla.material": ["code", "name"],
    "qa.cap.schedule": ["product_code", "flavor_code", "order_ref"],
    "qa.cap.retention": ["batch_id"],
    "qa.cap.label.issue": ["batch_id"],
    "qa.spec": ["customer_name", "diameter_text"],
}

ALLOWED_MODELS = {
    "qa.batch": "胶囊批次（字段：name 批次号, capsule_code 胶囊编号, flavor_code 香精编号, production_date, state, qty）",
    "qa.test": "检验单（name, batch_id, test_type, result, test_date）",
    "qa.fla.material": "香精物料（code 香精编号, name）",
    "qa.cap.schedule": "生产排产（workshop, order_ref, product_code, flavor_code, machine）",
    "qa.cap.retention": "留样台账（batch_id, retention_date, qty, location）",
    "qa.cap.label.issue": "标签领用（batch_id, label_type, qty, issue_date）",
    "qa.spec": "内控规格（customer_name, diameter_text, pressure_text, ratio_text, min_particles）",
}

SYSTEM_PROMPT = (
    "你是 ERP 品管系统的 AI 助手。只能使用以下模型，禁止使用 stock、product 等其他模型：\n"
    + "\n".join("- %s：%s" % (name, desc) for name, desc in ALLOWED_MODELS.items())
    + "\n用户说“批次”时指 qa.batch；说“香精”时指 qa.fla.material。"
    "TB- 开头的编号是 capsule_code（如 TB-0001）；B/YYYY/xxxx 是批次号 name。"
    "你可以查询或修改数据，但工具调用会先显示给用户确认，确认后才执行。"
    "只使用 search_read/read/create/write 四个工具。"
)


class AgentController(http.Controller):
    def _session(self, session_id=None):
        Session = request.env["agt.chat.session"].sudo(False)
        if session_id:
            session = Session.browse(int(session_id)).exists()
            if session and session.user_id == request.env.user:
                return session
        return Session.create({"name": "AI 会话"})

    @http.route("/agent/ui", auth="user", type="http", csrf=False)
    def ui(self, **kwargs):
        return request.make_response(UI_HTML, headers=[("Content-Type", "text/html; charset=utf-8")])

    @http.route("/agent/chat/send", auth="user", type="http", csrf=False, methods=["POST"])
    def send(self, **kwargs):
        payload = json.loads(request.httprequest.data or b"{}")
        session = self._session(payload.get("session_id"))
        text = (payload.get("message") or "").strip()
        if not text:
            return request.make_json_response({"error": "空消息"})
        request.env["agt.chat.message"].create({"session_id": session.id, "role": "user", "content": text})
        try:
            reply, pending = self._reply(session, text)
        except Exception as exc:  # noqa: BLE001
            _logger.exception("agent chat failed")
            reply, pending = "AI 调用失败：%s" % exc, None
        request.env["agt.chat.message"].create(
            {"session_id": session.id, "role": "assistant", "content": reply, "pending_id": pending.id if pending else False}
        )
        return request.make_json_response(
            {
                "session_id": session.id,
                "reply": reply,
                "pending": self._pending_json(pending) if pending else None,
            }
        )

    @http.route("/agent/chat/confirm", auth="user", type="http", csrf=False, methods=["POST"])
    def confirm(self, **kwargs):
        payload = json.loads(request.httprequest.data or b"{}")
        action = request.env["agt.pending.action"].browse(int(payload.get("action_id") or 0)).exists()
        if not action or action.user_id != request.env.user:
            return request.make_json_response({"error": "操作不存在"})
        try:
            result = action.execute()
        except Exception as exc:  # noqa: BLE001
            return request.make_json_response({"error": str(exc)})
        request.env["agt.chat.message"].create(
            {
                "session_id": action.session_id.id,
                "role": "assistant",
                "content": "已执行：%s" % action.summary,
            }
        )
        return request.make_json_response({"ok": True, "result": result})

    @http.route("/agent/chat/cancel", auth="user", type="http", csrf=False, methods=["POST"])
    def cancel(self, **kwargs):
        payload = json.loads(request.httprequest.data or b"{}")
        action = request.env["agt.pending.action"].browse(int(payload.get("action_id") or 0)).exists()
        if action and action.user_id == request.env.user:
            action.cancel()
        return request.make_json_response({"ok": True})

    @http.route("/agent/chat/history", auth="user", type="http", csrf=False, methods=["POST"])
    def history(self, **kwargs):
        payload = json.loads(request.httprequest.data or b"{}")
        session = self._session(payload.get("session_id"))
        messages = [
            {"role": m.role, "content": m.content}
            for m in session.message_ids
        ]
        return request.make_json_response({"session_id": session.id, "messages": messages})

    def _pending_json(self, pending):
        return {
            "id": pending.id,
            "summary": pending.summary,
            "tool": pending.tool,
            "model": pending.model_name,
            "args": pending.args_json,
        }

    def _reply(self, session, text):
        url = request.env["ir.config_parameter"].sudo().get_str("agent.llm.url", "")
        if url:
            try:
                return self._llm_reply(session, text, url)
            except Exception as exc:  # noqa: BLE001
                _logger.warning("LLM failed, fallback: %s", exc)
        return self._fallback_reply(session, text)

    def _llm_reply(self, session, text, url):
        icp = request.env["ir.config_parameter"].sudo()
        key = icp.get_str("agent.llm.key", "")
        model = icp.get_str("agent.llm.model", "local-model")
        tools = [
            {
                "type": "function",
                "function": {
                    "name": "odoo_tool",
                    "description": "执行 Odoo 操作，需用户确认",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "tool": {"type": "string", "enum": ["search_read", "read", "create", "write"]},
                            "model": {"type": "string"},
                            "args": {"type": "object"},
                            "summary": {"type": "string"},
                        },
                        "required": ["tool", "model", "args", "summary"],
                    },
                },
            }
        ]
        body = json.dumps(
            {
                "model": model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": text},
                ],
                "tools": tools,
                "tool_choice": "auto",
            }
        ).encode()
        chat_url = url.rstrip("/")
        if not chat_url.endswith("/chat/completions"):
            chat_url += "/chat/completions"
        req = urllib.request.Request(
            chat_url,
            data=body,
            headers={"Content-Type": "application/json", "Authorization": "Bearer %s" % key},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=120) as resp:
            data = json.loads(resp.read().decode())
        message = (data.get("choices") or [{}])[0].get("message") or {}
        calls = message.get("tool_calls") or []
        if calls:
            fn = calls[0].get("function") or {}
            args = json.loads(fn.get("arguments") or "{}")
            if args.get("model") not in ALLOWED_MODELS:
                return self._fallback_reply(session, text)
            pending = request.env["agt.pending.action"].create(
                {
                    "session_id": session.id,
                    "summary": args.get("summary") or "执行操作",
                    "tool": args.get("tool") or "search_read",
                    "model_name": args.get("model"),
                    "args_json": json.dumps(args.get("args") or {}, ensure_ascii=False),
                }
            )
            return "已准备操作：%s，请确认。" % pending.summary, pending
        return message.get("content") or "（模型没有返回内容）", None

    def _fallback_reply(self, session, text):
        model_name, label = None, "数据"
        for hint, name, label_text in MODEL_HINTS:
            if hint in text:
                model_name, label = name, label_text
                break
        if not model_name and not re.search(r"[A-Z]{2,4}-[0-9A-Za-z-]+", text):
            return (
                "我是品管 AI 助手，可以帮你查批次、检验、香精、排产、留样、标签、内控规格。"
                "例如：查一下批次 TB-0001；或告诉我香精编号 SS-100886。",
                None,
            )
        if not model_name:
            model_name, label = "qa.batch", "胶囊批次"
        codes = re.findall(r"[A-Z]{2,4}-[0-9A-Za-z-]+", text)
        domain = []
        if codes:
            fields = CODE_FIELDS.get(model_name, ["name"])[:3]
            domain = ["|"] * (len(fields) - 1)
            for field in fields:
                domain.append((field, "ilike", codes[0]))
        pending = request.env["agt.pending.action"].create(
            {
                "session_id": session.id,
                "summary": "查询%s%s" % (label, ("：%s" % ", ".join(codes)) if codes else ""),
                "tool": "search_read",
                "model_name": model_name,
                "args_json": json.dumps(
                    {"domain": domain, "fields": FIELDS.get(model_name, []), "limit": 20}, ensure_ascii=False
                ),
            }
        )
        return "已准备查询%s，请确认后执行。" % label, pending


UI_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>AI 助手</title>
<style>
body{font-family:-apple-system,"PingFang SC",sans-serif;background:#f6f7fb;margin:0;padding:16px;color:#222}
#box{max-width:860px;margin:0 auto;background:#fff;border-radius:12px;box-shadow:0 2px 12px rgba(0,0,0,.06);overflow:hidden}
#head{padding:14px 18px;border-bottom:1px solid #eee;font-weight:600}
#log{padding:16px 18px;height:calc(100vh - 220px);overflow:auto}
.msg{margin:10px 0;display:flex}
.msg .b{padding:10px 14px;border-radius:10px;max-width:80%;white-space:pre-wrap;line-height:1.5}
.user{justify-content:flex-end}.user .b{background:#6c5ce7;color:#fff}
.assistant .b{background:#f1f2f6}
.pending{border:1px solid #ffd166;background:#fff9e6;border-radius:10px;padding:12px;margin:10px 0}
.pending button{margin-right:8px;padding:6px 14px;border:0;border-radius:6px;cursor:pointer}
.ok{background:#6c5ce7;color:#fff}.no{background:#eee}
#bar{display:flex;gap:8px;padding:12px 18px;border-top:1px solid #eee}
#input{flex:1;padding:10px 12px;border:1px solid #ddd;border-radius:8px;font-size:14px}
#send{padding:10px 18px;border:0;border-radius:8px;background:#6c5ce7;color:#fff;cursor:pointer}
</style></head>
<body><div id="box"><div id="head">AI 助手 · 以当前账号权限执行 · 操作需确认</div>
<div id="log"></div><div id="bar"><input id="input" placeholder="例如：查一下批次 TB-0001"/><button id="send">发送</button></div></div>
<script>
const log=document.getElementById('log');let sid=localStorage.getItem('agt_sid')||null;let pending=null;
function esc(s){return (s||'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
function add(role,content){const d=document.createElement('div');d.className='msg '+role;const b=document.createElement('div');b.className='b';b.textContent=content;d.appendChild(b);log.appendChild(d);log.scrollTop=log.scrollHeight}
function pendingUI(p){pending=p;const d=document.createElement('div');d.className='pending';d.innerHTML='<div><b>待确认操作</b>：'+esc(p.summary)+'</div><div style="font-size:12px;color:#666;margin:6px 0">'+esc(p.tool+' · '+p.model)+'</div><div><button class="ok">确认执行</button><button class="no">取消</button></div>';d.querySelector('.ok').onclick=()=>confirmAction(p.id);d.querySelector('.no').onclick=()=>cancelAction(p.id);log.appendChild(d);log.scrollTop=log.scrollHeight}
async function post(url,data){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});return r.json()}
async function send(){const input=document.getElementById('input');const t=input.value.trim();if(!t)return;input.value='';add('user',t);const r=await post('/agent/chat/send',{session_id:sid,message:t});sid=r.session_id;localStorage.setItem('agt_sid',sid);if(r.error){add('assistant','出错：'+r.error);return}add('assistant',r.reply);if(r.pending)pendingUI(r.pending)}
async function confirmAction(id){const r=await post('/agent/chat/confirm',{action_id:id});if(r.error){add('assistant','执行失败：'+r.error);return}add('assistant','执行结果：'+JSON.stringify(r.result,null,2).slice(0,2000))}
async function cancelAction(id){await post('/agent/chat/cancel',{action_id:id});add('assistant','已取消')}
document.getElementById('send').onclick=send;document.getElementById('input').addEventListener('keydown',e=>{if(e.key==='Enter')send()});
</script></body></html>"""

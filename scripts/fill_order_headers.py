import base64
import json
import re
import urllib.request

icp = env["ir.config_parameter"].sudo()
url = (icp.get_str("agent.vision.url", "") or icp.get_str("agent.llm.url", "")).rstrip("/")
key = icp.get_str("agent.vision.key", "") or icp.get_str("agent.llm.key", "")
model = icp.get_str("agent.vision.model", "") or icp.get_str("agent.llm.model", "local-model")
chat_url = url if url.endswith("/chat/completions") else url + "/chat/completions"
PROMPT = (
    "这是胶囊报检单据。识别：胶囊编号、名称、香精编号、生产日期、生产批号、"
    "排产计划内容/牌号中的粒径（范围如 3.4-3.6 原文放 diameter_text，中间值放 diameter）。"
    '只输出 JSON：{"code":"","name":"","flavor":"","prod_date":"","lot_no":"","diameter_text":"","diameter":0}。只输出 JSON。'
)

def ask(data):
    b64 = base64.b64encode(data).decode()
    payload = {"model": model, "messages": [{"role": "user", "content": [
        {"type": "text", "text": PROMPT},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
    ]}], "temperature": 0, "max_tokens": 2000, "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(chat_url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=120) as resp:
        data = json.loads(resp.read().decode())
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    content = msg.get("content") or msg.get("reasoning") or ""
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    m = re.search(r"\{.*\}", content, re.S)
    return json.loads(m.group(0)) if m else {}

Order = env["qa.capsule.order"]
orders = Order.search([("id", ">", 0)])
done = 0
for order in orders:
    if order.diameter:
        continue
    atts = env["ir.attachment"].search([
        ("res_model", "=", "qa.capsule.order"), ("res_id", "=", order.id)
    ], order="id", limit=3)
    for att in atts:
        try:
            parsed = ask(bytes(att.raw))
        except Exception as exc:
            print("ERR", order.capsule_code, exc, flush=True)
            continue
        vals = {}
        if parsed.get("diameter"):
            vals["diameter"] = float(parsed["diameter"])
        if parsed.get("diameter_text"):
            vals["diameter_range"] = parsed["diameter_text"]
        for src, dst in (("name", "capsule_name"), ("flavor", "flavor_code"), ("lot_no", "lot_no")):
            if parsed.get(src) and not order[dst] if dst in order._fields else False:
                pass
        if parsed.get("name") and not order.capsule_name:
            vals["capsule_name"] = parsed["name"]
        if parsed.get("flavor") and not order.flavor_code:
            vals["flavor_code"] = parsed["flavor"]
        if parsed.get("lot_no") and not order.lot_no:
            vals["lot_no"] = parsed["lot_no"]
        if vals:
            order.write(vals)
        if vals.get("diameter"):
            done += 1
            print("OK", order.capsule_code, vals.get("diameter"), vals.get("diameter_range", ""), flush=True)
            env.cr.commit()
            break
    env.cr.commit()
print("FILLED", done, flush=True)

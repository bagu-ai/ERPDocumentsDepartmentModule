import base64
import json
import os
import re
import urllib.request

icp = env["ir.config_parameter"].sudo()
url = icp.get_str("agent.vision.url", "") or icp.get_str("agent.llm.url", "")
key = icp.get_str("agent.vision.key", "") or icp.get_str("agent.llm.key", "")
model = icp.get_str("agent.vision.model", "") or icp.get_str("agent.llm.model", "local-model")
chat_url = url.rstrip("/") if url.rstrip("/").endswith("/chat/completions") else url.rstrip("/") + "/chat/completions"
assert url, "no vision url"

PROMPT = (
    "这是胶囊检测单据/小票。只输出 JSON："
    '{"code":"TB-60349-5","name":"Blueberry","flavor":"SS-101123-1","prod_date":"2026-11-04",'
    '"lot_no":"20261101","qty_kg":605,"rows":[[1,1.490,2.78,1.25,42.83]]}'
    "。code=胶囊编号；rows 列：No|压力kgf|直径mm|压陷mm|压比%。只输出 JSON。"
)

def recognize(data):
    b64 = base64.b64encode(data).decode()
    payload = {"model": model, "messages": [{"role": "user", "content": [
        {"type": "text", "text": PROMPT},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}},
    ]}], "temperature": 0, "max_tokens": 8000, "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(chat_url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=180) as resp:
        data = json.loads(resp.read().decode())
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    content = msg.get("content") or msg.get("reasoning") or ""
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    m = re.search(r"\{.*\}", content, re.S)
    return json.loads(m.group(0)) if m else {}

LIMIT = int(os.environ.get("LIMIT", "5"))
Att = env["ir.attachment"]
atts = Att.search([("res_model", "=", "qa.capsule.order"), ("capsule_image_state", "=", "new")], order="id", limit=LIMIT)
print("TOTAL_PENDING", Att.search_count([("res_model", "=", "qa.capsule.order"), ("capsule_image_state", "=", "new")]), flush=True)
done = skipped = failed = 0
for att in atts:
    try:
        data = bytes(att.raw)
        parsed = recognize(data)
        rows = [r for r in (parsed.get("rows") or []) if isinstance(r, (list, tuple)) and len(r) >= 3]
        if len(rows) < 5:
            att.write({"capsule_image_state": "skipped", "capsule_image_note": "未识别到检测表"})
            skipped += 1
            print("SKIP", att.id, len(data), flush=True)
            env.cr.commit()
            continue
        order = env["qa.capsule.order"].browse(att.res_id).exists()
        if not order:
            att.write({"capsule_image_state": "error", "capsule_image_note": "订单不存在"})
            failed += 1
            env.cr.commit()
            continue
        if order.state == "draft":
            order.action_confirm()
        if not order.batch_id:
            order.action_create_batch()
        batch = order.batch_id
        group_no = (max(batch.test_ids.mapped("group_no")) if batch.test_ids else 0) + 1
        test = env["qa.test"].create({"batch_id": batch.id, "order_id": order.id, "test_type": "physical", "group_no": group_no})
        test.write({"line_ids": [(0, 0, {
            "sequence": i,
            "pressure": float(r[1] or 0),
            "diameter": float(r[2] or 0),
            "indentation": float(r[3] or 0) if len(r) > 3 else 0,
            "ratio": float(r[4] or 0) if len(r) > 4 else 0,
        }) for i, r in enumerate(rows, 1)]})
        test.action_compute_judgement()
        jmap = {j.indicator: j for j in test.judgement_ids}
        vals = {}
        if "pressure" in jmap:
            j = jmap["pressure"]
            vals.update(
                {"pressure_mean": j.mean, "pressure_sd": j.sd, "pressure_cv": j.cv, "pressure_rate": j.pass_rate}
            )
        if "diameter" in jmap:
            j = jmap["diameter"]
            vals.update({"diameter_mean": j.mean, "diameter_sd": j.sd, "diameter_rate": j.pass_rate})
        if "ratio" in jmap:
            vals["ratio_mean"] = jmap["ratio"].mean
        if vals:
            order.write(vals)
        att.write({"capsule_image_state": "measurement", "capsule_image_note": "第%s组/%s行/%s" % (group_no, len(rows), test.result)})
        done += 1
        print("OK", att.id, order.capsule_code, group_no, len(rows), test.result, flush=True)
        env.cr.commit()
    except Exception as exc:
        env.cr.rollback()
        att.write({"capsule_image_state": "error", "capsule_image_note": str(exc)[:200]})
        env.cr.commit()
        failed += 1
        print("ERR", att.id, str(exc)[:200], flush=True)
print("RESULT", done, skipped, failed, flush=True)

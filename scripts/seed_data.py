# 用法：odoo-bin shell -d odoo_qa --addons-path=... < scripts/seed_data.py
dept = env["plat.department"].create({"name": "品管部", "code": "QA"})
product = env["product.product"].create({
    "name": "Demo Capsule",
    "type": "consu",
    "uom_id": env.ref("uom.product_uom_kgm").id,
})
batch = env["qa.batch"].create({
    "product_id": product.id,
    "lot_no": "LOT-DEMO-001",
    "production_date": "2026-11-25",
    "qty": 100.0,
    "origin": "seed script",
    "department_id": dept.id,
})
spec = env["qa.spec"].create({
    "product_id": product.id,
    "diameter": 2.85,
    "diameter_tol": 0.1,
    "diameter_pass_min": 95.0,
    "pressure_min": 1.4,
    "pressure_max": 1.8,
    "ratio_min": 40.0,
    "ratio_max": 50.0,
})
test = env["qa.test"].create({
    "batch_id": batch.id,
    "test_type": "physical",
    "instrument": "INSTR-01",
})
test.write({
    "line_ids": [
        (0, 0, {"sequence": i, "pressure": 1.5, "indentation": 1.3, "ratio": 45.0, "diameter": 2.85})
        for i in range(1, 51)
    ]
})
test.action_compute_judgement()
traces = env["plat.trace"].related_traces(batch)
print("BATCH", batch.name, "| TEST", test.name, "| RESULT", test.result)
print("TRACES", [(t.source_model, t.source_id, t.relation, t.target_model, t.target_id) for t in traces])
assert traces, "expected a trace link between batch and test"
env.cr.commit()
print("SEED OK")

# -*- coding: utf-8 -*-
"""通用序列化：核对结果、文档台账、核对小结、事实记录。"""
from .common import d, dt, m2o, null_reason_pair, s, selection


def ser_check(check):
    reason_code, reason_label = null_reason_pair(check)
    return {
        "id": check.id,
        "name": check.name,
        "object_kind": check.object_kind,
        "fact": m2o(check.fact_id),
        "measure_code": s(check.measure_code),
        "limit_min": check.limit_min,
        "limit_max": check.limit_max,
        "limit_text": s(check.limit_text),
        "measured_num": check.measured_num,
        "measured_text": s(check.measured_text),
        "unit": s(check.unit),
        "result": check.result,
        "result_label": selection(check, "result"),
        "null_reason": reason_code,
        "null_reason_label": reason_label,
        "reason": s(check.reason),
        "source_version": s(check.source_version),
        "limit_checksum": s(check.limit_checksum),
        "approval_state": check.approval_state,
        "approval_state_label": selection(check, "approval_state"),
        "checked_at": dt(check.checked_at),
    }


def ser_document(doc, with_checks=False):
    checks = doc.check_ids
    data = {
        "id": doc.id,
        "name": s(doc.name),
        "doc_type": doc.doc_type,
        "doc_type_label": selection(doc, "doc_type"),
        "variant": doc.variant,
        "variant_label": selection(doc, "variant"),
        "state": doc.state,
        "state_label": selection(doc, "state"),
        "revision": doc.revision,
        "product": m2o(doc.product_id),
        "batch": m2o(doc.batch_id),
        "entity_key": s(doc.entity_key),
        "template": m2o(doc.template_id),
        "issue_count": doc.issue_count,
        "first_issued_on": d(doc.first_issued_on),
        "issued_on": d(doc.issued_on),
        "expiry": d(doc.expiry),
        "signer_name": s(doc.signer_name),
        "signed_at": dt(doc.signed_at),
        "sign_note": s(doc.sign_note),
        "verify_state": doc.verify_state,
        "verify_state_label": selection(doc, "verify_state"),
        "supersedes": m2o(doc.supersedes_id),
        "check_total": len(checks),
        "check_fail": len(checks.filtered(lambda c: c.result == "fail")),
        "check_pending": len(checks.filtered(lambda c: c.result == "pending")),
        "note": s(doc.note),
        "updated": dt(doc.write_date),
    }
    if with_checks:
        data["checks"] = [ser_check(c) for c in checks]
    return data


def ser_summary(row):
    return {
        "document_id": row.document_id.id if row.document_id else None,
        "document_name": row.document_name,
        "product": m2o(row.product_id),
        "batch": m2o(row.batch_id),
        "variant": row.variant,
        "state": row.state,
        "total_count": row.total_count,
        "tested_count": row.tested_count,
        "pass_count": row.pass_count,
        "fail_count": row.fail_count,
        "pending_count": row.pending_count,
        "na_count": row.na_count,
        "pending_items": s(row.pending_items),
        "pending_reasons": s(row.pending_reasons),
        "summary_text": s(row.summary_text),
    }


def ser_fact(fact):
    reason_code, reason_label = null_reason_pair(fact)
    return {
        "id": fact.id,
        "fact_no": s(fact.fact_no),
        "source_fact_no": s(fact.source_fact_no),
        "entity_type": fact.entity_type,
        "entity_type_label": selection(fact, "entity_type"),
        "entity_key": s(fact.entity_key),
        "field_code": s(fact.field_code),
        "value_text": s(fact.value_text),
        "value_num": fact.value_num,
        "unit": s(fact.unit),
        "raw_text": s(fact.raw_text),
        "variant": fact.variant,
        "variant_label": selection(fact, "variant"),
        "null_reason": reason_code,
        "null_reason_label": reason_label,
        "state": fact.state,
        "state_label": selection(fact, "state"),
        "product": m2o(fact.product_id),
        "batch": m2o(fact.batch_id),
        "formula": m2o(fact.formula_id),
        "source": m2o(fact.source_id),
        "confirmed_by": m2o(fact.confirmed_by),
        "confirmed_at": dt(fact.confirmed_at),
        "note": s(fact.note),
    }

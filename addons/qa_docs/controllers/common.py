# -*- coding: utf-8 -*-
"""接口层基础设施：常量、统一响应、参数解析、附件字节读取。"""
import functools
import json
import logging

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request


_logger = logging.getLogger(__name__)

API = "/api/v1/docs"
PAGE_SIZE_MAX = 200


def _attachment_bytes(att):
    """ir.attachment 的二进制内容：raw 可能是文件对象，统一读成 bytes。"""
    if not att:
        return b""
    try:
        raw = att.raw
    except Exception:
        return b""
    # Odoo 20：raw 是 LocalBinaryFile（BinaryValue），内容在 .content 上
    content = getattr(raw, "content", None)
    if content is not None:
        return content
    if hasattr(raw, "read"):
        return raw.read()
    return raw or b""


def _binary_content_bytes(value):
    if not value:
        return b""
    content = getattr(value, "content", None)
    if content is not None:
        return content
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    import base64 as _b64
    return _b64.b64decode(value)


def _response(payload, status=200):
    return request.make_response(
        json.dumps(payload, ensure_ascii=False, default=str),
        headers=[("Content-Type", "application/json; charset=utf-8")],
        status=status,
    )


def ok(data=None, status=200):
    return _response({"ok": True, "data": data}, status)


def err(message, code="bad_request", status=400):
    return _response({"ok": False, "error": {"code": code, "message": message}}, status)


def api(func):
    """统一异常 → JSON；避免把 Odoo 的 HTML 错误页丢给前端。"""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        # 《系统技术架构-v1》§9.2：不能「知道 URL 就能进」。JSON 接口只对资料组开放。
        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            return err("这个接口只对资料组开放。", "forbidden", 403)
        try:
            return ok(func(*args, **kwargs))
        except AccessError as exc:
            # 权限错误一定要落日志：只回给前端一句话，事后查不出是哪个模型
            _logger.warning("AccessError in %s: %s", func.__name__, exc)
            return err(str(exc) or "无权访问该数据", "access_denied", 403)
        except ValidationError as exc:
            return err(str(exc), "validation_error", 422)
        except UserError as exc:
            return err(str(exc), "rejected", 422)
        except ValueError as exc:
            return err(str(exc), "invalid_argument", 400)

    return wrapper


def body():
    raw = request.httprequest.get_data(cache=False, as_text=True) or ""
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        raise UserError("请求体不是合法 JSON。")
    if not isinstance(data, dict):
        raise UserError("请求体必须是 JSON 对象。")
    return data


def arg_int(name, default=None, source=None):
    raw = (source or request.httprequest.args).get(name)
    if raw in (None, ""):
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise UserError("参数 %s 必须是整数。" % name)


def paging(size):
    page = max(1, arg_int("page", 1) or 1)
    limit = arg_int("page_size", size) or size
    limit = max(1, min(limit, PAGE_SIZE_MAX))
    return page, limit, (page - 1) * limit


def m2o(rec):
    if not rec:
        return None
    r = rec.sudo()
    return {"id": r.id, "name": r.display_name}


def dt(value):
    return fields.Datetime.to_string(value) if value else None


def d(value):
    return fields.Date.to_string(value) if value else None


def selection(record, field_name):
    """取 Selection 的中文标签。"""
    field = record._fields.get(field_name)
    if not field or not isinstance(field, fields.Selection):
        return None
    value = record[field_name]
    return dict(field.selection).get(value, value) if value else None


def s(value):
    """Char 字段为空时 ORM 返回 False；统一成 None，前端才能显示占位符。"""
    if value is False or value is None:
        return None
    return value


def null_reason_pair(record):
    """缺失原因：'none' 等于有值，按空返回，避免前端把 none 当文案显示。"""
    value = record.null_reason if "null_reason" in record._fields else None
    if not value or value == "none":
        return None, None
    return value, selection(record, "null_reason")


def _user_payload():
    user = request.env.user
    can_issue = user.has_group("qa_docs.group_docs_manager") or user.has_group("base.group_system")
    return {
        "uid": user.id,
        "name": user.name,
        "login": user.login,
        "is_docs_user": user.has_group("qa_docs.group_docs_user"),
        "can_issue": can_issue,
        "is_admin": user.has_group("base.group_system"),
        "company": m2o(user.company_id),
    }

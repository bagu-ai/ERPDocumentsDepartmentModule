# -*- coding: utf-8 -*-
"""平台内通用：图片/附件预览工具（供各业务模块复用，§9.3 组件归属 platform_core）。"""


def data_uri(b64_payload, mime="image/jpeg"):
    """把 Odoo 二进制字段的 base64 转成浏览器能直接显示的 data URI。"""
    if not b64_payload:
        return ""
    text = b64_payload.decode("ascii") if isinstance(b64_payload, bytes) else str(b64_payload)
    text = text.strip()
    if not text:
        return ""
    return "data:%s;base64,%s" % (mime, text.replace("\n", ""))

import re
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

PLACEHOLDER = "-"
SHANGHAI = ZoneInfo("Asia/Shanghai")
# 排待检口径（2026-11-28 签认）：上海时间 18:00 整仍归当天，超过 18:00 归次日
DUE_CUTOFF_HOUR = 18


def normalize_key(text):
    """名称/编号归一化键：去空白、去斜杠、全角转半角、转小写。仅用于检索，不当业务键。"""
    if not text:
        return ""
    value = str(text)
    value = value.translate(
        {0xFF01 + i: 0x21 + i for i in range(94)}  # 全角 ASCII → 半角
    )
    value = value.replace("／", "/").replace("－", "-").replace("　", " ")
    value = re.sub(r"[\s/\\]+", "", value)
    return value.lower()


def shanghai_local(dt):
    """Odoo 存的是 UTC 朴素时间；转成上海本地时间再取日期，避免跨日错一天。"""
    if not dt:
        return None
    if getattr(dt, "tzinfo", None) is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(SHANGHAI)


def shanghai_date(dt):
    local = shanghai_local(dt)
    return local.date() if local else False


def due_business_date(dt):
    """排待检业务日：18:00 整归当天，18:00:01 起归次日（上海时间）。"""
    local = shanghai_local(dt)
    if not local:
        return False
    day = local.date()
    after_cutoff = local.hour > DUE_CUTOFF_HOUR or (
        local.hour == DUE_CUTOFF_HOUR and (local.minute > 0 or local.second > 0)
    )
    if after_cutoff:
        day += timedelta(days=1)
    return day

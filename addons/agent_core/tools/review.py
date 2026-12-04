# -*- coding: utf-8 -*-
"""审核工作台通用能力（§9.3：agent_core 提供「原文 + 表单并排」的基础设施，
具体页面各业务模块自己挂）。"""


def review_blocks(images, values, title=""):
    """把「原图」和「印上去的值」组织成两块，前端/模板按块渲染。

    images: [(label, data_uri), ...]
    values: [(label, value, source), ...]
    """
    return {
        "title": title,
        "images": [{"label": label, "src": src} for label, src in images if src],
        "values": [{"label": label, "value": value or "", "source": source or ""} for label, value, source in values],
    }

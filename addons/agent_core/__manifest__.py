{
    "name": "Agent Core AI 助手",
    "version": "20.0.0.1.0",
    "category": "Productivity",
    "summary": "嵌入 ERP 的 AI 对话框：按当前账号权限执行，操作需确认",
    "author": "QA Team",
    "license": "LGPL-3",
    "depends": ["base", "web"],
    "data": [
        "security/ir.access.csv",
        "views/agent_settings_views.xml",
        "views/agent_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "agent_core/static/src/js/agent_chat.js",
            "agent_core/static/src/xml/agent_chat.xml",
        ],
    },
    "installable": True,
    "application": False,
}

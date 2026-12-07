{
    "name": "QA Docs 品管资料",
    "version": "20.0.1.201.0",
    "category": "Quality",
    "summary": "品管资料：素材→事实→规则→投影→文档，含判定与限值快照",
    "author": "QA Team",
    "license": "LGPL-3",
    "depends": ["qa_base"],
    "external_dependencies": {"python": ["docx"]},
    "data": [
        "security/groups.xml",
        "security/ir.access.csv",
        "data/qa_doc_field_data.xml",
        "data/qa_doc_pct_data.xml",
        "reports/qa_doc_reports.xml",
    "views/qa_doc_views.xml",
    "views/qa_doc_batch_native_views.xml",
        "views/product_views.xml",
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "qa_docs/static/src/css/status_colors.css",
            "qa_docs/static/src/js/search_bar_keep_query.js",
        ],
    },
    "installable": True,
    "application": False,
}
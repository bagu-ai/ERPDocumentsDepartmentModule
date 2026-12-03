{
    "name": "QA Docs 品管资料",
    "version": "20.0.1.6.0",
    "category": "Quality",
    "summary": "品管资料：素材→事实→规则→投影→文档，含判定与限值快照",
    "author": "QA Team",
    "license": "LGPL-3",
    "depends": ["qa_base"],
    "data": [
        "security/groups.xml",
        "security/ir.access.csv",
        "data/qa_doc_field_data.xml",
        "views/qa_doc_views.xml",
        "views/product_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
    "application": False,
}

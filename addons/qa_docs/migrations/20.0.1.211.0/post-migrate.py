# -*- coding: utf-8 -*-
"""211.0：客户专属版式入库。

211.0 起 CoA 不再按「第几行第几格」写死，而是认模板上的标签（标签驱动的
落格），所以韩国-友民那份 43 行的版式可以直接用；那份文件跟着模块走，
这里把它挂成 qa.doc.template（coa × 友民 × v1）并在已有库上补齐。
旧库（装过 210.0 及更早）跑这段就有一份可用的友民 CoA 版式，不用手工上传。
"""


def migrate(cr, version):
    if not version:
        return
    from odoo import SUPERUSER_ID, api

    env = api.Environment(cr, SUPERUSER_ID, {})
    env["qa.doc.template"]._qa_doc_seed_partner_templates()

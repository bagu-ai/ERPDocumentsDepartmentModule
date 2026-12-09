# -*- coding: utf-8 -*-
"""模块安装/升级时的收尾：把内置的客户专属版式挂成模板记录。

模板文件在 static/docx/partners/ 下，跟着代码走；数据库里那条
qa.doc.template（doc_type × partner_id × version）由这里补齐，
所以装完/升级完就能直接按客户的版式出 CoA，不用手工上传。
"""


def post_init_hook(env):
    env["qa.doc.template"]._qa_doc_seed_partner_templates()

"""20.0.1.210.0：把「客户路线改了」这件事补回已经开出来的作业单。

209.0 把韩国-友民的路线改成 5 份（不做 TDS），但这个改动只落在客户主数据上：
在那之前开出来的友民单子，第⑤步 TDS 还挂在「未开始」——路线是新的，步骤是旧的。

从 210.0 起，改路线（勾选 / 增删行）会自动刷这一家名下的作业单（见
models/qa_doc_route.py 的 create/write/unlink 与 res_partner._qa_doc_reapply_route）。
这里是一次性补课：给所有配过路线的客户各刷一遍，把历史单子的步骤对齐到当前路线。

幂等：_apply_route 只动两种状态——没勾的步骤标「不适用」，系统标过的「不适用」在重新
勾上时恢复成未开始；重复跑不会改第二次。已经做完（done）的步骤不动：改路线不该抹掉
已经做过的结论。无结构变更，回滚不需要做什么。
"""


def migrate(cr, version):
    if not version:
        return
    from odoo import SUPERUSER_ID, api

    env = api.Environment(cr, SUPERUSER_ID, {})
    if "qa.doc.route.line" not in env:
        return
    partners = env["qa.doc.route.line"].search([]).partner_id
    if partners:
        partners._qa_doc_reapply_route()

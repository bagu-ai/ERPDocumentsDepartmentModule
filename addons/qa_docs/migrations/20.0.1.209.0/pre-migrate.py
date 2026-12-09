"""20.0.1.209.0：韩国-友民 只出「客户版」，并且不做 TDS 表。

用户口径（2026-12-09）：「步骤基本相同，注意不分客户版和海关版，制作的所有按照客户版来就行，
另外不做 TDS 表」。种子数据（data/qa_doc_route_data.xml）已按这个口径改成 5 份，新库直接生效；
但种子是 noupdate="1"，升级不会覆盖老库里 207.0 种下的那 10 行（全勾），所以这里把不该出的关掉：

    pct_customs / msds_customs_ch / msds_customs_en / tds_customer / tds_customs → enabled = false

留下的 5 份：check / pct_customer / msds_customer_ch / msds_customer_en / coa。
TDS 两种都关掉 → 作业单第⑤步自动判为「不适用」（step_is_on 为假），按钮隐藏、生成被拦。

幂等：只改 enabled = true 的那几行；表不存在（新库首次安装）或找不到这家客户就直接跳过。
界面上后来手工改过的行也会被归到同一口径——这是刻意的（口径就是「友民只出客户版」）。

回滚：把下列 5 行重新勾上即可（客户表单 →「文档路线」页），无结构变更。
"""

DROPPED_KINDS = (
    "pct_customs",
    "msds_customs_ch",
    "msds_customs_en",
    "tds_customer",
    "tds_customs",
)


def _table_exists(cr, table):
    cr.execute(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_name = %s",
        (table,),
    )
    return bool(cr.fetchone())


def _partner_id(cr):
    """先按 xmlid 找（预置的那一条），找不到再按名字兜底。"""
    cr.execute(
        "SELECT res_id FROM ir_model_data "
        "WHERE module = 'qa_docs' AND name = 'partner_woomin' LIMIT 1"
    )
    row = cr.fetchone()
    if row and row[0]:
        return row[0]
    cr.execute("SELECT id FROM res_partner WHERE name = %s ORDER BY id LIMIT 1", ("韩国-友民",))
    row = cr.fetchone()
    return row[0] if row else None


def migrate(cr, version):
    if not version:
        return
    if not _table_exists(cr, "qa_doc_route_line"):
        return
    partner_id = _partner_id(cr)
    if not partner_id:
        return
    cr.execute(
        "UPDATE qa_doc_route_line SET enabled = false "
        "WHERE partner_id = %s AND kind = ANY(%s) AND enabled = true",
        (partner_id, list(DROPPED_KINDS)),
    )

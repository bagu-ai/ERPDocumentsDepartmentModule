r"""把已有作业单填过的「基础料（色素）」抬成产品默认值（一次性回填）。

背景：基础料原先只存在作业单上（qa.doc.base），产品没有默认值 —— 同一产品下一批
新建作业单时什么都没有，PCT 就照模板印上一批/别的产品的色素配比。加了产品默认值
（qa.doc.base.default）之后，这个脚本把历史作业单已经填过的那几行补成默认值，
以后新作业单就会自动带出来。

规则：
  · 只补「产品 + 口径还没有默认值」的，已有默认值不动（人可能已经改过）；
  · 作业单上那份保持原样（它是这一批的快照，改了默认值也不许回头改它）；
  · 跑完打印每个产品补了哪几版、几行、合计多少。

运行方式（Odoo shell）：
    exec(open(r'D:\odoo20\erp-qc\scripts\promote_base_to_default.py', encoding='utf-8').read())
"""


def log(msg):
    print("[base-default]", msg)


def run():
    Base = env["qa.doc.base"]
    Default = env["qa.doc.base.default"]
    works = Base.search([], order="id")
    made = 0
    for rec in works:
        if not rec.line_ids:
            continue
        if not rec.work_id.product_id:
            continue
        if Default.find_for(rec.work_id.product_id, rec.market):
            continue
        rows = [
            {"cn": line.name_cn, "en": line.name_en, "ratio": line.ratio, "cas_no": line.cas_no}
            for line in rec.line_ids.sorted(lambda r: (r.seq, r.id))
        ]
        default = Default.save_rows(
            rec.work_id.product_id, rec.market, rows, source=rec.source,
            note="回填：来自作业单 %s（%s）" % (rec.work_id.name or rec.work_id.id, rec.note or ""),
        )
        made += 1
        log("%s / %s：%d 行，合计 %g%%（来自作业单 %s）"
            % (rec.work_id.product_id.display_name, rec.market, default.line_count,
               default.total_ratio, rec.work_id.name or rec.work_id.id))
    env.cr.commit()
    log("完成：新增默认值 %d 份" % made)


run()

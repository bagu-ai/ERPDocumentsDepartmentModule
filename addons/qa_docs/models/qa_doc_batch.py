import base64
import os
import re

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..services import formula_sheet
from ..services.docx_writer import coa, naming

MARKET_LABEL_TDS = {"customer": "客户版", "customs": "海关版"}
SCOPES_MSDS = [("customer", "客户版"), ("customs", "海关版")]
LANGS_MSDS = [("ch", "中文"), ("en", "英文")]

# 五步作业序：与资料部现用「成分合规工作台」①→⑤ 一一对应，顺序即作业顺序，不含流程变体。
STEP_CODES = [
    ("check", "① 成分表与核对"),
    ("pct", "② PCT"),
    ("msds", "③ MSDS"),
    ("coa", "④ CoA"),
    ("tds", "⑤ TDS"),
]
STEP_STATES = [
    ("todo", "未开始"),
    ("running", "进行中"),
    ("done", "已完成"),
    ("rerun", "需重跑"),
    ("skip", "不适用"),
]


# 常见载体 / 色素的英文名与 CAS（色素表里常只有中文名，先按这张表兜底）
BASE_MATERIAL_REF = {
    "琼脂": ("Agar", "9002-18-0"),
    "洁冷胶": ("Gellan Gum", "71010-52-1"),
    "洁净胶": ("Gellan Gum", "71010-52-1"),
    "结冷胶": ("Gellan Gum", "71010-52-1"),
    "柠檬黄": ("Tartrazine", "1934-21-0"),
    "苋菜红": ("Amaranth", "915-67-3"),
    "亮蓝": ("Erioglaucine Disodium Salt", "3844-45-9"),
    "二氧化硅": ("Silicon Dioxide", "7631-86-9"),
    "日落黄": ("Sunset Yellow FCF", "2783-94-0"),
    "诱惑红": ("Allura Red AC", "25956-17-6"),
    "胭脂红": ("Ponceau 4R", "2611-82-7"),
    "山梨糖醇": ("Sorbitol", "50-70-4"),
    "甘油": ("Glycerol", "56-81-5"),
    "水": ("Water", "7732-18-5"),
}


def _binary_content(value):
    """Odoo 20 的 Binary 字段读出来是 BinaryValue；这里也兼容裸 bytes / base64 串。"""
    if not value:
        return b""
    content = getattr(value, "content", None)
    if content is not None:
        return content
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    return base64.b64decode(value)


class QaDocBatch(models.Model):
    """批次作业单：一个生产批次走一遍资料部五步作业。

    qa.batch 是批次事实源（qa_base），这里只挂作业过程：产品标识、五步状态、产物文件。
    结论与产物都留痕，改上游后下游标「需重跑」而不是删记录。
    """

    _name = "qa.doc.batch"
    _description = "批次作业单"
    _order = "id desc"

    name = fields.Char(compute="_compute_name", store=True, index=True)
    # 绑批次时把名字存一份：作废释放批次以后，列表里还能看到原来那张单叫什么
    title = fields.Char(copy=False, help="单据名快照（作废后保留原“批次 / 批号”）")
    # 空着 = 刚建好、还没认领批次的草稿单：第①步把成分表拖进来时自动建/挂批次
    batch_id = fields.Many2one(
        "qa.batch", string="生产批次", ondelete="cascade", index=True
    )
    product_id = fields.Many2one(
        related="batch_id.product_id", string="产品", store=True, index=True
    )
    lot_no = fields.Char(related="batch_id.lot_no", string="批号", store=True, index=True)
    prod_date = fields.Date(related="batch_id.production_date", string="生产日期", store=True)
    # 这一批货发给谁：PCT / TDS / MSDS / CoA 都按它挑模板、按它裁产物（路线）
    # 挂上批次时默认继承批次的客户，之后各自独立：一张单可以先选客户再拖记录表建批次，
    # 也给「同一批分给两家」留下余地（批次上再改客户不会反过来改已建的单）
    customer_id = fields.Many2one(
        "res.partner", string="客户/发货商", index=True,
        help="决定这一批出哪几份（客户的文档路线）、每份用谁的版式；空=全量 + 通用/内置版式",
    )
    # 第②步「产品标识」四项：商品名走产品/编号，香型、粒径、单粒重是这一批的参数
    trade_name = fields.Char(string="商品名或俗名", help="默认用产品编号；要手改就填这里，PCT 表 0 / MSDS 第 1 部分取它")
    flavor_name = fields.Char(string="香型", help="填「Cherry香」这种写法，PCT/TDS 抬头取它")
    flavor_code = fields.Char(string="香精编号", index=True)
    particle_size = fields.Char(string="粒径", help="带单位，如 3.50mm")
    unit_weight = fields.Char(string="单粒重", help="如 21.00±1.50mg")
    # 两套固定规格：选一个就把粒径和单粒重一起填好（也允许手改）
    spec_preset = fields.Selection(
        [("3.50", "3.50mm / 21.00±1.50mg"),
         ("3.00", "3.00mm / 13.50±1.50mg")],
        string="规格（选一套自动填）",
    )

    @api.onchange("particle_size")
    def _onchange_particle_size(self):
        """手填的粒径若正好是固定规格，下拉跟着选中，避免两边打架。"""
        size = (self.particle_size or "").replace(" ", "").lower()
        if size.startswith(("3.50", "3.5")):
            self.spec_preset = "3.50"
        elif size.startswith(("3.00", "3.0")):
            self.spec_preset = "3.00"

    @api.onchange("spec_preset")
    def _onchange_spec_preset(self):
        """选了固定规格，粒径和单粒重一起带出来。"""
        presets = {
            "3.50": ("3.50mm", "21.00±1.50mg"),
            "3.00": ("3.00mm", "13.50±1.50mg"),
        }
        if self.spec_preset in presets:
            size, weight = presets[self.spec_preset]
            self.particle_size = size
            self.unit_weight = weight
    formula_customer_id = fields.Many2one("qa.doc.formula", string="客户版配方")
    formula_customs_id = fields.Many2one("qa.doc.formula", string="海关版配方")
    state = fields.Selection(
        [("draft", "草稿"), ("running", "进行中"), ("done", "已完成"), ("void", "已作废")],
        default="draft",
        required=True,
        index=True,
    )
    operator_id = fields.Many2one(
        "res.users", string="作业人", default=lambda self: self.env.user, index=True
    )
    step_ids = fields.One2many("qa.doc.batch.step", "work_id", string="作业步骤")
    base_ids = fields.One2many("qa.doc.base", "work_id", string="基础料（色素）")
    # ---- 表头按钮变色用（完成一步变绿） ---------------------------------- #
    step_docs_done = fields.Boolean(compute="_compute_step_done", store=False)
    step_base_done = fields.Boolean(compute="_compute_step_done", store=False)
    step_screen_done = fields.Boolean(compute="_compute_step_done", store=False)
    step_pct_done = fields.Boolean(compute="_compute_step_done", store=False)
    step_msds_done = fields.Boolean(compute="_compute_step_done", store=False)
    step_tds_done = fields.Boolean(compute="_compute_step_done", store=False)
    step_msds_page_done = fields.Boolean(compute="_compute_step_done", store=False)

    # ---- 客户/发货商的文档路线（出哪几份） -------------------------------- #
    route_text = fields.Char(string="客户路线", compute="_compute_route",
                             help="这一家出哪几份：客户上配了路线就按路线，没配就是全量")
    step_check_on = fields.Boolean(compute="_compute_route", store=False)
    step_pct_on = fields.Boolean(compute="_compute_route", store=False)
    step_msds_on = fields.Boolean(compute="_compute_route", store=False)
    step_coa_on = fields.Boolean(compute="_compute_route", store=False)
    step_tds_on = fields.Boolean(compute="_compute_route", store=False)

    def _route_kinds(self):
        """这一张单要出哪几份：有客户按客户的路线，没客户按全量。"""
        self.ensure_one()
        if self.customer_id:
            return self.customer_id._qa_doc_route_kinds()
        from .qa_doc_route import ALL_KINDS

        return set(ALL_KINDS)

    def _route_allows(self, kind):
        """这一份要不要出。"""
        self.ensure_one()
        return kind in self._route_kinds()

    def _route_markets(self, prefix):
        """按路线过滤「客户版 / 海关版」：prefix 为 pct / tds。"""
        self.ensure_one()
        kinds = self._route_kinds()
        return [m for m in ("customer", "customs") if "%s_%s" % (prefix, m) in kinds]

    def _route_msds_pairs(self):
        """按路线过滤 MSDS 的 (客户版/海关版, 中/英) 组合。"""
        self.ensure_one()
        kinds = self._route_kinds()
        return [
            (scope, lang)
            for scope in ("customer", "customs")
            for lang in ("ch", "en")
            if "msds_%s_%s" % (scope, lang) in kinds
        ]

    @api.depends("customer_id")
    def _compute_route(self):
        from .qa_doc_route import ALL_KINDS, KIND_LABELS, step_is_on

        for rec in self:
            kinds = rec._route_kinds() if rec.customer_id else set(ALL_KINDS)
            if not rec.customer_id:
                rec.route_text = "全量 %d 份（未选客户）" % len(ALL_KINDS)
            else:
                picked = [KIND_LABELS[k] for k in ALL_KINDS if k in kinds]
                rec.route_text = (
                    "%s：%s" % (rec.customer_id.display_name, "、".join(picked))
                    if picked else "%s：一份都不出" % rec.customer_id.display_name
                )
            for code in ("check", "pct", "msds", "coa", "tds"):
                setattr(rec, "step_%s_on" % code, step_is_on(code, kinds))

    def _apply_route(self):
        """把路线落到步骤上：不出的步骤标「不适用」，改回来时恢复成未开始。"""
        from .qa_doc_route import ROUTE_SKIP_PREFIX, step_is_on

        for rec in self:
            if not rec.step_ids:
                continue
            kinds = rec._route_kinds()
            who = rec.customer_id.display_name or "未选客户"
            for step in rec.step_ids:
                want = step_is_on(step.code, kinds)
                marked = (step.conclusion or "").startswith(ROUTE_SKIP_PREFIX)
                if want and step.state == "skip" and marked:
                    step.write({"state": "todo", "conclusion": False})
                elif not want and step.state in ("todo", "running"):
                    step.write({
                        "state": "skip",
                        "conclusion": "%s（%s）" % (ROUTE_SKIP_PREFIX, who),
                    })

    def _require_route_step(self, code):
        """这一步在不在这家的路线里；不在就拦下来，别让人以为系统坏了。"""
        self.ensure_one()
        from .qa_doc_route import KIND_LABELS, kinds_of_step, step_is_on

        if step_is_on(code, self._route_kinds()):
            return True
        wanted = "、".join(KIND_LABELS[k] for k in kinds_of_step(code))
        raise UserError(
            "「%s」的文档路线里没有这一步（这一步产出：%s）。\n\n"
            "确实要出就给这家勾上：资料模块 →「客户/发货商」→ 打开这一家 → 文档路线。"
            % (self.customer_id.display_name or "未选客户", wanted)
        )

    def action_open_customer_route(self):
        """作业单上「看 / 改这一家的文档路线」：直接跳到这一家的客户表单（文档路线页）。"""
        self.ensure_one()
        if not self.customer_id:
            raise UserError("这张单还没选客户 / 发货商。先在上面选一家，再改它的路线。")
        return {
            "type": "ir.actions.act_window",
            "res_model": "res.partner",
            "res_id": self.customer_id.id,
            "view_mode": "form",
            "target": "current",
            "name": "%s · 文档路线" % (self.customer_id.display_name or ""),
        }

    @api.onchange("batch_id")
    def _onchange_batch_id_customer(self):
        """新挂上批次时，客户默认跟批次走（已经选过客户就不覆盖）。"""
        if self.batch_id and not self.customer_id:
            self.customer_id = self.batch_id.customer_id

    @api.depends("batch_id", "coa_ids", "base_ids.line_ids", "screen_ids.market",
                 "pct_ids.market", "msds_ids", "tds_ids.market",
                 "msds_density", "msds_solubility", "msds_appearance", "msds_ph",
                 "msds_cap_mg", "msds_maker", "msds_date", "customer_id")
    def _compute_step_done(self):
        for rec in self:
            # 「做完」按这一家实际要的份数算：只要客户版的客户，出一份就算这一步做完了
            pct_markets = rec._route_markets("pct")
            tds_markets = rec._route_markets("tds")
            msds_pairs = rec._route_msds_pairs()
            rec.step_docs_done = bool(rec.batch_id) and bool(rec.coa_ids)
            rec.step_base_done = bool(rec.base_ids.filtered(lambda b: b.line_ids))
            rec.step_screen_done = len(rec.screen_ids.mapped("market")) >= 2
            rec.step_pct_done = bool(pct_markets) and set(pct_markets) <= set(
                rec.pct_ids.mapped("market"))
            rec.step_msds_done = bool(msds_pairs) and len(rec.msds_ids) >= len(msds_pairs)
            rec.step_tds_done = bool(tds_markets) and set(tds_markets) <= set(
                rec.tds_ids.mapped("market"))
            rec.step_msds_page_done = bool(
                rec.msds_density or rec.msds_solubility or rec.msds_appearance
                or rec.msds_ph or rec.msds_cap_mg or rec.msds_maker or rec.msds_date
            )
    formula_candidates = fields.Json(string="成分表候选块")
    # ---- 就地上传（不依赖弹窗向导） ---------------------------------------- #
    import_file = fields.Binary(string="成分表（xlsx）", attachment=True)
    import_filename = fields.Char()
    import_lot = fields.Char(string="导入时填的批号")
    import_date = fields.Date(string="导入时填的生产日期")
    lab_upload = fields.Binary(string="图一：胶囊检测记录表", attachment=True)
    ident_upload = fields.Binary(string="图二：标识管理记录表", attachment=True)
    # 用 Odoo 自带的附件控件（many2many_binary）实现拖拽上传，不自己写 JS
    import_attachment_ids = fields.Many2many("ir.attachment", "qa_doc_batch_import_att_rel",
                                              "work_id", "attachment_id", string="成分表附件")
    lab_attachment_ids = fields.Many2many("ir.attachment", "qa_doc_batch_lab_att_rel",
                                          "work_id", "attachment_id", string="图一附件")
    ident_attachment_ids = fields.Many2many("ir.attachment", "qa_doc_batch_ident_att_rel",
                                            "work_id", "attachment_id", string="图二附件")
    screen_ids = fields.One2many("qa.doc.screen", "work_id", string="成分核对记录")
    pct_ids = fields.One2many("qa.doc.pct", "work_id", string="产品成分分析表")
    tds_ids = fields.One2many("qa.doc.tds", "work_id", string="技术数据表")
    coa_ids = fields.One2many("qa.doc.coa", "work_id", string="分析证书")
    msds_ids = fields.One2many("qa.doc.msds", "work_id", string="安全技术说明书")
    # 第 9 部分「理化特性」那几个数：工作台是页面上手填的，这里跟着作业单存
    msds_density = fields.Char(string="密度（g/cm3）")
    msds_solubility = fields.Char(string="溶解度（g/100gH2O）")
    msds_cap_mg = fields.Char(string="单粒胶囊重")
    msds_appearance = fields.Char(string="外观")
    msds_ph = fields.Char(string="pH值")
    msds_maker = fields.Char(string="制表人")
    msds_date = fields.Date(string="MSDS 制表日期", help="第 16 部分印的那个日期；空着就印今天")
    artifact_ids = fields.One2many("qa.doc.batch.artifact", "work_id", string="产物文件")
    intake_ids = fields.One2many("qa.doc.intake", "work_id", string="导入资料")
    step_done_count = fields.Integer(compute="_compute_progress")
    step_total = fields.Integer(compute="_compute_progress")
    artifact_count = fields.Integer(compute="_compute_progress")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    note = fields.Text()

    _uniq = models.Constraint("unique (batch_id)", "同一生产批次只开一张作业单")

    @api.depends("batch_id.name", "lot_no", "title")
    def _compute_name(self):
        for rec in self:
            if rec.title:
                rec.name = rec.title
            elif not rec.batch_id:
                rec.name = "未命名作业单 #%s" % (rec.id or "")
            else:
                # 录入员没有 qa.batch 的读权：读批次名走 sudo（只是给作业单起名）
                rec.name = "%s / %s" % (rec.batch_id.sudo().name or "?", rec.lot_no or "-")

    def _batch_title(self):
        self.ensure_one()
        if not self.batch_id:
            return False
        return "%s / %s" % (self.batch_id.sudo().name or "?", self.lot_no or "-")

    def write(self, vals):
        res = super().write(vals)
        # 第一次挂上批次（或换了批次）时把名字快照下来，作废后还能认得出是哪张单
        if "batch_id" in vals:
            for rec in self:
                if rec.batch_id:
                    title = rec._batch_title()
                    if title:
                        rec.title = title
        # 换客户 / 换批次都会换「这一家出哪几份」，步骤要跟着重新标
        if {"customer_id", "batch_id"} & set(vals):
            self._apply_route()
        return res

    @api.depends("step_ids.state", "artifact_ids")
    def _compute_progress(self):
        for rec in self:
            rec.step_total = len(rec.step_ids)
            rec.step_done_count = len(rec.step_ids.filtered(lambda r: r.state in ("done", "skip")))
            rec.artifact_count = len(rec.artifact_ids)

    @api.model_create_multi
    def create(self, vals_list):
        works = super().create(vals_list)
        for work in works:
            if not work.step_ids:
                self.env["qa.doc.batch.step"].create(
                    [
                        {"work_id": work.id, "code": code, "seq": seq}
                        for seq, (code, _label) in enumerate(STEP_CODES, start=1)
                    ]
                )
        for work in works:
            # 新产品有默认基础料（色素）就带出来，省得每批重填、也免得忘填照模板印错配比
            self.env["qa.doc.base.default"].snapshot_to_work(work)
            # 绑着批次的单，把「批次 / 批号」快照下来，作废释放批次后还能认出是哪张单
            if work.batch_id and not work.title:
                title = work._batch_title()
                if title:
                    work.title = title
            # 单子上的客户没填就跟批次走（207.0 起客户是普通字段，不会自动同步）
            if not work.customer_id and work.batch_id.customer_id:
                work.customer_id = work.batch_id.customer_id
            # 按这家的文档路线把「不出的步骤」先标成不适用
            work._apply_route()
            work._sync_state()
        return works

    # ---- 事实（追溯用） -------------------------------------------------- #
    def _write_fact(self, field_code, value, unit="", raw="", variant="none"):
        """把一个印在文件上的值落成一条事实（旧值作废、版本 +1），台账里可追。"""
        self.ensure_one()
        text = "" if value is None else str(value).strip()
        if not text:
            return None
        Fact = self.env["qa.doc.fact"].sudo()
        # 用作业单编号做实体键：同一个批号可能开过两张单（如 B/2026/0002 与 B/2026/0007
        # 都是 261126-001），按批号当键会把两张单的事实混在一起
        entity_key = (self.name or "").strip() or (self.lot_no or "").strip() or str(self.id)
        # 两个唯一索引都要避开：key_uniq（entity_key）与 dim_uniq（product+batch+field+variant），
        # 所以同批同字段的旧行（不管实体键写成什么）全都作废掉
        same_field = [("field_code", "=", field_code), ("variant", "=", variant),
                      ("state", "!=", "void")]
        if self.batch_id:
            # 维度唯一键 (product, batch, field, variant) 不区分 entity_type：
            # 旧 pilot 的 test/document 类事实也占这个键，所以按 batch 全类型清掉
            old = Fact.search([("batch_id", "=", self.batch_id.id)] + same_field)
        else:
            old = Fact.search([("entity_type", "=", "batch"),
                               ("entity_key", "=", entity_key)] + same_field)
        revision = max(old.mapped("revision") or [0]) + 1
        if old:
            old.write({"state": "void"})
            # 唯一索引只排除 state=void：先把作废落库再插新值，否则同一事务里会撞维度唯一键
            self.env.flush_all()
        return Fact.create({
            "entity_type": "batch", "entity_key": entity_key,
            "product_id": self.product_id.id or False,
            "batch_id": self.batch_id.id if self.batch_id else False,
            "field_code": field_code, "value_text": text, "raw_text": raw or "",
            "unit": unit, "variant": variant, "state": "confirmed",
            "confirmed_by": self.env.uid, "confirmed_at": fields.Datetime.now(),
            "revision": revision,
        })

    def _write_facts(self, pairs):
        for code, value, unit, raw, variant in pairs:
            try:
                self._write_fact(code, value, unit=unit, raw=raw, variant=variant)
            except Exception:  # noqa: BLE001
                # 事实只是追溯，不许因为它把出文件的流程搞挂
                continue

    def _fact_doc_status(self, field_code, file_name, variant="none"):
        self._write_fact(field_code, "已生成 " + (file_name or ""), variant=variant)

    # ---- 作废 ------------------------------------------------------------ #
    # ---- 原生视图（Odoo 表单按钮）用的动作 --------------------------------- #
    @api.model
    def action_new_work_wizard(self):
        """「新建作业单」：先弹客户 / 发货商选择，不同客户出不同表单（207.0）。"""
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.doc.new.work.wizard",
            "view_mode": "form",
            "target": "new",
            "name": "新建作业单：先选客户 / 发货商",
            "context": {"default_qa_doc_is_shipper": True},
        }

    @api.model
    def action_new_blank(self):
        """「新建作业单」：直接建一张空白单并打开表单。"""
        work = self.create({})
        return {
            "type": "ir.actions.act_window", "res_model": self._name,
            "res_id": work.id, "view_mode": "form", "target": "current",
            "name": "作业单",
        }

    def action_formula_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.doc.formula.import.wizard",
            "view_mode": "form", "target": "new",
            "context": {"default_work_id": self.id},
            "name": "导入成分表",
        }

    def action_save_params(self):
        """把「资料参数」存下来（编号/商品名/粒径/单粒重）。"""
        self.ensure_one()
        self.write({
            "trade_name": self.trade_name,
            "flavor_code": self.flavor_code,
            "flavor_name": self.flavor_name,
            "particle_size": self.particle_size,
            "unit_weight": self.unit_weight,
        })
        return True

    def action_screen(self):
        """① 成分核对：客户版 + 海关版各跑一次（禁用清单逐行比）。"""
        self.ensure_one()
        self._require_route_step("check")
        formulas = self._ensure_formulas()
        if not any(f and f.ingredient_ids for f in (formulas or {}).values()):
            raise UserError("还没有成分表：先用「① 拖拽导入成分表」把配方表导入（导入即保存）。")
        if not (self.flavor_code or self.product_id or self.trade_name):
            raise UserError("先填「香精编号」（或商品名）并点「保存资料参数」，再做成分核对。")
        Screen = self.env["qa.doc.screen"]
        for market in ("customer", "customs"):
            Screen.run_for_work(self, market)
        self._apply_screen_conclusion()
        return self.action_open_screens()

    def action_open_picker(self):
        """① 核对跑通后：一个小窗口，选「核对明细」或「产物文件」。"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "查看 · %s" % (self.name or ""),
            "res_model": "qa.docs.picker",
            "view_mode": "form",
            "target": "new",
            "context": {"default_work_id": self.id},
        }

    def action_open_screens(self):
        """打开这张单的成分核对明细（客户版 / 海关版）。"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "成分核对 · %s" % (self.name or ""),
            "res_model": "qa.doc.screen",
            "view_mode": "list,form",
            "domain": [("work_id", "=", self.id)],
            "context": {"default_work_id": self.id},
            "target": "current",
        }

    def action_import_inline(self):
        """导入成分表：优先用附件控件里拖进来的那个 xlsx，其次用二进制字段。"""
        self.ensure_one()
        self.ensure_one()
        data, name = self._pick_upload("import_attachment_ids", "import_file", "import_filename")
        if not data:
            raise UserError("先在「① 导入成分表」里拖入/选择一份 xlsx。")
        import os as _os
        import tempfile as _tmp

        suffix = _os.path.splitext(name or "")[1] or ".xlsx"
        fd, path = _tmp.mkstemp(suffix=suffix)
        _os.close(fd)
        try:
            with open(path, "wb") as fh:
                fh.write(data)
            self.import_formula_sheet(
                path, apply=True, file_name=name,
                lot_no=self.import_lot or None,
                production_date=str(self.import_date) if self.import_date else None,
            )
            self.write({"import_file": False})
        finally:
            try:
                _os.remove(path)
            except OSError:
                pass
        return True

    def _pick_upload(self, attachment_field, binary_field, name_field=None):
        """取上传内容：附件控件优先，其次二进制字段；返回 (bytes, 文件名)。"""
        self.ensure_one()
        attachment = self[attachment_field][:1] if attachment_field else None
        if attachment:
            return attachment.raw or b"", attachment.name or ""
        value = self[binary_field] if binary_field else False
        if not value:
            return b"", ""
        name = (self[name_field] if name_field else "") or ""
        return _binary_content(value), name

    def action_coa_inline(self):
        """表单里传两张记录表后点「出 CoA」：附件控件优先，其次二进制字段。"""
        self.ensure_one()
        lab_data, lab_name = self._pick_upload("lab_attachment_ids", "lab_upload")
        ident_data, ident_name = self._pick_upload("ident_attachment_ids", "ident_upload")
        if not (lab_data and ident_data):
            raise UserError("两张记录表都要上传（图一 + 图二）。")
        import os as _os
        import tempfile as _tmp

        tmpdir = _tmp.mkdtemp(prefix="qa_doc_coa_inline_")
        paths = []
        try:
            lab_path = _os.path.join(tmpdir, "lab.jpg")
            ident_path = _os.path.join(tmpdir, "ident.jpg")
            for path, data in ((lab_path, lab_data), (ident_path, ident_data)):
                with open(path, "wb") as fh:
                    fh.write(data)
                paths.append(path)
            self.env["qa.doc.coa"].run_for_work(self, lab_path, ident_path,
                                                lab_name=lab_name or "lab.jpg",
                                                ident_name=ident_name or "ident.jpg")
        finally:
            for path in paths:
                try:
                    _os.remove(path)
                except OSError:
                    pass
        return True

    def action_choose_docs(self):
        """「成分表 / 记录表」入口页（两个上传动作收在一个按钮里）。"""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/choose/%d/docs" % self.id, "target": "self"}

    def action_choose_base(self):
        """「色素成分」入口页（识图 / 手填 / 补英文名 收在一个按钮里）。"""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/base/page/%d" % self.id, "target": "self"}

    def action_upload_formula_page(self):
        """打开独立的拖拽上传页（成分表）。"""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/upload/batch/%d?kind=formula" % self.id,
                "target": "self"}

    def action_open_coa(self):
        """查看 / 审核这张单已经生成的 CoA（两张记录表一传就自动生成）。"""
        self.ensure_one()
        coa = self.env["qa.doc.coa"].search([("work_id", "=", self.id)], limit=1)
        if not coa:
            raise UserError("还没有 CoA：先点「① 拖两张记录表」，两张图传完就会自动出。")
        return {
            "type": "ir.actions.act_window",
            "name": "CoA · %s" % (self.name or ""),
            "res_model": "qa.doc.coa",
            "res_id": coa.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_upload_coa_page(self):
        """打开独立的拖拽上传页（两张记录表）。"""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/upload/batch/%d?kind=coa" % self.id,
                "target": "self"}

    def action_print_pdf(self):
        """打印作业单（QWeb → LibreOffice 转 PDF；本机没有 wkhtmltopdf）。"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": "/qa/docs/print/batch/%d" % self.id,
            "target": "self",
        }

    def action_open_artifacts(self, step_code=None):
        """打开这张单的产物文件（可按步骤过滤），每行有「查看」「下载」。"""
        self.ensure_one()
        domain = [("work_id", "=", self.id)]
        step_names = {"check": "核对表", "pct": "PCT", "msds": "MSDS", "coa": "CoA", "tds": "TDS"}
        name = "产物文件 · %s" % (self.name or "")
        if step_code:
            domain.append(("step_code", "=", step_code))
            name = "%s · %s" % (name, step_names.get(step_code, step_code))
        return {
            "type": "ir.actions.act_window",
            "name": name,
            "res_model": "qa.doc.batch.artifact",
            "view_mode": "list",
            "domain": domain,
            "context": {"default_work_id": self.id},
            "target": "current",
        }

    def _base_name_lookup(self):
        """中文名 → (英文名, CAS)：先查库里任何已填过的色素行（越用越全），再看这张单的成分表。"""
        self.ensure_one()
        out = {}
        # 1) 库内已有基础料行（别人填过的照抄，最常见的就是琼脂/洁冷胶/色素这几个）
        Line = self.env["qa.doc.base.line"].sudo()
        for line in Line.search([("name_en", "!=", False), ("cas_no", "!=", False)], limit=500):
            key = (line.name_cn or "").strip()
            if key and key not in out:
                out[key] = (line.name_en or "", line.cas_no or "")
        # 2) 这张单的成分表原料行（香精部分）
        formulas = self._ensure_formulas()
        for formula in (formulas or {}).values():
            for ing in formula.ingredient_ids:
                key = (ing.material_name_cn or "").strip()
                if key and key not in out:
                    out[key] = (ing.material_name_en or "", ing.cas_no or "")
        for name, pair in BASE_MATERIAL_REF.items():
            out.setdefault(name, pair)
        return out

    def action_enrich_base(self):
        """给基础料补英文名 / CAS（按成分表同名原料 + 许可添加剂名录）。"""
        self.ensure_one()
        lookup = self._base_name_lookup()
        Additive = self.env["qa.doc.additive"].sudo()
        Base = self.env["qa.doc.base"]
        filled = 0
        for market in ("customer", "customs"):
            base = Base.find_for(self, market)
            for line in base.line_ids:
                vals = {}
                hit = lookup.get((line.name_cn or "").strip())
                if hit:
                    if not line.name_en and hit[0]:
                        vals["name_en"] = hit[0]
                    if not line.cas_no and hit[1]:
                        vals["cas_no"] = hit[1]
                if not (vals.get("name_en") and vals.get("cas_no")):
                    cas, basis, rec = Additive.cas_for(line.name_cn or "", line.name_en or "")
                    if rec:
                        if "name_en" not in vals and not line.name_en and rec.name_en:
                            vals["name_en"] = rec.name_en
                        if "cas_no" not in vals and not line.cas_no and cas:
                            vals["cas_no"] = cas
                if vals:
                    line.write(vals)
                    filled += len(vals)
        if not filled:
            raise UserError("没有可补的：英文名和 CAS 都齐了，或成分表/名录里查不到同名原料。")
        return self.action_prepare_base()

    def _base_ocr_python(self, base_ocr):
        """外部 OCR 解释器：系统参数 qa_docs.ocr_python；没配就找一个装了 rapidocr 的。"""
        ICP = self.env["ir.config_parameter"].sudo()
        try:
            param = (ICP.get_str("qa_docs.ocr_python") or "").strip()
        except Exception:                                        # noqa: BLE001
            param = ""
        if param:
            return param
        import sys as _sys

        candidates = [_sys.executable]
        for root in (r"D:\python", os.path.expanduser("~")):
            if not os.path.isdir(root):
                continue
            for name in sorted(os.listdir(root), reverse=True):
                exe = os.path.join(root, name, "python.exe")
                if os.path.exists(exe):
                    candidates.append(exe)
        found = base_ocr.pick_interpreter(candidates)
        if found:
            try:
                ICP.set_str("qa_docs.ocr_python", found)
            except Exception:                                    # noqa: BLE001
                pass
            return found
        return _sys.executable

    def import_base_file(self, path, market="customer", apply=True):
        """识图/表 → 色素成分行：图片走 OCR，xlsx 走表格解析；整版替换这一市场的基础料。"""
        self.ensure_one()
        from ..services import base_ocr

        name = (path or "").lower()
        if name.endswith((".xlsx", ".xlsm", ".xls")):
            rows, note = base_ocr.parse_base_sheet(path)
        else:
            interpreter = self._base_ocr_python(base_ocr)
            data = base_ocr.read_base_any(path, interpreter)
            rows = [r for r in (data.get("rows") or []) if (r.get("sec") or "") in ("", "客户", "海关", None)]
            if not rows:
                rows = data.get("rows") or []
            note = data.get("note") or ""
        clean = []
        for r in rows:
            cn = (r.get("cn") or "").strip()
            pct = r.get("pct")
            try:
                ratio = float(str(pct).replace("%", "").strip())
            except (TypeError, ValueError):
                continue
            if not cn:
                continue
            clean.append({"cn": cn, "en": (r.get("en") or "").strip(),
                          "pct": ratio, "cas": (r.get("cas") or "").strip()})
        if not clean:
            raise UserError("没认出成分行：%s" % (note or "换一张更清楚的图试试"))
        # 英文名 / CAS 先照这张单成分表里同名的原料补；补不到的再查许可添加剂名录
        lookup = self._base_name_lookup()
        Additive = self.env["qa.doc.additive"].sudo()
        for c in clean:
            if c["en"] and c["cas"]:
                continue
            hit = lookup.get((c["cn"] or "").strip())
            if hit:
                c["en"] = c["en"] or hit[0]
                c["cas"] = c["cas"] or hit[1]
            if not (c["en"] and c["cas"]):
                cas, basis, rec = Additive.cas_for(c["cn"], c["en"])
                if rec:
                    c["en"] = c["en"] or (rec.name_en or "")
                    c["cas"] = c["cas"] or (cas or "")
        if apply:
            Base = self.env["qa.doc.base"]
            Base.save_rows(self, market, [
                {"cn": c["cn"], "en": c["en"], "cas": c["cas"], "pct": c["pct"]}
                for c in clean
            ], source="ocr", note=note[:120])
        return {"rows": len(clean), "note": note, "market": market,
                "lines": clean}

    def action_base_upload_page(self):
        """打开「色素成分」拖拽/粘贴识图页。"""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/upload/batch/%d?kind=base" % self.id,
                "target": "self"}

    def action_prepare_base(self):
        """「填写色素成分」：确保客户版/海关版各有一条基础料记录，然后打开编辑页。"""
        self.ensure_one()
        Base = self.env["qa.doc.base"]
        for market in ("customer", "customs"):
            if not Base.find_for(self, market):
                Base.create({"work_id": self.id, "market": market, "source": "manual"})
        return {
            "type": "ir.actions.act_window",
            "name": "色素成分（基础料）· %s" % (self.name or ""),
            "res_model": "qa.doc.base",
            "view_mode": "list,form",
            "domain": [("work_id", "=", self.id)],
            "context": {"default_work_id": self.id},
            "target": "current",
        }

    def action_pct(self):
        self.ensure_one()
        self._require_route_step("pct")
        markets = self._route_markets("pct")
        Base = self.env["qa.doc.base"]
        missing = [
            label
            for market, label in (("customer", "客户版"), ("customs", "海关版"))
            if market in markets and not Base.find_for(self, market).line_ids
        ]
        if missing:
            raise UserError(
                "先把色素成分填了，再出 PCT：缺 %s 的基础料。\n\n"
                "点「填写色素成分（基础料）」→ 在那条记录里逐行填 主要成分 / 英文名 / CAS / 浓度%。"
                % "、".join(missing)
            )
        Pct = self.env["qa.doc.pct"]
        for market in markets:
            Pct.run_for_work(self, market)
        return self.action_open_artifacts("pct")

    def action_fill_msds_section9(self):
        """MSDS 第9部分：从 CoA、资料参数、上一张同产品的单子带出来（能带多少带多少）。"""
        self.ensure_one()
        vals = {}
        coa = self.env["qa.doc.coa"].search([("work_id", "=", self.id)], limit=1)

        def coa_val(key):
            """CoA 的字段都在 values(JSON) / 可编辑明细行里，没有独立列。"""
            if not coa:
                return ""
            got = ""
            if isinstance(coa.values, dict):
                got = (coa.values.get(key) or "").strip()
            if not got:
                line = coa.value_ids.filtered(lambda r: r.key == key)[:1]
                got = (line.value or "").strip() if line else ""
            return got

        if coa:
            appearance = coa_val("appearance")
            if appearance and not self.msds_appearance:
                vals["msds_appearance"] = appearance
            weight = coa_val("weight_result")
            if weight and not self.msds_cap_mg:
                m = re.search(r"\d+(?:\.\d+)?", weight)
                if m:
                    vals["msds_cap_mg"] = m.group(0)
        if not self.msds_cap_mg and self.unit_weight:
            m = re.search(r"\d+(?:\.\d+)?", str(self.unit_weight))
            if m:
                vals["msds_cap_mg"] = m.group(0)
        # 密度 / 溶解度 / pH：这三项是产品的固有值，照上一张同产品的单子抄
        if self.product_id and not all(
            (self.msds_density, self.msds_solubility, self.msds_ph)
        ):
            prev = self.search([
                ("product_id", "=", self.product_id.id),
                ("id", "!=", self.id),
                ("msds_density", "!=", False),
            ], order="id desc", limit=1)
            if prev:
                for fld in ("msds_density", "msds_solubility", "msds_ph", "msds_appearance"):
                    if not self[fld] and prev[fld]:
                        vals[fld] = prev[fld]
        if not self.msds_maker:
            lister = ""
            if coa and isinstance(coa.values, dict):
                lister = (coa.values.get("lister") or "").strip()
            vals["msds_maker"] = lister or self.env.user.name
        if not self.msds_date:
            vals["msds_date"] = fields.Date.today()
        if vals:
            self.write(vals)
        missing = [label for fld, label in (
            ("msds_density", "密度"), ("msds_solubility", "溶解度"),
            ("msds_appearance", "外观"), ("msds_ph", "pH"),
            ("msds_cap_mg", "单粒胶囊重"),
        ) if not self[fld]]
        if missing:
            raise UserError(
                "第9部分还差：%s。\n\n"
                "这些指标记录表/CoA 上不一定有，请在「MSDS 第9部分参数」里手填；"
                "填过一次后，同产品的下一张单会自动带出来。"
                % "、".join(missing)
            )
        return True

    def action_msds_page(self):
        """打开 MSDS 第9部分填写页（带一排输入框的独立网页）。"""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/msds/section9/%d" % self.id,
                "target": "self"}

    def action_msds(self):
        self.ensure_one()
        self._require_route_step("msds")
        try:
            self.action_fill_msds_section9()
        except UserError:
            # 缺项不拦着出 MSDS：文档里留空，页面上再提示
            pass
        self.env["qa.doc.msds"].run_for_work(self)
        return self.action_open_artifacts("msds")

    def action_coa_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "qa.doc.coa.wizard",
            "view_mode": "form", "target": "new",
            "context": {"default_work_id": self.id},
            "name": "从两张记录表出 CoA",
        }

    def action_tds(self):
        self.ensure_one()
        self._require_route_step("tds")
        coa = self.env["qa.doc.coa"].search([("work_id", "=", self.id)], limit=1)
        if not coa or not coa.file_path or not os.path.exists(coa.file_path):
            raise UserError("先在第④步出 CoA（或上传一份），再出 TDS。")
        self.env["qa.doc.tds"].run_for_work(self, coa.file_path, coa.file_name)
        return self.action_open_artifacts("tds")

    def action_clear_intakes(self):
        """清空这张作业单的导入资料（主管/管理员）。"""
        self.ensure_one()
        user = self.env.user
        if not (user.has_group("qa_docs.group_docs_manager") or user.has_group("base.group_system")):
            raise UserError("只有资料组·主管能清空导入资料。")
        n = self.env["qa.doc.intake"].clear_for_work(self)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"title": "已清空", "message": "删除了 %d 条导入资料" % n,
                       "type": "success", "sticky": False},
        }

    def void_now(self):
        """作废这张单：状态置「已作废」，并把批次让出来（同批次要能重新开单）。"""
        self.ensure_one()
        if self.state == "void":
            return {"state": self.state}
        batch = self.batch_id.sudo()
        self.write({
            "state": "void",
            "active": False,
            "note": ((self.note or "") + "\n[作废] 原批次：%s / %s" % (
                batch.name if batch else "-", batch.lot_no if batch else "-")).strip(),
            "batch_id": False,
        })
        self.step_ids.write({"state": "todo", "updated_at": fields.Datetime.now()})
        return {"state": self.state}

    # ---- 定论 ------------------------------------------------------------ #
    def conclude(self):
        """定论：五步全部完成（或跳过）之后才允许收口。

        用户的说法：「一整套流程走完，才能定论」——所以这里不是按钮装饰：
        先查有没有没做完的步骤，有就报出哪几步，一步不替人跳过。
        """
        self.ensure_one()
        todo = self.step_ids.filtered(lambda r: r.state not in ("done", "skip"))
        if todo:
            raise UserError(
                "还有 %d 步没做完，不能定论：%s\n\n"
                "把这几步做完（或明确「跳过」）再定论。"
                % (len(todo), "、".join(dict(STEP_CODES).get(r.code, r.code)
                                        for r in todo.sorted(lambda x: x.seq)))
            )
        self._sync_state()
        return {"state": self.state, "steps": len(self.step_ids),
                "artifacts": len(self.artifact_ids)}

    # ---- 还没开单的批次 -------------------------------------------------- #
    @api.model
    def pending_batches(self):
        """还没开作业单的胶囊批次（批次由上游建，资料部认领即可，不再手打一遍）。"""
        Batch = self.env["qa.batch"]
        taken = self.search([]).mapped("batch_id").ids
        domain = [("batch_type", "=", "capsule")]
        if taken:
            domain.append(("id", "not in", taken))
        return Batch.search(domain, order="production_date desc, id desc")

    # ---- 产品：操作人员自己填 -------------------------------------------- #
    @api.model
    def resolve_product(self, text):
        """把操作人员手填的「编号 品名」认成产品；没有就建一个。返回 (产品, 是否新建)。

        为什么不让人只能从下拉里选：产品主数据是共享层，资料部只管填单子；
        下拉里没有的产品（新香型、客户专供）必须能照实填。但同时**不要因为多打一个空格
        就建出一个重复产品**——先按编号找、再按品名找，都没有才建。
        """
        raw = " ".join(str(text or "").split()).strip()
        if not raw:
            raise UserError("请填产品（编号 + 品名，如 HU-72261-2 芳香胶囊（Apple））。")
        Product = self.env["product.product"]
        # 第一段像编号（字母数字带连字符）就当编号，剩下的是品名
        code, name = "", raw
        first, _, rest = raw.partition(" ")
        if first and rest and re.match(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$", first):
            # 「HU-72164-2 芳香胶囊（Apple）」：编号 + 品名
            code, name = first, rest.strip()
        elif re.match(r"^[A-Za-z]{1,4}-\d", raw) and " " not in raw:
            # 只填一串编号（如 HU-72260-2B）：资料部的口径里这串就是产品名
            code, name = raw, raw
        if code:
            hit = Product.search([("default_code", "=ilike", code)], limit=1)
            if hit:
                return hit, False
        hit = Product.search([("name", "=ilike", name)], limit=1)
        if hit:
            return hit, False
        if name == raw and code:
            hit = Product.search([("name", "=ilike", raw)], limit=1)
            if hit:
                return hit, False
        product = Product.create({"name": name or raw, "default_code": code or False})
        return product, True

    # ---- 成分表导入 ------------------------------------------------------ #
    def _draft_choice(self, book):
        """草稿单：从成分表认出「这是哪个产品的哪套配方」（只读，不落库）。

        表里只有一套配方就自动认；整本配方目录（几百套）就按作业单上填的香精编号过滤；
        过滤后还是多套 → 停下来让人填香精编号，认错了整张单都是别人的数据。
        """
        blocks = book["blocks"]
        # 作业单上填了香精编号就只在这些块里认（成分表常常是整本配方目录）
        flavor = naming.code_of(self.flavor_code) or (self.flavor_code or "")
        narrowed = False
        if flavor:
            matched = [b for b in blocks
                       if naming.same_code(b.get("code") or "", flavor)]
            if not matched:
                # 用户填的可能是产品编号（HU-72260-2），表里香精编号是 SS-102398-5：
                # 按产品基础编号再筛一次，别因为编号不同就判"认不出"
                base = naming.base_code(flavor)
                if base:
                    matched = [b for b in blocks
                               if naming.base_code(b.get("product") or "") == base]
            if matched:
                blocks = matched
                narrowed = True
        groups = {}
        for block in blocks:
            key = (block.get("product_raw") or "", block.get("code") or "")
            groups[key] = groups.get(key, 0) + 1
        if not groups:
            raise UserError("成分表里一块配方都没读出来，认不出这是哪个产品。")
        if len(groups) > 1:
            # 全量候选留给调用方（网页上可搜索/点选），报错里只列前 8 条
            self.formula_candidates = [
                {"product": prod or "", "code": code or "", "rows": n}
                for (prod, code), n in groups.items()
            ]
            lines = "\n".join("· %s → %s（%d 行）" % (prod or "（无编号）", code or "（无编号）", n)
                               for (prod, code), n in list(groups.items())[:8])
            # 报错要把「为什么没认出」说准：没填编号 / 编号对多块 / 编号根本不在表里
            if not flavor:
                head = "这张单还没有香精编号，成分表里有 %d 套配方，认不准用哪一套：" % len(groups)
            elif narrowed:
                head = ("香精编号「%s」在成分表里对上 %d 套配方（产品不同），认不准用哪一套："
                        % (flavor, len(groups)))
            else:
                head = ("成分表里没有「%s」这个香精编号或产品，里面有 %d 套配方，认不准用哪一套："
                        % (flavor, len(groups)))
            raise UserError(
                "%s\n\n%s\n\n"
                "在网页上点一套就继续（同一份文件，不用重拖）；也可以把香精编号填对、"
                "或换成只有一套配方的成分表再导入。" % (head, lines)
            )
        (product_raw, flavor_code), _n = next(iter(groups.items()))
        return {"product_raw": product_raw, "flavor_code": flavor_code}

    def _fill_spec_defaults(self):
        """香型没填就按产品名推（Apricot胶囊 → Apricot 香）；粒径/单粒重没填就沿用同一产品上一张单。

        这几项不影响"是不是同一批货"，但 PCT / MSDS / CoA / TDS 都要；
        全让人手打太费事，能推的先推，推不准的再改。
        """
        self.ensure_one()
        upd = {}
        if self.batch_id and not (self.flavor_name or "").strip():
            name = (self.product_id.name or "").strip()
            base = re.sub(r"^\[[^\]]*\]\s*", "", name)
            # 「芳香胶囊（Apple）」这种：香型是括号里那个词；没有括号才剥后缀
            m = re.search(r"[（(]([^）)]+)[）)]", base)
            if m:
                base = m.group(1).strip()
            else:
                base = re.sub(r"(胶囊|香精|粉末|颗粒)$", "", base).strip()
            if base:
                upd["flavor_name"] = base + " 香"
        if self.product_id:
            prev = self.search(
                [("product_id", "=", self.product_id.id), ("id", "!=", self.id)],
                order="id desc", limit=1,
            )
            if prev:
                if not (self.particle_size or "").strip() and prev.particle_size:
                    upd["particle_size"] = prev.particle_size
                if not (self.unit_weight or "").strip() and prev.unit_weight:
                    upd["unit_weight"] = prev.unit_weight
        if upd:
            self.write(upd)
        self._apply_default_base()
        return upd

    def _apply_default_base(self):
        """产品有默认基础料（色素）就带出来：省得每批重填，也不至于忘填写错配比。"""
        self.ensure_one()
        if not self.product_id:
            return
        Base = self.env["qa.doc.base"]
        Default = self.env["qa.doc.base.default"]
        for market in ("customer", "customs"):
            if Base.find_for(self, market).line_ids:
                continue
            tpl = Default.find_for(self.product_id, market)
            if not tpl or not tpl.line_ids:
                continue
            Base.create({
                "work_id": self.id, "market": market, "source": "default",
                "note": "新建时从产品默认基础料带出",
                "line_ids": [(0, 0, {
                    "seq": l.seq, "name_cn": l.name_cn, "name_en": l.name_en,
                    "cas_no": l.cas_no, "ratio": l.ratio,
                }) for l in tpl.line_ids.sorted(lambda r: (r.seq, r.id))],
            })

    def _bind_draft_batch(self, choice, lot_no=None, production_date=None):
        """真落库时才建批次并挂上（预览不会走到这里）。"""
        # 产品/批次是系统按成分表自动补的主数据：资料部录入员没有 product/qa.batch 的建权，
        # 这里用 sudo 建（不给用户开产品/生产批次的写权限，也不让他们手建）
        sudo = self.sudo()
        product, _created = sudo.resolve_product(
            choice.get("product_raw") or choice.get("flavor_code") or ""
        )
        Batch = sudo.env["qa.batch"]
        batch = Batch.find_batch("capsule", product.id, lot_no, production_date)
        if batch:
            # 这个生产批次已经有作业单了：不能再挂第二张（qa_doc_batch 上 batch_id 唯一）
            other_work = self.sudo().search([("batch_id", "=", batch.id)], limit=1)
            if other_work:
                raise UserError(
                    "这一批已经开过单了：%s（批次 %s · 批号 %s）。\n\n"
                    "同一生产批次只能有一张作业单；要重做请把那张作废，或核对是不是拿错了记录表。"
                    % (other_work.name, batch.name, batch.lot_no or "-")
                )
        if not batch:
            batch = Batch.create({
                "batch_type": "capsule",
                "product_id": product.id,
                "lot_no": (lot_no or "").strip() or "-",
                "production_date": production_date or fields.Date.today(),
                "state": "running",
            })
        self.write({"batch_id": batch.id,
                    "flavor_code": choice.get("flavor_code") or self.flavor_code})
        self._fill_spec_defaults()
        return batch

    def _pick_blocks(self, book, product_code, flavor_code, force_product, force_code, notes):
        """按「产品编号 + 香精编号」挑出要导入的块（规则见 import_formula_sheet）。

        返回 (picked, code_is_product)：picked 是命中的块列表，code_is_product 表示
        用户填的「香精编号」其实是产品编号（后面要把表里的编号写回作业单）。
        """
        code_is_product = False
        def same(a, b):
            """两个编号算不算同一套（只放宽「同一串多了个后缀」，如 HU-72165-2B）。"""
            a = (a or "").strip()
            b = (b or "").strip()
            return bool(a) and bool(b) and naming.same_code(a, b)

        base_product = naming.base_code(product_code)

        def product_match(block_product):
            """成分表那格是「编号+英文品名」整串（HU-72164-2Apple胶囊）。

            按**基础编号**认：HU-72260-2B 与 HU-72260-2 是同一产品不同批（成分一样），
            成分表里只有 HU-72260-2 那一串，所以尾部 A/B/C/D 要削掉再比。
            """
            if not product_code:
                return False
            block_code = naming.base_code(block_product or "")
            if block_code and base_product:
                return block_code == base_product
            return bool(re.match(re.escape(product_code) + r"(?![0-9])", block_product or ""))

        if force_product or force_code:
            if force_product and self.batch_id and self.product_id:
                want = naming.base_code(naming.code_of(force_product) or force_product)
                have = naming.base_code(self.product_id.default_code or "")
                if want and have and want != have:
                    raise UserError(
                        "这张单的产品是「%s」，您选的是「%s」那一块——不是同一个产品。\n\n"
                        "要开另一个产品的单，请回批次页点「新建作业单」。"
                        % (self.product_id.display_name or self.product_id.default_code,
                           force_product)
                    )
            picked = [
                b for b in book["blocks"]
                if (not force_product or (b.get("product_raw") or "") == force_product)
                and (not force_code or (b.get("code") or "") == force_code)
            ]
            if not picked:
                raise UserError(
                    "成分表里找不到这一块（%s / %s）——文件是不是换了？重新拖一次再选。"
                    % (force_product or "任意", force_code or "任意")
                )
        else:
            # 用户可能在「香精编号」格里填的其实是产品编号（HU-72260-2 这种）：
            # 只要它去掉尾缀等于本单产品基础编号，就按产品挑块，不拿它当香精编号去较真
            code_is_product = bool(
                base_product and naming.base_code(flavor_code) == base_product
            )
            if code_is_product:
                picked = [b for b in book["blocks"] if product_match(b["product"])]
                if picked:
                    notes.append(
                        "「%s」按产品编号认（不是香精编号）；配方块里的香精编号是「%s」"
                        % (flavor_code, picked[0].get("code") or "（空）")
                    )
            else:
                picked = [
                    b for b in book["blocks"] if product_match(b["product"]) and same(b["code"], flavor_code)
                ]
        if not picked:
            picked = [b for b in book["blocks"] if same(b["code"], flavor_code)]
            if picked:
                notes.append(
                    "成分表里没有「%s」这个产品的块，按香精编号「%s」挑到了 %d 块"
                    % (product_code or "（空）", flavor_code, len(picked))
                )
        if not picked:
            same_product = [b for b in book["blocks"] if product_match(b["product"])]
            # 产品认出来了就先收下：成分表的「香精编号」以表里那格为准（后面会写回作业单），
            # 不收的话用户会遇到"产品明明对、就是卡编号"的死胡同
            codes = sorted({b["code"] for b in same_product if b.get("code")})
            if same_product and len(codes) <= 1:
                picked = same_product
                notes.append(
                    "按产品认出 %d 块配方；香精编号取成分表里的「%s」（作业单上原来的「%s」会被覆盖）"
                    % (len(same_product), codes[0] if codes else "（空）", flavor_code or "（空）")
                )
            elif same_product:
                raise UserError(
                    "成分表里这个产品（%s）有 %d 块配方，香精编号有 %d 种，没法判断用哪块：\n\n%s\n\n"
                    "请把作业单上的香精编号改成其中一种再导入。"
                    % (
                        product_code or "（空）",
                        len(same_product),
                        len(codes),
                        "\n".join(
                            "· %s → %s（%d 行）"
                            % (b["product_raw"] or "（无编号）", b["flavor_raw"], b["count"])
                            for b in same_product[:8]
                        ),
                    )
                )
            file_codes = sorted({b.get("code") for b in book["blocks"] if b.get("code")})
            raise UserError(
                "成分表里找不到「%s」的配方块。\n\n"
                "作业单上的香精编号：%s\n成分表里的香精编号：%s\n"
                "文件里一共 %d 块，前几块是：%s"
                % (
                    product_code or "（空）",
                    flavor_code or "（空）",
                    "、".join(file_codes) or "（空）",
                    len(book["blocks"]),
                    "、".join(b["product_raw"] or b["flavor_raw"] for b in book["blocks"][:5]),
                )
            )
        return picked, code_is_product

    def import_formula_sheet(self, path, apply=False, file_name=None,
                             lot_no=None, production_date=None,
                             force_product=None, force_code=None):
        """把调香师给的成分表读成配方行（客户版 / 海关版各一套）。

        挑块规则（照工作台 stages._pick_block 的口径，不替人猜）：
          1. 先认「产品编号 + 香精编号」都对得上的块；
          2. 产品对不上就只按香精编号挑，并在结果里说明挑到了哪几块；
          3. 香精编号对不上就报错，把文件里同一产品的块列出来——让改编号，不猜；
          4. 块上没有「客户 / 海关」后缀时不动手：两版配方各填各的，猜错就印错表。

        浓度取「最终表」的调整后比例（成品占比，PCT 直接印这个），原料比例另存
        pct_flavor。kind 沿用库里已有的写法（载体会被记住），新行默认 aroma。
        """
        self.ensure_one()
        code_is_product = False
        book = formula_sheet.load(path)
        # 草稿单（还没批次）：先从成分表认出是哪一套配方；只有真落库（apply）才建批次，
        # 预览（dry run）不许改动数据——预览跑一次就多一个批次是事故
        choice = {}
        if force_product or force_code:
            # 用户在「选配方」窗口里点定的那一块：照它认产品与香精编号，不再猜
            choice = {"product_raw": force_product or "", "flavor_code": force_code or ""}
            if not self.batch_id and apply:
                self._bind_draft_batch(choice, lot_no=lot_no, production_date=production_date)
        elif not self.batch_id:
            choice = self._draft_choice(book)
            if apply:
                self._bind_draft_batch(choice, lot_no=lot_no, production_date=production_date)
        if apply:
            # 香型/粒径/单粒重：能按产品名和上一张单推出来的先填上，人再改
            self._fill_spec_defaults()
        notes = list(book["notes"])
        product_code = (naming.code_of(self.product_id.default_code)
                        or (self.product_id.default_code or "")
                        or naming.code_of(choice.get("product_raw") or ""))
        flavor_code = (naming.code_of(self.flavor_code) or (self.flavor_code or "")
                       or (choice.get("flavor_code") or ""))

        picked, code_is_product = self._pick_blocks(
            book, product_code, flavor_code, force_product, force_code, notes)

        scope_map = {"客户": "customer", "海关": "customs"}
        variants = {}
        for block in picked:
            variant = scope_map.get(block["scope"])
            if not variant:
                raise UserError(
                    "成分表里这块没写客户版还是海关版：\n\n"
                    "· 产品：%s\n· 香精编号：%s（%d 行）\n\n"
                    "在「香精编号」那一格后面加上「客户」或「海关」（例如 %s客户），"
                    "再导入一次——两版配方各填各的，这里不替人猜。"
                    % (
                        block["product_raw"] or "（无编号）",
                        block["flavor_raw"],
                        block["count"],
                        block["code"],
                    )
                )
            if variant in variants:
                notes.append(
                    "「%s」这一版有两条块（%s / %s），用行数多的那条"
                    % (variant, variants[variant]["flavor_raw"], block["flavor_raw"])
                )
                if block["count"] <= variants[variant]["count"]:
                    continue
            variants[variant] = block

        if apply and code_is_product and picked:
            # 用户填的其实是产品编号：香精编号以成分表那格为准写回作业单
            self.write({"flavor_code": picked[0].get("code") or self.flavor_code})
        Formula = self.env["qa.doc.formula"]
        Ingredient = self.env["qa.doc.ingredient"]
        stamp = fields.Datetime.now().strftime("%Y-%m-%d %H:%M")
        result = {"sheet": book["sheet"], "file": file_name or "", "notes": notes, "variants": []}
        for variant, block in variants.items():
            lines = block["rows"]
            warnings = []
            if block["missing_en"]:
                warnings.append("有 %d 行没写英文名称" % block["missing_en"])
            if block["missing_cas"]:
                warnings.append("有 %d 行没写 CAS 号" % block["missing_cas"])
            if abs(block["pct_finished_sum"] - 90.0) > 0.05:
                warnings.append("成品占比合计 %g%%，应为 90%%" % block["pct_finished_sum"])
            formula = Formula.search(
                [
                    ("product_id", "=", self.product_id.id),
                    ("flavor_code", "=", block["code"]),
                    ("variant", "=", variant),
                    ("version", "=", "v1"),
                ],
                limit=1,
            )
            info = {
                "market": variant,
                "market_label": "客户版" if variant == "customer" else "海关版",
                "formula_id": formula.id or False,
                "created": not bool(formula),
                "rows": len(lines),
                "pct_finished_sum": block["pct_finished_sum"],
                "pct_flavor_sum": block["pct_flavor_sum"],
                "missing_en": block["missing_en"],
                "missing_cas": block["missing_cas"],
                "warnings": warnings,
            }
            if apply:
                vals = {
                    "name": "%s / %s" % (block["code"], info["market_label"]),
                    "product_id": self.product_id.id,
                    "flavor_code": block["code"],
                    "variant": variant,
                    "version": "v1",
                    "note": "成分表导入：%s「%s」表 %s（%d 行）"
                    % (file_name or "", book["sheet"], stamp, len(lines)),
                }
                # kind 要在大扫除之前记住：载体（MCT）这类不能因为重导就变回 aroma
                kinds = (
                    {line.material_name_cn: line.kind for line in formula.ingredient_ids}
                    if formula
                    else {}
                )
                if formula:
                    formula.ingredient_ids.unlink()
                    formula.write(vals)
                else:
                    formula = Formula.create(vals)
                Ingredient.create(
                    [
                        {
                            "formula_id": formula.id,
                            "seq": seq,
                            "material_name_cn": row["cn_raw"] or row["cn"],
                            "material_name_en": row["en_raw"] or row["en"],
                            "cas_no": row["cas"],
                            "pct_flavor": row["pct_flavor"],
                            "pct_finished": row["pct_finished"],
                            "kind": kinds.get(row["cn_raw"] or row["cn"]) or "aroma",
                        }
                        for seq, row in enumerate(lines, start=1)
                    ]
                )
                info["formula_id"] = formula.id
                if variant == "customer":
                    self.formula_customer_id = formula.id
                else:
                    self.formula_customs_id = formula.id
            result["variants"].append(info)
        result["applied"] = bool(apply)
        return result

    # ---- 按名录补 CAS ---------------------------------------------------- #
    def fill_missing_cas(self, apply=False):
        """配方行里 CAS 空着的，按「许可添加剂名录」按名字查一个补上。

        只做确定性匹配（名录里的别名整串相等），查不到的把候选（suggest）列出来让人看，
        绝不按相似度自动填——PCT/MSDS 上的 CAS 猜错没人看得出来。
        """
        self.ensure_one()
        formulas = self._ensure_formulas()
        Additive = self.env["qa.doc.additive"]
        matched, missing = [], []
        for formula in formulas.values():
            for line in formula.ingredient_ids:
                if line.cas_no:
                    continue
                cas, basis, rec = Additive.cas_for(line.material_name_cn, line.material_name_en)
                if cas:
                    matched.append(
                        {
                            "formula_id": formula.id,
                            "ingredient_id": line.id,
                            "market": formula.variant,
                            "name_cn": line.material_name_cn,
                            "cas_no": cas,
                            "basis": basis,
                            "additive": "%s %s#%d" % (rec.list_code, rec.table_code, rec.seq),
                        }
                    )
                    if apply:
                        line.write({"cas_no": cas})
                else:
                    missing.append(
                        {
                            "formula_id": formula.id,
                            "ingredient_id": line.id,
                            "market": formula.variant,
                            "name_cn": line.material_name_cn,
                            "name_en": line.material_name_en,
                            "suggest": Additive.suggest(line.material_name_cn, line.material_name_en, 3),
                        }
                    )
        return {"applied": bool(apply), "matched": matched, "missing": missing}

    def _ensure_formulas(self):
        """认出这张作业单要核的两版配方（客户版/海关版）。

        作业单上没挂钩时按「同产品 + 同香精编号 + 同版本」去找最近的一版并回填，
        找不到就只核挂上的那一版——不编数据，缺哪版在结论里说清楚。
        """
        self.ensure_one()
        Formula = self.env["qa.doc.formula"]
        out = {}
        borrowed = {}
        # 同一串基础编号的兄弟产品：HU-72260-2B 是 HU-72260-2 的另一批，成分完全一样，
        # 成分表里只有 HU-72260-2 那一套，所以这边没配方时按基础编号去借
        base = naming.base_code(self.product_id.default_code or "")
        sibling_ids = []
        if base:
            for prod in self.env["product.product"].search([("default_code", "=ilike", base + "%")]):
                if prod.id != self.product_id.id and naming.base_code(prod.default_code) == base:
                    sibling_ids.append(prod.id)
        for variant, fld in (("customer", "formula_customer_id"), ("customs", "formula_customs_id")):
            formula = self[fld]
            if not formula:
                domain = [("product_id", "=", self.product_id.id), ("variant", "=", variant), ("active", "=", True)]
                if self.flavor_code:
                    formula = Formula.search(
                        domain + [("flavor_code", "=", self.flavor_code)], order="version desc, id desc", limit=1
                    )
                if not formula:
                    formula = Formula.search(domain, order="version desc, id desc", limit=1)
                if not formula and sibling_ids:
                    # 借兄弟产品的配方，但**不**回填到作业单字段里：
                    # 作业单自己的配方该由人确认（借来的只在结论里说明）
                    sib = [("product_id", "in", sibling_ids), ("variant", "=", variant), ("active", "=", True)]
                    if self.flavor_code:
                        formula = Formula.search(
                            sib + [("flavor_code", "ilike", naming.base_code(self.flavor_code) + "%")],
                            order="version desc, id desc", limit=1,
                        )
                    if not formula:
                        formula = Formula.search(sib, order="version desc, id desc", limit=1)
                    if formula:
                        borrowed[variant] = formula
                if formula and variant not in borrowed:
                    self.write({fld: formula.id})
            if formula:
                out[variant] = formula
        if not out:
            raise UserError(
                "这张作业单的产品还没有配方，先在「配方成分」里录入 %s 的客户版/海关版配方。"
                % (self.product_id.display_name or "")
            )
        return out

    def _apply_screen_conclusion(self):
        """把两版核对的结论压成一行写进第①步，状态由人工点了才算完成。"""
        self.ensure_one()
        screens = self.env["qa.doc.screen"].search([("work_id", "=", self.id), ("state", "=", "done")])
        if not screens:
            return
        parts = []
        for screen in screens.sorted(lambda r: r.market):
            parts.append(
                "%s 禁用 %d / 疑似 %d / 不在 %d"
                % (screen.market == "customer" and "客户版" or "海关版",
                   screen.hit_count, screen.suspect_count, screen.clear_count)
            )
        step = self.step_ids.filtered(lambda r: r.code == "check")[:1]
        if step:
            vals = {"conclusion": "；".join(parts)}
            if step.state == "todo":
                vals["state"] = "running"
            step.write(vals)

    def _apply_pct_conclusion(self):
        """把两版 PCT 的填表结果压成一行写进第②步，状态由人工点了才算完成。"""
        self.ensure_one()
        pcts = self.env["qa.doc.pct"].search([("work_id", "=", self.id), ("state", "=", "done")])
        if not pcts:
            return
        parts = []
        for rec in pcts.sorted(lambda r: r.market):
            label = "客户版" if rec.market == "customer" else "海关版"
            parts.append(
                "%s 基础料 %g%%（%d 行）+ 香精 %g%%（%d 行）= %g%%"
                % (label, rec.base_total, rec.base_n, rec.flavor_total, rec.row_count, rec.grand_total)
            )
        warns = [w for rec in pcts for w in (rec.warning_text or "").splitlines() if w.strip()]
        step = self.step_ids.filtered(lambda r: r.code == "pct")[:1]
        if step:
            vals = {"conclusion": "；".join(parts)}
            if warns:
                vals["note"] = "\n".join(warns)
            step.write(vals)

    def _apply_msds_conclusion(self):
        """把四份 MSDS 的结果压成一行写进第③步。"""
        self.ensure_one()
        recs = self.env["qa.doc.msds"].search([("work_id", "=", self.id), ("state", "=", "done")])
        if not recs:
            return
        parts = []
        for rec in recs.sorted(lambda r: (r.scope, r.lang)):
            parts.append("%s%s 组分 %d 行" % (dict(SCOPES_MSDS).get(rec.scope, rec.scope),
                                             dict(LANGS_MSDS).get(rec.lang, rec.lang),
                                             rec.row_count))
        warns = [w for rec in recs for w in (rec.warn_text or "").splitlines() if w.strip()]
        step = self.step_ids.filtered(lambda r: r.code == "msds")[:1]
        if step:
            vals = {"conclusion": "；".join(parts)}
            if warns:
                vals["note"] = "\n".join(warns[:20])
            step.write(vals)

    def _fill_from_coa(self, vals):
        """两张记录表认出来的批号/生产日期/粒径/单粒重回填作业单——这些不用人再手填。

        口径（用户 2026-12-05）：新建作业单那里不再让人填这些，导完成分表 + 两张记录表就该有。
        批号/生产日期写在批次上（空着或是占位「-」才写，不覆盖上游已有的值）；
        粒径/单粒重写在作业单上（空着才写）。
        """
        self.ensure_one()
        # 批次字段的读也要 sudo：录入员连 qa.batch 的读权都没有（只有作业单本身的权限）
        batch = self.batch_id.sudo()
        if batch:
            upd = {}
            # 记录表是实物记录：批号和「生产日期」以它为准（覆盖自动建单时的占位日期——
            # 否则会出现「批号 201026-004 + 生产日期今天」这种对不上的组合）
            lot = (vals.get("lot") or "").strip()
            if lot:
                upd["lot_no"] = lot
            mfg = coa.parse_day(vals.get("mfg") or "")
            if mfg:
                upd["production_date"] = mfg
            # 同一产品 + 同一批号 + 同一生产日期 = 同一个生产批次，不能再开第二张单
            if lot and mfg:
                other = batch.sudo().search([
                    ("batch_type", "=", "capsule"),
                    ("product_id", "=", batch.product_id.id),
                    ("lot_no", "=", lot),
                    ("production_date", "=", mfg),
                    ("id", "!=", batch.id),
                ], limit=1)
                if other:
                    other_work = self.sudo().search([("batch_id", "=", other.id)], limit=1)
                    if other_work:
                        raise UserError(
                            "这一批已经开过单了：%s（批次 %s · 批号 %s · 生产日期 %s）。\n\n"
                            "同一生产批次只能有一张作业单；要重做请把那张作废，或核对是不是拿错了记录表。"
                            % (other_work.name, other.name, lot, mfg)
                        )
                    # 那条批次还没开过单：直接把这张单挂过去，别留两个重复批次
                    self.write({"batch_id": other.id})
                    return
            if upd:
                batch.write(upd)
        wupd = {}
        if not (self.particle_size or "").strip():
            # 「3.50±0.10mm,≥95.00」取开头那个名义值（不能取到公差的 0.10mm）
            m = re.match(r"\s*(\d+(?:\.\d+)?)", vals.get("diameter_spec") or "")
            if m:
                wupd["particle_size"] = "%.2fmm" % float(m.group(1))
        if not (self.unit_weight or "").strip():
            spec = (vals.get("weight_spec") or "").strip()
            if spec and spec != "-":
                wupd["unit_weight"] = spec if "mg" in spec else spec + "mg"
        if wupd:
            self.write(wupd)

    def _apply_coa_conclusion(self):
        """把 CoA 的结果压成一行写进第④步。"""
        self.ensure_one()
        rec = self.env["qa.doc.coa"].search([("work_id", "=", self.id), ("state", "=", "done")], limit=1)
        if not rec:
            return
        parts = ["PRODUCT CODE %s / LOT %s / Issue %s"
                 % (rec.product_code or "—", rec.lot or "—", rec.issue or "—")]
        filled = len(rec.values or {})
        if rec.missing_text:
            parts.append("填了 %d 格，缺 %s" % (filled, rec.missing_text))
        else:
            parts.append("填了 %d 格，没缺项" % filled)
        step = self.step_ids.filtered(lambda r: r.code == "coa")[:1]
        if step:
            vals = {"conclusion": "；".join(parts)}
            if rec.warn_text:
                vals["note"] = rec.warn_text
            step.write(vals)

    def _apply_tds_conclusion(self):
        """把两版 TDS 的结果压成一行写进第⑤步。"""
        self.ensure_one()
        recs = self.env["qa.doc.tds"].search([("work_id", "=", self.id), ("state", "=", "done")])
        if not recs:
            return
        parts = []
        for rec in recs.sorted(lambda r: r.market):
            parts.append("%s 质检 %d 行 / 组分 %d 行 / 合计 %g%%"
                         % (MARKET_LABEL_TDS.get(rec.market, rec.market), rec.qc_rows,
                            rec.ing_rows, rec.ing_total))
        warns = [w for rec in recs for w in (rec.warn_text or "").splitlines() if w.strip()]
        step = self.step_ids.filtered(lambda r: r.code == "tds")[:1]
        if step:
            vals = {"conclusion": "；".join(parts)}
            if warns:
                vals["note"] = "\n".join(warns)
            step.write(vals)

    def _auto_progress(self):
        """按"这一步到底出了什么"自动推进步骤状态：有产物→进行中；该有的都齐了→已完成。

        原来的坑：文件都生成出来了，五步栏还全是「未开始」，人以为没跑。
        只往上推（todo→running→done），不覆盖人手动点的 done / skip。
        """
        self.ensure_one()
        have = {
            "check": bool(self.screen_ids),
            "pct": bool(self.pct_ids),
            "msds": bool(self.msds_ids),
            "coa": bool(self.coa_ids),
            "tds": bool(self.tds_ids),
        }
        done_when = {
            "check": len(self.screen_ids.mapped("market")) >= 2,
            "pct": len(self.pct_ids.mapped("market")) >= 2,
            "msds": len(self.msds_ids) >= 4,
            "coa": len(self.coa_ids) >= 1,
            "tds": len(self.tds_ids.mapped("market")) >= 2,
        }
        for step in self.step_ids:
            if step.state in ("done", "skip"):
                continue
            want = "done" if done_when.get(step.code) else ("running" if have.get(step.code) else False)
            if want and want != step.state:
                step.write({"state": want, "updated_at": fields.Datetime.now()})

    def _sync_state(self):
        """整体状态由步骤推出：全完成→已完成；有进展→进行中；否则草稿。"""
        for rec in self:
            if rec.state == "void":
                continue
            rec._auto_progress()
            total = len(rec.step_ids)
            done = len(rec.step_ids.filtered(lambda r: r.state in ("done", "skip")))
            touched = len(rec.step_ids.filtered(lambda r: r.state != "todo"))
            if total and done == total:
                rec.state = "done"
            elif touched:
                rec.state = "running"
            else:
                rec.state = "draft"


class QaDocBatchStep(models.Model):
    """作业步骤：每张作业单固定五行，状态、结论、留痕时间都在这里。"""

    _name = "qa.doc.batch.step"
    _description = "批次作业步骤"
    _order = "work_id, seq"

    work_id = fields.Many2one("qa.doc.batch", required=True, ondelete="cascade", index=True)
    seq = fields.Integer(default=1, required=True)
    code = fields.Selection(STEP_CODES, required=True)
    state = fields.Selection(STEP_STATES, default="todo", required=True, index=True)
    conclusion = fields.Char(string="结论摘要", help="一行字，说明这一步跑出了什么")
    note = fields.Text()
    updated_at = fields.Datetime(string="最近更新", default=fields.Datetime.now)
    company_id = fields.Many2one(related="work_id.company_id", store=True, index=True)

    _uniq = models.Constraint("unique (work_id, code)", "同一作业单内步骤不重复")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("state") and vals["state"] != "todo":
                vals.setdefault("updated_at", fields.Datetime.now())
        return super().create(vals_list)

    def write(self, vals):
        if "state" in vals or "conclusion" in vals:
            vals.setdefault("updated_at", fields.Datetime.now())
        res = super().write(vals)
        self.mapped("work_id")._sync_state()
        return res


class QaDocBatchArtifact(models.Model):
    """产物文件：工作台吐出的 xlsx/docx 逐份登记，客户版/海关版分开记。"""

    _name = "qa.doc.batch.artifact"
    _description = "批次产物文件"
    _order = "generated_at desc, id desc"

    work_id = fields.Many2one("qa.doc.batch", required=True, ondelete="cascade", index=True)
    step_code = fields.Selection(STEP_CODES, string="所属步骤", required=True, index=True)
    market = fields.Selection(
        [("none", "通用"), ("customer", "客户版"), ("customs", "海关版")],
        string="适用市场",
        default="none",
        required=True,
    )
    file_name = fields.Char(string="文件名", required=True)
    file_size = fields.Integer(string="字节数")
    kind = fields.Selection(
        [("xlsx", "Excel"), ("docx", "Word"), ("pdf", "PDF"), ("image", "图片"), ("other", "其他")],
        default="docx",
        required=True,
    )
    path = fields.Char(string="服务器路径", help="留痕用：产物在磁盘上的位置")
    file_sha256 = fields.Char(string="SHA256", help="交样/留档时填，防替换")
    generated_at = fields.Datetime(string="生成时间", default=fields.Datetime.now)
    company_id = fields.Many2one(related="work_id.company_id", store=True, index=True)
    note = fields.Char()

    def action_download(self):
        """原生视图里点按钮直接下文件。"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": "/qa/docs/download/artifact/%d" % self.id,
            "target": "self",
        }

    def action_view(self):
        """浏览器里直接看（转 PDF 内联）。"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": "/qa/docs/view/artifact/%d" % self.id,
            "target": "self",
        }

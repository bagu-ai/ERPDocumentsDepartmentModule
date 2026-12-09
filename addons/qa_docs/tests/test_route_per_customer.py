# -*- coding: utf-8 -*-
"""按客户/发货商分「文档路线」：这一家到底要出哪几份（207.0）。

路线跟版式是两件事：
  · 路线（qa.doc.route.line）= 出不出这份（客户级开关）
  · 版式（qa.doc.template）= 这份长什么样

谁都没配路线时跟 206.0 一模一样（全量 10 份），所以老库升级不改行为。
"""

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

from ..models.qa_doc_route import ALL_KINDS, ROUTE_SKIP_PREFIX


class TestRoutePerCustomer(TransactionCase):
    """客户路线：没配=全量、配了=只出那几份、改回来能恢复。"""

    def setUp(self):
        super().setUp()
        self.Work = self.env["qa.doc.batch"]
        self.Partner = self.env["res.partner"]
        self.plain = self.Partner.create({"name": "没配路线的客户"})
        self.picky = self.Partner.create({"name": "只用 CoA+TDS 客户版"})
        self.env["qa.doc.route.line"].create([
            {"partner_id": self.picky.id, "kind": "coa", "enabled": True},
            {"partner_id": self.picky.id, "kind": "tds_customer", "enabled": True},
        ])

    # ---- 造数据 -------------------------------------------------------- #
    def _work(self, partner=None, **vals):
        if partner is not None:
            vals["customer_id"] = partner.id
        return self.Work.create(vals)

    def _step(self, work, code):
        return work.step_ids.filtered(lambda r: r.code == code)

    # ---- 没配路线 = 全量 ------------------------------------------------ #
    def test_no_route_means_full_set(self):
        """没配路线的客户：10 份全出，五步都在，步骤不会被标不适用。"""
        work = self._work(self.plain)
        self.assertEqual(work._route_kinds(), set(ALL_KINDS))
        for code in ("check", "pct", "msds", "coa", "tds"):
            self.assertTrue(work["step_%s_on" % code], code)
        self.assertEqual(set(work.step_ids.mapped("state")), {"todo"})
        self.assertIn("CoA", work.route_text)

    def test_no_customer_means_full_set(self):
        """一张单没选客户：跟以前一样全量出。"""
        work = self._work()
        self.assertEqual(work._route_kinds(), set(ALL_KINDS))
        self.assertEqual(set(work.step_ids.mapped("state")), {"todo"})

    # ---- 配了路线 = 只出那几份 ------------------------------------------ #
    def test_route_marks_other_steps_skipped(self):
        """只勾了 CoA + TDS 客户版：其余三步标不适用，且结论带系统前缀。"""
        work = self._work(self.picky)
        self.assertEqual(work._route_kinds(), {"coa", "tds_customer"})
        self.assertTrue(work.step_coa_on)
        self.assertTrue(work.step_tds_on)
        self.assertFalse(work.step_check_on)
        self.assertFalse(work.step_pct_on)
        self.assertFalse(work.step_msds_on)
        for code in ("check", "pct", "msds"):
            step = self._step(work, code)
            self.assertEqual(step.state, "skip", code)
            self.assertTrue(step.conclusion.startswith(ROUTE_SKIP_PREFIX), code)
        for code in ("coa", "tds"):
            self.assertEqual(self._step(work, code).state, "todo", code)

    def test_skipped_steps_count_as_done_in_progress(self):
        """被标不适用之后：进度里算完成，且不会被自动推进改回 todo。"""
        work = self._work(self.picky)
        self.assertEqual(work.step_done_count, 3)
        work._sync_state()
        for code in ("check", "pct", "msds"):
            self.assertEqual(self._step(work, code).state, "skip", code)

    def test_step_action_blocked_when_not_in_route(self):
        """路线里没有这一步：点按钮要明确说清楚，不许静默出空文件。"""
        work = self._work(self.picky)
        with self.assertRaises(UserError) as caught:
            work.action_pct()
        self.assertIn("文档路线", str(caught.exception))
        with self.assertRaises(UserError):
            work.action_msds()
        # CoA 在路线里，不拦（这条单还没批次，CoA 自己会报「先挂批次」那类错，不是路线错）
        try:
            work.action_open_coa()
        except UserError as exc:
            self.assertNotIn("客户路线", str(exc))

    def test_tds_step_passes_route_guard(self):
        """TDS 在路线里 → 路线这关放行（剩下的拦是「先出 CoA」，属于正常业务拦截）。"""
        work = self._work(self.picky)
        with self.assertRaises(UserError) as caught:
            work.action_tds()
        self.assertNotIn("文档路线", str(caught.exception))

    # ---- 改路线要能改回来 ----------------------------------------------- #
    def test_route_change_restores_and_skips(self):
        """把路线改成全量 → 之前标不适用的步骤恢复未开始；再关掉又标回去。"""
        work = self._work(self.picky)
        self.picky.action_qa_doc_route_fill_full()
        work.invalidate_recordset()
        work._apply_route()
        self.assertEqual(set(work.step_ids.mapped("state")), {"todo"})
        self.picky.qa_doc_route_line_ids.filtered(
            lambda r: r.kind in ("pct_customer", "pct_customs")
        ).unlink()
        work.invalidate_recordset()
        work._apply_route()
        self.assertEqual(self._step(work, "pct").state, "skip")
        self.assertEqual(self._step(work, "coa").state, "todo")

    def test_empty_route_skips_everything(self):
        """路线全关：五步全标不适用（向导会拦住不让这么下单，但数据层要自洽）。"""
        partner = self.Partner.create({"name": "路线全关"})
        self.env["qa.doc.route.line"].create({
            "partner_id": partner.id, "kind": "coa", "enabled": False,
        })
        work = self._work(partner)
        self.assertEqual(work._route_kinds(), set())
        self.assertEqual(set(work.step_ids.mapped("state")), {"skip"})

    # ---- 完成度按路线算 -------------------------------------------------- #
    def test_pct_done_counts_route_markets(self):
        """只要客户版的客户：出一份客户版 PCT 就算第②步做完。"""
        partner = self.Partner.create({"name": "只要客户版 PCT"})
        self.env["qa.doc.route.line"].create({
            "partner_id": partner.id, "kind": "pct_customer", "enabled": True,
        })
        work = self._work(partner)
        self.assertFalse(work.step_pct_done)
        self.env["qa.doc.pct"].create({"work_id": work.id, "market": "customer"})
        work.invalidate_recordset()
        self.assertTrue(work.step_pct_done)

    def test_pct_done_needs_both_when_no_route(self):
        """没配路线：还是两份都出才算做完（老口径不变）。"""
        work = self._work(self.plain)
        self.env["qa.doc.pct"].create({"work_id": work.id, "market": "customer"})
        work.invalidate_recordset()
        self.assertFalse(work.step_pct_done)
        self.env["qa.doc.pct"].create({"work_id": work.id, "market": "customs"})
        work.invalidate_recordset()
        self.assertTrue(work.step_pct_done)

    # ---- 批次带客户 + 新建向导 ------------------------------------------- #
    def test_customer_inherited_from_batch(self):
        """单子上没填客户、批次上有 → 建单时跟批次走。"""
        product = self.env["product.product"].create({"name": "测试香精", "default_code": "T-001"})
        batch = self.env["qa.batch"].create({
            "batch_type": "capsule", "product_id": product.id,
            "lot_no": "L-ROUTE-1", "production_date": "2026-12-04",
            "customer_id": self.picky.id, "state": "running",
        })
        work = self.Work.create({"batch_id": batch.id})
        self.assertEqual(work.customer_id, self.picky)
        self.assertEqual(work._route_kinds(), {"coa", "tds_customer"})

    def test_wizard_creates_work_with_route(self):
        """新建作业单向导：选了客户再建单 → 单子上带客户、路线已落好。"""
        wizard = self.env["qa.doc.new.work.wizard"].create({"customer_id": self.picky.id})
        action = wizard.action_start()
        work = self.Work.browse(action["res_id"])
        self.assertEqual(work.customer_id, self.picky)
        self.assertEqual(self._step(work, "pct").state, "skip")
        self.assertEqual(self._step(work, "coa").state, "todo")

    def test_wizard_preview_text(self):
        """向导上先给人看到「这一家出哪几份」，别等建完单才知道。"""
        full = self.env["qa.doc.new.work.wizard"].create({"customer_id": self.plain.id})
        self.assertIn("全量", full.note)
        self.assertIn("10", full.note)
        picky = self.env["qa.doc.new.work.wizard"].create({"customer_id": self.picky.id})
        self.assertIn("CoA", picky.route_text)
        self.assertIn("TDS 客户版", picky.route_text)
        self.assertNotIn("MSDS", picky.route_text)

    # ---- 208.0「新建作业单」那一页：先选客户 ---------------------------- #
    def test_pick_page_is_a_partner_kanban(self):
        """「新建作业单」先开客户选择页，不是直接开一张空单。"""
        action = self.env["ir.actions.actions"]._for_xml_id("qa_docs.action_qa_doc_partner_pick")
        self.assertEqual(action["res_model"], "res.partner")
        self.assertIn("kanban", action["view_mode"])
        self.assertIn("qa_doc_is_shipper", action["domain"])

    def test_pick_card_starts_work_with_route(self):
        """卡片上点「按这一家开始」→ 单子已建好、客户已带、路线已裁。"""
        action = self.picky.action_qa_doc_start_work()
        work = self.Work.browse(action["res_id"])
        self.assertEqual(work.customer_id, self.picky)
        self.assertEqual(work._route_kinds(), {"coa", "tds_customer"})
        self.assertEqual(self._step(work, "pct").state, "skip")

    def test_pick_card_route_count(self):
        """卡片上的「份数」= 这一家真要出的份数。"""
        self.assertEqual(self.picky.qa_doc_route_count, 2)
        self.assertEqual(self.plain.qa_doc_route_count, len(ALL_KINDS))

    def test_full_work_button_has_no_customer(self):
        """「全量空白单（老做法）」还是老行为：没客户、五步全在。"""
        action = self.Partner.action_qa_doc_full_work()
        work = self.Work.browse(action["res_id"])
        self.assertFalse(work.customer_id)
        self.assertEqual(work._route_kinds(), set(ALL_KINDS))

    def test_work_opens_its_customer_route(self):
        """作业单上「看 / 改这一家的文档路线」跳到客户表单；没客户时明确报错。"""
        work = self._work(self.picky)
        action = work.action_open_customer_route()
        self.assertEqual(action["res_model"], "res.partner")
        self.assertEqual(action["res_id"], self.picky.id)
        with self.assertRaises(UserError):
            self._work().action_open_customer_route()

    # ---- 209.0 韩国-友民：只出客户版、不做 TDS -------------------------- #
    def _woomin(self):
        return self.env.ref("qa_docs.partner_woomin")

    def test_woomin_seed_route_is_customer_only(self):
        """友民（预置）= 5 份：核对表 / PCT 客户版 / MSDS 客户版中英 / CoA；无海关版、无 TDS。"""
        woomin = self._woomin()
        kinds = woomin._qa_doc_route_kinds()
        self.assertEqual(kinds, {
            "check", "pct_customer", "msds_customer_ch", "msds_customer_en", "coa",
        })
        self.assertEqual(woomin.qa_doc_route_count, 5)
        self.assertFalse(kinds & {
            "pct_customs", "msds_customs_ch", "msds_customs_en", "tds_customer", "tds_customs",
        })

    def test_woomin_work_has_no_customs_and_no_tds(self):
        """按友民开单：PCT 只出客户版、MSDS 只出客户版中英；TDS 那一步整步不适用。"""
        work = self._work(self._woomin())
        self.assertEqual(work._route_markets("pct"), ["customer"])
        self.assertEqual(work._route_msds_pairs(), [("customer", "ch"), ("customer", "en")])
        self.assertTrue(work.step_msds_on)
        self.assertFalse(work.step_tds_on)
        tds = self._step(work, "tds")
        self.assertEqual(tds.state, "skip")
        self.assertTrue(tds.conclusion.startswith(ROUTE_SKIP_PREFIX))
        for code in ("check", "pct", "msds", "coa"):
            self.assertEqual(self._step(work, code).state, "todo", code)

    def test_woomin_tds_is_blocked_server_side(self):
        """友民点 TDS（或走老链接）→ 明确报错，不是静默出一份空文件。"""
        work = self._work(self._woomin())
        with self.assertRaises(UserError):
            work.action_tds()

    def test_woomin_msds_done_needs_only_two(self):
        """友民的 MSDS 只要客户版中英两份：出两份就算这一步做完（不要求海关版）。"""
        work = self._work(self._woomin())
        for scope, lang in (("customer", "ch"), ("customer", "en")):
            self.env["qa.doc.msds"].create({
                "work_id": work.id, "scope": scope, "lang": lang,
            })
        work.invalidate_recordset()
        self.assertTrue(work.step_msds_done)

    # ---- 210.0 改路线：已经开出来的单跟着变 ----------------------------- #
    def test_route_change_reaches_open_work(self):
        """客户从「全量」改成「只要 CoA」：手上那张单的其余步骤立刻标不适用。"""
        partner = self.Partner.create({"name": "改路线的客户"})
        work = self._work(partner)
        self.assertEqual(self._step(work, "tds").state, "todo")
        self.env["qa.doc.route.line"].create([{"partner_id": partner.id, "kind": "coa"}])
        work.invalidate_recordset()
        self.assertEqual(work._route_kinds(), {"coa"})
        for code in ("check", "pct", "msds", "tds"):
            step = self._step(work, code)
            self.assertEqual(step.state, "skip", code)
            self.assertTrue(step.conclusion.startswith(ROUTE_SKIP_PREFIX), code)
        self.assertEqual(self._step(work, "coa").state, "todo")

    def test_route_line_disabled_reaches_open_work(self):
        """把一行取消勾选（不是删掉）：同一个效果，步骤立刻变成不适用。"""
        partner = self.Partner.create({"name": "取消勾选路线的客户"})
        line = self.env["qa.doc.route.line"].create([{"partner_id": partner.id, "kind": "check"}])
        work = self._work(partner)
        self.assertEqual(self._step(work, "coa").state, "skip")
        line.write({"enabled": False})
        work.invalidate_recordset()
        self.assertEqual(work._route_kinds(), set())
        for code in ("check", "coa", "tds"):
            self.assertEqual(self._step(work, code).state, "skip", code)

    def test_route_cleared_restores_steps(self):
        """路线清空 = 回到全量：之前标的「不适用」自动恢复成未开始，结论也清掉。"""
        work = self._work(self.picky)
        self.assertEqual(self._step(work, "check").state, "skip")
        self.picky.qa_doc_route_line_ids.unlink()
        work.invalidate_recordset()
        self.assertEqual(set(work.step_ids.mapped("state")), {"todo"})
        for step in work.step_ids:
            self.assertFalse(step.conclusion, step.code)

    def test_route_change_keeps_done_step(self):
        """已经做完的步骤不因为改路线被抹成「不适用」（改路线不该抹掉做过的结论）。"""
        partner = self.Partner.create({"name": "做完又改路线的客户"})
        work = self._work(partner)
        self._step(work, "coa").write({"state": "done", "conclusion": "已出 1 份"})
        self.env["qa.doc.route.line"].create([{"partner_id": partner.id, "kind": "check"}])
        work.invalidate_recordset()
        coa = self._step(work, "coa")
        self.assertEqual(coa.state, "done")
        self.assertEqual(coa.conclusion, "已出 1 份")
        self.assertEqual(self._step(work, "tds").state, "skip")



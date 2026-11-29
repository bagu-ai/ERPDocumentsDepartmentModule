/** @odoo-module **/
import { Component, onWillStart, proxy } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const ROWS = [
    { field: "schedule_date", label: "排产时间", type: "date" },
    { field: "customer_name", label: "客户" },
    { field: "product_code", label: "产品编号" },
    { field: "product_name", label: "产品名称" },
    { field: "flavor_code", label: "香精编号" },
    { field: "blend_flavor_code", label: "掺配香精编号" },
    { field: "color", label: "颜色" },
    { field: "order_diameter", label: "粒径", type: "float" },
    { field: "pressure_text", label: "压力值" },
    { field: "ratio_text", label: "压缩比均值" },
    { field: "min_particles", label: "与客户核算最少", type: "int" },
    { field: "tasting", label: "评吸要求" },
    { field: "machine", label: "滴制机台" },
    { field: "demand_qty", label: "需求", type: "float" },
    { field: "completed_qty", label: "已完成", type: "float" },
    { field: "pending_qty", label: "待完成", type: "float" },
    { field: "note", label: "其它" },
];
const FIELDS = ["id", "workshop", ...ROWS.map((r) => r.field)];

export class ScheduleMatrix extends Component {
    static template = "qa_capsule.ScheduleMatrix";

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.action = useService("action");
        this.rows = ROWS;
        this.state = proxy({ loading: true, workshops: [], active: 0 });
        onWillStart(async () => {
            const records = await this.orm.searchRead("qa.cap.schedule", [], FIELDS, {
                order: "workshop, id",
                limit: 1000,
            });
            const map = {};
            for (const rec of records) {
                (map[rec.workshop] = map[rec.workshop] || []).push(rec);
            }
            this.state.workshops = Object.keys(map).map((name) => ({ name, records: map[name] }));
            this.state.loading = false;
        });
    }

    get active() {
        return this.state.workshops[this.state.active] || { name: "", records: [] };
    }

    setActive(index) {
        this.state.active = index;
    }

    openImport() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "导入排产",
            res_model: "qa.cap.import",
            view_mode: "form",
            target: "new",
            context: { default_import_type: "schedule" },
        });
    }

    createOrder() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "新建订单",
            res_model: "qa.cap.order",
            view_mode: "form",
            target: "current",
        });
    }

    async onCellChange(record, row, ev) {
        let value = ev.target.value;
        if (row.type === "float") {
            value = parseFloat(value) || 0;
        } else if (row.type === "int") {
            value = parseInt(value, 10) || 0;
        } else if (row.type === "date") {
            value = value || false;
        }
        try {
            await this.orm.write("qa.cap.schedule", [record.id], { [row.field]: value });
            record[row.field] = value;
            this.notification.add("已保存", { type: "success" });
        } catch (error) {
            this.notification.add("保存失败：" + error.message, { type: "danger" });
        }
    }
}

registry.category("actions").add("cap_schedule_matrix", ScheduleMatrix);

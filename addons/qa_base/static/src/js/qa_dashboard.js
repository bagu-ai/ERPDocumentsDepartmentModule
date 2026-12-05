/** @odoo-module **/
import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class QaDashboard extends Component {
    static template = "qa_base.QaDashboard";

    setup() {
        this.action = useService("action");
    }

    openAction(actionId) {
        this.action.doAction(actionId);
    }

    openModel(model, name) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: model,
            name,
            view_mode: "list,form",
        });
    }
}

registry.category("actions").add("qa_dashboard", QaDashboard);

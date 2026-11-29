/** @odoo-module **/
import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";

export class AgentChat extends Component {
    static template = "agent_core.AgentChat";
}

registry.category("actions").add("agt_chat", AgentChat);

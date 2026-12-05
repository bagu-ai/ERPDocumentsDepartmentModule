/** @odoo-module **/
/**
 * 搜索框体验补丁：输入关键词后点到页面其它地方，Odoo 默认会把没提交的字清掉。
 * 这里在「下拉关闭导致 resetState」之后，把刚才的关键词写回输入框，避免白打一遍。
 */
import { status } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { SearchBar } from "@web/search/search_bar/search_bar";

patch(SearchBar.prototype, {
    onInputDropdownChanged(isOpen) {
        const query = this.state.query;
        super.onInputDropdownChanged(isOpen);
        if (isOpen || !query || status(this) !== "mounted") {
            return;
        }
        // 保留已输入但未提交的关键词（只恢复到输入框，不自动提交筛选）
        this.computeState({ query, expanded: [], subItems: [] });
        const input = this.inputRef && this.inputRef();
        if (input) {
            input.value = query;
        }
    },
});

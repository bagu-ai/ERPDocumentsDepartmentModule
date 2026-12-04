/** @odoo-module **/
// 拖拽上传：标准 binary 控件 + HTML5 drag & drop
import { registry } from "@web/core/registry";
import { binaryField, BinaryField } from "@web/views/fields/binary/binary_field";
import { useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";

export class QaDropBinaryField extends BinaryField {
    static template = "qa_docs.DropBinaryField";

    setup() {
        super.setup();
        this.dropState = useState({ dragging: false });
    }

    onDragOver(ev) {
        ev.preventDefault();
        ev.stopPropagation();
        this.dropState.dragging = true;
    }

    onDragLeave(ev) {
        ev.preventDefault();
        this.dropState.dragging = false;
    }

    onDrop(ev) {
        ev.preventDefault();
        ev.stopPropagation();
        this.dropState.dragging = false;
        const file = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0];
        if (!file) {
            return;
        }
        const reader = new FileReader();
        reader.onload = () => {
            const result = String(reader.result || "");
            const content = result.includes(",") ? result.split(",")[1] : result;
            this.update({ data: content, name: file.name });
        };
        reader.readAsDataURL(file);
    }
}

export const qaDropFileField = {
    ...binaryField,
    component: QaDropBinaryField,
    displayName: _t("Drop file"),
};

registry.category("fields").add("qa_drop_file", qaDropFileField);

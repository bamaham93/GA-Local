(() => {
    "use strict";
    const byId = id => document.getElementById(id);
    const read = id => JSON.parse(byId(id).textContent);
    const elements = read("native-data");
    const options = read("native-options");
    const tokens = read("native-tokens");
    const fields = read("native-fields");
    // Widths in points for elements without their own: "standard" ones, and this sheet's.
    const { standard: standardWidths, saved: defaults } = read("native-line-defaults");
    const page = byId("native-page");
    const elementSelect = byId("native-elements");
    const properties = byId("native-properties");
    const status = byId("layout-status");
    const preview = byId("native-preview");
    const defaultToggle = byId("use-layout-default");
    const save = byId("save-layout");
    const width = 612;
    const height = 792;
    const marks = [["circle", "Circle"], ["filled", "Filled box"], ["outline", "Box outline"]];
    const names = { text: "Text", box: "Box", option: "Option", table: "Table", floorplan: "Floorplan", dormer: "Dormer Detail", logo: "Green Acres Logo" };
    // Elements that hold a drawing instead of text.
    const drawings = ["floorplan", "dormer", "logo"];
    let selected = elements.length ? 0 : -1;
    let cellKey = "";
    let dirty = false;
    let drag = null;
    let fieldId = 0;

    function node(tag, className, text) {
        const el = document.createElement(tag);
        if (className) el.className = className;
        if (text !== undefined) el.textContent = text;
        return el;
    }

    function button(text, action, style = "secondary") {
        const el = node("button", "btn btn-sm btn-outline-" + style, text);
        el.type = "button";
        el.addEventListener("click", action);
        return el;
    }

    function markRule(mark) {
        return { mark, option_ids: [], field: "", value: "", default: false, group: "" };
    }

    function documentData() {
        return { format: "native-v1", elements, defaults };
    }

    const widthKey = element => element.type === "option" ? "mark_width_pt" : "line_width_pt";
    const defaultWidth = element => defaults[widthKey(element)] ?? standardWidths[widthKey(element)];

    function clampWidth(value) {
        return Math.min(6, Math.max(0.25, Math.round(value * 4) / 4));
    }

    function setStatus(message, isError = false) {
        status.textContent = message;
        status.classList.toggle("text-danger", isError);
    }

    function changed() {
        dirty = true;
        setStatus("Unsaved changes");
        renderCanvas();
    }

    function selectElement(index, cell = "") {
        selected = index;
        cellKey = cell;
        renderEditor();
    }

    function elementName(element, index) {
        return (index + 1) + ". " + names[element.type] +
            (element.text ? " · " + element.text.slice(0, 45) : "");
    }

    function renderElementList() {
        elementSelect.replaceChildren();
        if (!elements.length) {
            elementSelect.append(new Option("No elements yet", "-1"));
        } else {
            elements.forEach((element, i) => {
                elementSelect.append(new Option(elementName(element, i), String(i)));
            });
        }
        elementSelect.value = String(selected);
        elementSelect.disabled = !elements.length;
    }

    function renderCanvas() {
        page.replaceChildren();
        elements.forEach((element, index) => {
            const el = node("div", "buildsheet-element");
            el.dataset.index = index;
            el.dataset.type = element.type;
            if (element.style) el.dataset.style = element.style;
            el.classList.toggle("is-selected", index === selected);
            el.style.left = element.x / width * 100 + "%";
            el.style.top = element.y / height * 100 + "%";
            el.style.width = element.w / width * 100 + "%";
            el.style.height = element.h / height * 100 + "%";
            el.style.fontSize = (element.font_size || 10) / width * 100 + "cqw";
            el.style.fontWeight = element.bold ? "700" : "400";
            el.style.fontStyle = element.italic ? "italic" : "normal";
            el.classList.toggle("is-underlined", Boolean(element.underline));
            const stroke = element.stroke_width_pt ?? defaultWidth(element);
            // A thin line still needs a whole pixel to show up on screen.
            el.style.setProperty("--stroke", "max(1px, " + stroke / width * 100 + "cqw)");

            if (element.type === "table") {
                const headerWidth = Math.min(45, 160 / (element.columns.length + 1));
                el.style.gridTemplateColumns = headerWidth + "% repeat(" + element.columns.length + ", minmax(0, 1fr))";
                el.style.gridTemplateRows = "repeat(" + (element.rows.length + 1) + ", minmax(0, 1fr))";
                el.append(node("div", "buildsheet-cell is-header", element.text));
                for (const column of element.columns) {
                    el.append(node("div", "buildsheet-cell is-header", column));
                }
                element.rows.forEach((name, row) => {
                    el.append(node("div", "buildsheet-cell is-header", name));
                    element.columns.forEach((column, col) => {
                        const key = row + ":" + col;
                        const cell = node("button", "buildsheet-cell");
                        cell.type = "button";
                        cell.classList.toggle("has-rule", Boolean(element.cells[key]));
                        cell.classList.toggle("is-active", index === selected && key === cellKey);
                        cell.setAttribute("aria-label", (name || "Row " + (row + 1)) + " / " +
                            (column || "Column " + (col + 1)));
                        cell.addEventListener("click", () => {
                            selectElement(index, key);
                            byId("native-cell-select").focus();
                        });
                        el.append(cell);
                    });
                });
            } else if (element.type === "floorplan") {
                el.style.border = "1px dashed #64748b";
                el.style.display = "flex";
                el.style.alignItems = "center";
                el.style.justifyContent = "center";
                const drawing = document.createElementNS("http://www.w3.org/2000/svg", "svg");
                drawing.setAttribute("viewBox", "0 0 160 100");
                drawing.setAttribute("width", "90%");
                drawing.setAttribute("height", "90%");
                drawing.innerHTML = '<path d="M5 95V5H155V95H105 M55 95H5" fill="none" stroke="black" stroke-width="1.5"/><path d="M22 92H42V98H22Z M118 92H138V98H118Z M55 91V99 M105 91V99" fill="white" stroke="black" stroke-width="1"/>';
                drawing.setAttribute("aria-label", "Sample floorplan");
                el.append(drawing);
            } else if (element.type === "dormer") {
                el.style.border = "1px dashed #64748b";
                el.classList.add("buildsheet-dormer-placeholder");
                el.textContent = "Dormer Detail";
            } else if (element.type === "logo") {
                const logo = node("img", "buildsheet-logo");
                logo.src = byId("native-buildsheet").dataset.logoUrl;
                logo.alt = "Green Acres Outdoor Living logo";
                logo.draggable = false;
                el.append(logo);
            } else if (element.type === "option") {
                if (element.rule.default) {
                    const mark = node("span", "buildsheet-option-default");
                    mark.dataset.mark = element.rule.mark;
                    el.append(mark);
                }
                el.append(node("span", "buildsheet-option-label", element.text));
            } else {
                el.textContent = element.text;
            }
            page.append(el);
        });
    }

    function labeled(parent, label, control) {
        const wrapper = node("div", "mb-2");
        control.id = "buildsheet-field-" + ++fieldId;
        const caption = node("label", "form-label mb-1", label);
        caption.htmlFor = control.id;
        wrapper.append(caption, control);
        parent.append(wrapper);
        return control;
    }

    function dropdown(parent, label, choices, current, onChange) {
        const select = node("select", "form-select form-select-sm");
        for (const [value, text] of choices) select.append(new Option(text, value));
        select.value = current;
        select.addEventListener("change", () => onChange(select.value));
        return labeled(parent, label, select);
    }

    function textInput(parent, label, value, maxLength, onInput, multiline = false) {
        const input = node(multiline ? "textarea" : "input", "form-control form-control-sm");
        if (multiline) input.rows = 2;
        input.value = value;
        input.maxLength = maxLength;
        input.addEventListener("input", () => onInput(input.value));
        return labeled(parent, label, input);
    }

    function geometryInputs(parent, element) {
        const grid = node("div", "row row-cols-2 g-2");
        const geometry = [
            ["x", "Left (pt)", 0, () => width - element.w],
            ["y", "Top (pt)", 0, () => height - element.h],
            ["w", "Width (pt)", 8, () => width - element.x],
            ["h", "Height (pt)", 8, () => height - element.y],
        ];
        if (!["table", ...drawings].includes(element.type)) geometry.push(["font_size", "Font size (pt)", 6, () => 48]);
        for (const [key, label, min, max] of geometry) {
            const col = node("div", "col");
            const input = node("input", "form-control form-control-sm");
            input.type = "number";
            input.step = "any";
            input.min = min;
            input.max = max();
            input.value = element[key];
            input.dataset.geometry = key;
            input.addEventListener("change", () => {
                element[key] = input.value === "" ? element[key] : Math.min(max(), Math.max(min, input.valueAsNumber));
                for (const [otherKey, , , otherMax] of geometry) {
                    const other = grid.querySelector('[data-geometry="' + otherKey + '"]');
                    other.max = otherMax();
                    other.value = element[otherKey];
                }
                changed();
            });
            labeled(col, label, input);
            grid.append(col);
        }
        parent.append(grid);
    }

    const textStyles = [["bold", "B", "Bold"], ["italic", "I", "Italic"], ["underline", "U", "Underline"]];

    function styleSettings(parent, element) {
        const group = node("div", "btn-group mb-2 me-2");
        group.setAttribute("role", "group");
        group.setAttribute("aria-label", element.type === "table" ? "Heading text style" : "Text style");
        for (const [key, caption, name] of textStyles) {
            const toggle = button(caption, () => {
                element[key] = !element[key];
                toggle.classList.toggle("active", element[key]);
                toggle.setAttribute("aria-pressed", String(element[key]));
                changed();
            });
            toggle.classList.toggle("active", Boolean(element[key]));
            toggle.setAttribute("aria-pressed", String(Boolean(element[key])));
            toggle.setAttribute("aria-label", name);
            toggle.title = name;
            group.append(toggle);
        }
        parent.append(group);
        // Plain text has no outline, mark or grid to thicken.
        if (element.type === "text") return;
        const input = node("input", "form-control form-control-sm");
        input.type = "number";
        input.min = 0.25;
        input.max = 6;
        input.step = 0.25;
        input.placeholder = "Sheet default (" + defaultWidth(element) + ")";
        input.value = element.stroke_width_pt ?? "";
        input.addEventListener("change", () => {
            if (input.value === "") {
                delete element.stroke_width_pt;
            } else {
                element.stroke_width_pt = clampWidth(input.valueAsNumber);
                input.value = element.stroke_width_pt;
            }
            changed();
        });
        labeled(parent, "Line width (pt)", input);
    }

    function ruleSettings(parent, rule) {
        dropdown(parent, "Selection mark", marks, rule.mark, value => {
            rule.mark = value;
            changed();
        });
        const optionsSelect = node("select", "form-select form-select-sm");
        optionsSelect.multiple = true;
        optionsSelect.size = 5;
        for (const option of options) {
            optionsSelect.append(new Option(option.name + (option.code ? " (" + option.code + ")" : ""),
                option.id, false, rule.option_ids.includes(option.id)));
        }
        for (const id of rule.option_ids.filter(id => !options.some(option => option.id === id))) {
            optionsSelect.append(new Option("Deleted option " + id, id, false, true));
        }
        optionsSelect.addEventListener("change", () => {
            rule.option_ids = Array.from(optionsSelect.selectedOptions, item => Number(item.value));
            changed();
        });
        labeled(parent, "Mark when any selected shed option is present", optionsSelect);
        parent.append(node("p", "form-text", "Use Ctrl or Command to select multiple options. If you also choose a field, both conditions must match."));
        dropdown(parent, "Shed field", [["", "No field condition"], ...fields.map(field => [field.name, field.label])],
            rule.field, value => {
                rule.field = value;
                rule.value = fields.find(field => field.name === value)?.choices[0]?.value || "";
                rule.values = rule.value ? [rule.value] : [];
                changed();
                renderProperties();
            });
        if (rule.field) {
            const field = fields.find(item => item.name === rule.field);
            const fieldValues = node("select", "form-select form-select-sm");
            fieldValues.multiple = true;
            fieldValues.size = 5;
            const selectedValues = rule.values || [rule.value];
            for (const choice of field?.choices || []) {
                fieldValues.append(new Option(choice.label, choice.value, false, selectedValues.includes(choice.value)));
            }
            fieldValues.addEventListener("change", () => {
                rule.values = Array.from(fieldValues.selectedOptions, item => item.value);
                rule.value = rule.values[0] || "";
                changed();
            });
            labeled(parent, "Mark when field matches any selected value", fieldValues);
            parent.append(node("p", "form-text", "Use Ctrl or Command to select multiple values."));
        }

        const check = node("input", "form-check-input");
        check.type = "checkbox";
        check.checked = rule.default;
        check.id = "buildsheet-default-" + ++fieldId;
        check.addEventListener("change", () => { rule.default = check.checked; changed(); });
        const description = node("label", "form-check-label", "Mark by default");
        description.htmlFor = check.id;
        const checkRow = node("div", "form-check my-2");
        checkRow.append(check, description);
        parent.append(checkRow);
        textInput(parent, "Selection group (optional)", rule.group, 60, value => { rule.group = value; changed(); });
        parent.append(node("p", "form-text", "Give competing choices the same group name. The first matching choice replaces the group’s default. Each group can have one default."));
    }

    function tableSettings(parent, table) {
        for (const [axis, singular] of [["rows", "Row"], ["columns", "Column"]]) {
            const details = node("details", "mb-2");
            details.append(node("summary", "fw-semibold mb-2", singular + " headings (" + table[axis].length + ")"));
            table[axis].forEach((label, index) => {
                textInput(details, singular + " " + (index + 1) + " heading", label, 120, value => {
                    table[axis][index] = value;
                    changed();
                    refreshCellOptions(byId("native-cell-select"), table);
                });
            });
            const add = button("Add " + singular, () => {
                table[axis].push(singular + " " + (table[axis].length + 1));
                changed();
                renderProperties(axis);
            });
            add.disabled = table[axis].length >= 24;
            const remove = button("Remove Last " + singular, () => {
                const i = axis === "rows" ? 0 : 1;
                const last = table[axis].length - 1;
                for (const key of Object.keys(table.cells)) {
                    if (Number(key.split(":")[i]) === last) delete table.cells[key];
                }
                if (cellKey && Number(cellKey.split(":")[i]) === last) cellKey = "";
                table[axis].pop();
                changed();
                renderProperties(axis);
            }, "danger");
            remove.disabled = table[axis].length <= 1;
            details.append(add, document.createTextNode(" "), remove);
            details.dataset.axis = axis;
            parent.append(details);
        }
        const cellSelect = labeled(parent, "Table cell to configure", node("select", "form-select form-select-sm"));
        cellSelect.id = "native-cell-select";
        cellSelect.previousElementSibling.htmlFor = cellSelect.id;
        refreshCellOptions(cellSelect, table);
        cellSelect.addEventListener("change", () => {
            cellKey = cellSelect.value;
            renderCanvas();
            renderProperties();
            byId("native-cell-select").focus();
        });
        if (!cellKey) return;
        if (table.cells[cellKey]) {
            ruleSettings(parent, table.cells[cellKey]);
            parent.append(button("Remove Cell Rule", () => {
                delete table.cells[cellKey];
                changed();
                renderProperties();
            }, "danger"));
        } else {
            parent.append(button("Add Cell Rule", () => {
                table.cells[cellKey] = markRule("filled");
                changed();
                renderProperties();
            }, "primary"));
        }
    }

    function refreshCellOptions(select, table) {
        select.replaceChildren(new Option("Choose a cell", ""));
        table.rows.forEach((row, i) => {
            table.columns.forEach((column, j) => {
                select.append(new Option((row || "Row " + (i + 1)) + " / " +
                    (column || "Column " + (j + 1)), i + ":" + j));
            });
        });
        select.value = cellKey;
    }

    function renderProperties(openAxis = "") {
        const open = new Set(Array.from(properties.querySelectorAll("details[open]"), el => el.dataset.axis));
        if (openAxis) open.add(openAxis);
        properties.replaceChildren();
        const element = elements[selected];
        if (!element) {
            properties.append(node("p", "text-muted mb-0", "Add text, a box, an option, a table, a floorplan, a dormer detail, or the logo to start."));
            return;
        }
        geometryInputs(properties, element);
        if (element.type === "floorplan") {
            properties.append(node("p", "form-text", "Saved Designer features automatically fit this box. Preview PDF with a shed serial to see its actual layout."));
        } else if (element.type === "dormer") {
            properties.append(node("p", "form-text", "The saved shed dormer automatically fits this box. Preview with a shed serial to see its actual selection; the area is blank if no dormer is assigned."));
        } else if (element.type === "logo") {
            properties.append(node("p", "form-text", "The logo fits inside this box and keeps its proportions."));
        } else {
        const label = textInput(properties, element.type === "table" ? "Corner heading" : "Text",
            element.text, element.type === "table" ? 120 : 250, value => {
                element.text = value;
                renderElementList();
                changed();
            }, element.type !== "table");
        const tokensSelect = dropdown(properties, "Insert shed value into text", [["", "Choose a shed value"],
            ...tokens.map(token => [token.token, token.label])], "", value => {
            if (!value) return;
            if (label.value.length + value.length <= label.maxLength) {
                label.setRangeText(value);
                label.dispatchEvent(new Event("input"));
            }
            tokensSelect.value = "";
            label.focus();
        });
        styleSettings(properties, element);
        if (element.type === "box") dropdown(properties, "Box style", marks.slice(1), element.style, value => {
            element.style = value;
            changed();
        });
        if (element.type === "option") ruleSettings(properties, element.rule);
        if (element.type === "table") {
            tableSettings(properties, element);
            for (const details of properties.querySelectorAll("details")) details.open = open.has(details.dataset.axis);
        }

        }
        const actions = node("div", "d-flex flex-wrap gap-2 border-top pt-3 mt-3");
        const move = (label, offset) => {
            const target = selected + offset;
            const control = button(label, () => {
                const [item] = elements.splice(selected, 1);
                elements.splice(target, 0, item);
                changed();
                selectElement(target, cellKey);
            });
            control.disabled = target < 0 || target >= elements.length;
            return control;
        };
        const duplicate = button("Duplicate Element", () => {
            if (elements.length >= 150) {
                setStatus("This layout already has 150 elements.", true);
                return;
            }
            const copy = JSON.parse(JSON.stringify(element));
            copy.x = Math.min(width - copy.w, element.x + 16);
            copy.y = Math.min(height - copy.h, element.y + 16);
            elements.splice(selected + 1, 0, copy);
            changed();
            selectElement(selected + 1);
        }, "primary");
        actions.append(move("Move Earlier", -1), move("Move Later", 1), duplicate, button("Remove Element", () => {
            elements.splice(selected, 1);
            changed();
            selectElement(Math.min(selected, elements.length - 1));
        }, "danger"));
        properties.append(actions);
    }

    function renderEditor() {
        renderElementList();
        renderProperties();
        renderCanvas();
    }

    for (const add of document.querySelectorAll("[data-add]")) {
        add.addEventListener("click", () => {
            if (elements.length >= 150) {
                setStatus("This layout already has 150 elements.", true);
                return;
            }
            const type = add.dataset.add;
            const table = type === "table";
            const offset = 24 + (elements.length % 20) * 12;
            const element = { type, text: table ? "" : names[type], x: offset, y: offset,
                w: table ? 290 : type === "box" ? 140 : 75, h: table ? 120 : type === "box" ? 26 : 20 };
            if (type === "floorplan") {
                Object.assign(element, {w: 260, h: 170});
                delete element.text;
            } else if (type === "dormer") {
                Object.assign(element, {w: 180, h: 100});
                delete element.text;
            } else if (type === "logo") {
                Object.assign(element, {w: 180, h: 61});
                delete element.text;
            } else if (table) Object.assign(element, { rows: ["Row 1", "Row 2"], columns: ["Column 1", "Column 2"], cells: {} });
            else element.font_size = 10;
            if (type === "box") element.style = "outline";
            if (type === "option") element.rule = markRule("circle");
            elements.push(element);
            changed();
            selectElement(elements.length - 1);
        });
    }

    elementSelect.addEventListener("change", () => selectElement(Number(elementSelect.value)));

    const lineDialog = byId("line-defaults");
    const widthInputs = Object.fromEntries(Object.keys(standardWidths).map(key => [key, byId(key)]));
    const resetOwn = byId("line-defaults-reset");
    // The floorplan keeps its own linework, and plain text has no lines.
    const ownWidths = () => elements.filter(element => element.stroke_width_pt !== undefined);
    byId("open-line-defaults").addEventListener("click", () => {
        for (const [key, input] of Object.entries(widthInputs)) {
            input.value = defaults[key] ?? "";
            input.placeholder = "Standard (" + standardWidths[key] + ")";
        }
        const count = ownWidths().length;
        byId("line-defaults-own").hidden = !count;
        byId("line-defaults-count").textContent = count === 1
            ? "1 element has its own line width" : count + " elements have their own line width";
        resetOwn.checked = false;
        lineDialog.showModal();
    });
    byId("cancel-line-defaults").addEventListener("click", () => lineDialog.close());
    byId("line-defaults-form").addEventListener("submit", () => {
        for (const [key, input] of Object.entries(widthInputs)) {
            if (input.value === "") delete defaults[key];
            else defaults[key] = clampWidth(input.valueAsNumber);
        }
        if (resetOwn.checked) for (const element of ownWidths()) delete element.stroke_width_pt;
        changed();
        renderProperties();
        setStatus("Line defaults changed. Save the layout to keep them.");
    });
    page.addEventListener("pointerdown", event => {
        if (event.button !== 0 || event.target.closest("button")) return;
        const target = event.target.closest(".buildsheet-element");
        if (!target) return;
        const index = Number(target.dataset.index);
        const element = elements[index];
        const scale = width / page.getBoundingClientRect().width;
        drag = { element, scale, x: event.clientX, y: event.clientY,
            left: element.x, top: element.y, id: event.pointerId };
        page.setPointerCapture(event.pointerId);
        selectElement(index);
    });
    page.addEventListener("pointermove", event => {
        if (drag?.id !== event.pointerId) return;
        const { element, scale } = drag;
        const x = Math.max(0, Math.min(width - element.w, Math.round(drag.left + (event.clientX - drag.x) * scale)));
        const y = Math.max(0, Math.min(height - element.h, Math.round(drag.top + (event.clientY - drag.y) * scale)));
        if (x === element.x && y === element.y) return;
        Object.assign(element, { x, y });
        properties.querySelector('[data-geometry="x"]').value = x;
        properties.querySelector('[data-geometry="y"]').value = y;
        changed();
    });
    page.addEventListener("lostpointercapture", () => {
        drag = null;
        renderProperties();
    });

    defaultToggle.addEventListener("change", changed);
    preview.addEventListener("submit", () => {
        preview.elements.layout_data.value = JSON.stringify(documentData());
    });
    // Resolves true only when everything on screen has been saved.
    async function saveLayout() {
        const payload = JSON.stringify({ layout_data: documentData(), is_default: defaultToggle.checked });
        save.disabled = true;
        setStatus("Saving…");
        try {
            const response = await fetch(byId("native-buildsheet").dataset.saveUrl, {
                method: "POST",
                headers: { "Content-Type": "application/json", "X-CSRFToken": preview.elements.csrfmiddlewaretoken.value },
                body: payload,
            });
            const result = await response.json();
            if (!response.ok) throw new Error(result.error || "Save failed.");
            dirty = payload !== JSON.stringify({ layout_data: documentData(), is_default: defaultToggle.checked });
            setStatus(dirty ? "Layout saved. Newer edits are unsaved." : "Layout saved.");
            return !dirty;
        } catch (error) {
            setStatus("Could not save layout. " + error.message, true);
            return false;
        } finally {
            save.disabled = false;
        }
    }
    save.addEventListener("click", saveLayout);
    window.buildsheetEditor = { isDirty: () => dirty, save: saveLayout, discard: () => { dirty = false; } };
    window.addEventListener("beforeunload", event => {
        if (dirty) event.preventDefault();
    });
    renderEditor();
})();

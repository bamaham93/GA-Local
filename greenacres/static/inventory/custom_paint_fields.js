/* Keep component identification visible only for the active custom color. */
(function () {
    function syncForm(form) {
        form.querySelectorAll("[data-custom-paint-for]").forEach(function (input) {
            const name = input.dataset.customPaintFor;
            const color = form.elements.namedItem(name);
            const visible = color && color.value === "custom";
            const wrapper = input.closest("[data-custom-paint-group]") || input.closest("p");
            if (wrapper) wrapper.hidden = !visible;
            input.disabled = !visible;
        });
    }

    function setup() {
        document.querySelectorAll("form").forEach(function (form) {
            if (!form.querySelector("[data-custom-paint-for]")) return;
            syncForm(form);
            form.addEventListener("change", function () { syncForm(form); });
            form.addEventListener("reset", function () { setTimeout(function () { syncForm(form); }, 0); });
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", setup);
    } else {
        setup();
    }
})();

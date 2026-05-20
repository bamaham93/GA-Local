(function () {
    function initTooltips(root) {
        if (!window.bootstrap || !bootstrap.Tooltip) {
            return;
        }

        (root || document).querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
            bootstrap.Tooltip.getOrCreateInstance(el);
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () {
            initTooltips(document);
        });
    } else {
        initTooltips(document);
    }

    document.body.addEventListener('htmx:afterSwap', function (event) {
        initTooltips(event.target || document);
    });
})();

document.addEventListener('DOMContentLoaded', function () {
    var btn = document.querySelector('.js-copy-shed-list-btn');
    if (!btn) return;

    btn.addEventListener('click', function () {
        var textarea = document.getElementById('inventory-only-shed-list-text');
        var showFeedback = function (success) {
            var original = btn.textContent;
            btn.textContent = success ? 'Copied!' : 'Failed';
            if (!success) {
                btn.classList.add('btn-danger');
                btn.classList.remove('btn-outline-secondary');
            }
            setTimeout(function () {
                btn.textContent = original;
                if (!success) {
                    btn.classList.remove('btn-danger');
                    btn.classList.add('btn-outline-secondary');
                }
            }, 1200);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(textarea.value)
                .then(function () { showFeedback(true); })
                .catch(function () {
                    textarea.select();
                    showFeedback(document.execCommand('copy'));
                });
        } else {
            textarea.select();
            showFeedback(document.execCommand('copy'));
        }
    });
});

document.addEventListener('DOMContentLoaded', function () {
    const btn = document.querySelector('.js-copy-shed-list-btn');
    if (!btn) return;

    btn.addEventListener('click', function () {
        const textarea = document.getElementById('inventory-only-shed-list-text');
        const showFeedback = function (success) {
            const original = btn.textContent;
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
                    // Fallback to deprecated execCommand for legacy browser support.
                    console.warn('Clipboard API unavailable; falling back to execCommand.');
                    textarea.focus();
                    textarea.select();
                    showFeedback(document.execCommand('copy'));
                });
        } else {
            // Fallback to deprecated execCommand for legacy browser support.
            console.warn('Clipboard API unavailable; falling back to execCommand.');
            textarea.focus();
            textarea.select();
            showFeedback(document.execCommand('copy'));
        }
    });
});

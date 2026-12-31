// Clipboard Lookup panel. The server finds the record and writes the text to paste;
// this reads the clipboard when the button is pressed, and copies the result.
//
// The Clipboard API needs HTTPS (or localhost) and the user's permission. Without it,
// the same panel works by pasting and copying by hand.
(() => {
  const openButton = document.getElementById('clipboard-lookup-open');
  const modalElement = document.getElementById('clipboard-lookup-modal');
  if (!openButton || !modalElement) return;

  const form = document.getElementById('clipboard-lookup-form');
  const input = document.getElementById('clipboard-lookup-input');
  const status = document.getElementById('clipboard-lookup-status');
  const result = document.getElementById('clipboard-lookup-result');
  const modal = bootstrap.Modal.getOrCreateInstance(modalElement);

  const MAX_LENGTH = 80;  // Same as clipboard_lookup.py.
  const PASTE_HELP = 'Press Ctrl+V (Cmd+V on Mac) to paste, then Enter.';
  const LOOKING_UP = 'Looking up…';
  const FORMAT_KEY = 'crosscut-clipboard-format';
  // Text read from the clipboard is only sent when it is shaped like an identifier:
  // one code, or a load such as "2027 Load #3". Anything can be typed or pasted by hand.
  const CODE = /^#?[a-z0-9][a-z0-9#&'._/-]*$/i;
  const LOAD = /^((truck\s+)?load\s*#?\s*)?(\d{4}\s*([-/]|(truck\s+)?load\s*#?)\s*)?\d+$/i;

  // Changes when the user does something newer, so a slow clipboard read is dropped.
  let turn = 0;

  const canUse = (method) =>
    window.isSecureContext && typeof navigator.clipboard?.[method] === 'function';

  function focusNext() {
    (result.querySelector('#clipboard-lookup-copy, [data-clipboard-candidate]') || input).focus();
  }

  function askForPaste(reason = '') {
    status.textContent = `${reason} ${PASTE_HELP}`.trim();
    input.focus();
  }

  function showError(message) {
    const alert = document.createElement('p');
    alert.className = 'alert alert-danger mb-0';
    alert.setAttribute('role', 'alert');
    alert.textContent = message;
    result.replaceChildren(alert);
    status.textContent = '';
  }

  async function readClipboard() {
    const mine = ++turn;
    if (!canUse('readText')) {
      askForPaste();
      return;
    }
    status.textContent = `Reading the clipboard. If your browser asks, allow it. Or: ${PASTE_HELP}`;
    let text;
    try {
      text = await navigator.clipboard.readText();
    } catch {
      if (mine === turn) askForPaste('The browser did not allow reading the clipboard.');
      return;
    }
    if (mine !== turn) return;
    text = text.trim();
    if (!text) {
      askForPaste('The clipboard has no text. Copy an identifier, or type one here.');
    } else if (text.length > MAX_LENGTH || !(CODE.test(text) || LOAD.test(text))) {
      askForPaste('The clipboard does not hold a single identifier, so nothing was looked up.');
    } else {
      input.value = text;
      form.requestSubmit();
    }
  }

  openButton.addEventListener('click', () => {
    modal.show();
    // Read during the click: browsers only allow it as part of a user action.
    readClipboard();
  });
  // Bootstrap takes focus when the panel finishes opening, which can be after the answer.
  modalElement.addEventListener('shown.bs.modal', focusNext);
  modalElement.addEventListener('hidden.bs.modal', () => {
    turn++;
    htmx.trigger(form, 'htmx:abort');
    input.value = '';
    status.textContent = '';
    result.replaceChildren();
  });
  input.addEventListener('input', () => {
    turn++;
    if (status.textContent !== LOOKING_UP) return;
    htmx.trigger(form, 'htmx:abort');
    status.textContent = '';
  });

  // Check here first, so unrelated text is never sent. Runs before HTMX sees the submit.
  modalElement.addEventListener('submit', (event) => {
    if (event.target !== form) return;
    turn++;
    const text = input.value.trim();
    let problem = '';
    if (!text) problem = 'Nothing to look up. Paste or type an identifier first.';
    else if (text.length > MAX_LENGTH || !/[\p{L}\p{N}]/u.test(text)) {
      problem = 'That does not look like one identifier. Nothing was looked up.';
    }
    if (!problem) return;
    event.preventDefault();
    event.stopPropagation();
    htmx.trigger(form, 'htmx:abort');
    showError(problem);
    input.focus();
  }, true);

  // --- Lookup requests ---

  modalElement.addEventListener('htmx:beforeRequest', () => {
    result.replaceChildren();
    status.textContent = LOOKING_UP;
  });
  modalElement.addEventListener('htmx:beforeSwap', (event) => {
    if (event.detail.xhr.status !== 200) return;  // htmx:responseError reports it.
    if (event.detail.xhr.responseText.includes('data-clipboard-result=')) return;
    // A signed-out request is redirected to the login page.
    event.detail.shouldSwap = false;
    showError('You may be signed out. Refresh the page, sign in and try again.');
  });
  modalElement.addEventListener('htmx:responseError', () => {
    showError('CrossCut could not complete the lookup. Your clipboard was not changed. Try again.');
  });
  modalElement.addEventListener('htmx:sendError', () => {
    showError('Could not reach CrossCut. Your clipboard was not changed. Check the connection and try again.');
  });
  modalElement.addEventListener('htmx:afterSwap', () => {
    status.textContent = '';
    const format = document.getElementById('clipboard-lookup-format');
    if (format) {
      const saved = savedFormat();
      if ([...format.options].some((option) => option.value === saved)) format.value = saved;
      showFormat();
    }
    focusNext();
  });

  // --- Text to paste ---

  function savedFormat() {
    try { return localStorage.getItem(FORMAT_KEY); } catch { return null; }
  }

  function showFormat() {
    const format = document.getElementById('clipboard-lookup-format');
    const output = document.getElementById('clipboard-lookup-output');
    output.value = format.selectedOptions[0].dataset.text;
    output.rows = Math.min(8, Math.max(2, output.value.split('\n').length + 1));
    copyStatus('Or select the text and press Ctrl+C (Cmd+C on Mac).');
  }

  function copyStatus(message) {
    document.getElementById('clipboard-lookup-copy-status').textContent = message;
  }

  async function copyOutput(button) {
    const output = document.getElementById('clipboard-lookup-output');
    const text = output.value;
    let copied = false;
    if (canUse('writeText')) {
      try {
        await navigator.clipboard.writeText(text);
        copied = true;
      } catch { /* Fall through to the older way. */ }
      // The panel moved on while the browser was asking.
      if (!output.isConnected || output.value !== text) return;
    }
    if (!copied) {
      // Works over plain HTTP. Leaves the text selected if it does not.
      output.focus();
      output.select();
      try { copied = document.execCommand('copy'); } catch { copied = false; }
    }
    if (copied) button.focus();
    copyStatus(copied ? 'Copied. Paste it where you need it.'
      : 'The browser did not allow copying. The text is selected: press Ctrl+C (Cmd+C on Mac).');
  }

  result.addEventListener('change', (event) => {
    if (event.target.id !== 'clipboard-lookup-format') return;
    try { localStorage.setItem(FORMAT_KEY, event.target.value); } catch { /* Not essential. */ }
    showFormat();
  });
  result.addEventListener('click', (event) => {
    const button = event.target.closest('#clipboard-lookup-copy');
    if (button) copyOutput(button);
  });
})();

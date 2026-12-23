// Auto-save for small inline forms: changing a field saves it, no Save button.
// HTMX sends the request. This file decides when a change is finished and tells
// the user whether it was stored. See docs/frontend-interactions.md for usage.
(() => {
  // dirty: edited since the last request. sent: values in the request under way.
  // rejected: typed text the server refused and that is still on screen.
  const states = new WeakMap(); // form -> {dirty, sent, rejected, typing, timer}
  const stored = new WeakMap(); // field -> last value known to be saved
  const unsettled = new Set(); // forms with changes the server has not confirmed

  function stateOf(form) {
    if (!states.has(form)) {
      states.set(form, {dirty: false, sent: null, rejected: false, typing: null, timer: 0});
    }
    return states.get(form);
  }

  const formOf = target => target.form?.matches('[data-autosave]') ? target.form : null;
  const fieldsOf = form => Array.from(form.elements).filter(field =>
    field.matches('input:not([type=hidden]), select, textarea'));
  const isToggle = field => field.matches('select, [type=checkbox]');
  const valueOf = field => field.type === 'checkbox' ? field.checked : field.value;

  function setValue(field, value) {
    if (field.type === 'checkbox') field.checked = Boolean(value);
    else field.value = value ?? '';
  }

  function storedValue(field) {
    if (stored.has(field)) return stored.get(field);
    if (field.type === 'checkbox') return field.defaultChecked;
    if (field.tagName !== 'SELECT') return field.defaultValue;
    const options = Array.from(field.options);
    return (options.find(option => option.defaultSelected) || options[0])?.value;
  }

  function report(form, message, tone = 'muted') {
    const status = form.querySelector('[data-autosave-status]');
    if (!status) return;
    status.textContent = message;
    for (const name of ['muted', 'success', 'danger']) {
      status.classList.toggle(`text-${name}`, name === tone);
    }
  }

  function settle(form) {
    const {dirty, sent, rejected} = stateOf(form);
    if (!dirty && !sent && !rejected) unsettled.delete(form);
  }

  function commit(form) {
    const state = stateOf(form);
    clearTimeout(state.timer);
    const fields = fieldsOf(form);
    // A year typed as "2" is already a valid date (0002) to the browser.
    fields.filter(field => field.type === 'date' && !field.min)
      .forEach(field => { field.min = '2000-01-01'; });
    const invalid = fields.find(field => !field.validity.valid);
    if (invalid) {
      invalid.classList.add('is-invalid');
      report(form, `Not saved. ${invalid.validationMessage}`, 'danger');
      return;
    }
    // Ask before a change that clearing the field again would not undo.
    let declined = false;
    for (const field of fields) {
      const question = field.dataset.autosaveConfirm;
      if (!question || !valueOf(field) || storedValue(field) || state.sent?.get(field)) continue;
      if (window.confirm(question)) continue;
      setValue(field, storedValue(field));
      declined = true;
    }
    if (declined && fields.every(field => valueOf(field) === storedValue(field))) {
      state.dirty = state.rejected = false;
      report(form, 'Not changed');
      settle(form);
      return;
    }
    // Without HTMX (its CDN is unreachable) a normal submission still saves.
    if (window.htmx) htmx.trigger(form, 'autosave');
    else form.submit();
  }

  // Going Back can restore entries that differ from the page source, so remember
  // what was on screen before the first edit rather than the original markup.
  document.addEventListener('focusin', event => {
    const form = formOf(event.target);
    if (!form) return;
    for (const field of fieldsOf(form)) {
      if (!stored.has(field)) stored.set(field, valueOf(field));
    }
  });

  document.addEventListener('keydown', event => {
    const form = formOf(event.target);
    if (!form) return;
    if (event.key === 'Enter' && event.target.matches('input')) {
      event.preventDefault();
      if (stateOf(form).dirty || stateOf(form).rejected) commit(form);
    } else if (event.key !== 'Tab') {
      stateOf(form).typing = event.target;
    }
  });
  document.addEventListener('pointerdown', event => {
    const form = formOf(event.target);
    if (form) stateOf(form).typing = null;
  });

  document.addEventListener('input', event => {
    const form = formOf(event.target);
    if (!form) return;
    stateOf(form).dirty = true;
    unsettled.add(form);
    event.target.classList.remove('is-invalid');
    report(form, 'Editing…');
  });

  document.addEventListener('change', event => {
    const form = formOf(event.target);
    if (!form) return;
    const state = stateOf(form);
    if (!state.dirty) return;
    if (state.typing !== event.target) {
      commit(form);
    } else if (event.target.tagName === 'SELECT') {
      // Arrow keys change a closed select one option at a time.
      clearTimeout(state.timer);
      state.timer = setTimeout(commit, 800, form);
    } else if (event.target.type !== 'date') {
      commit(form);
    } // A date fires change for every part typed. Wait for Enter or for focus to leave.
  });

  document.addEventListener('focusout', event => {
    const form = formOf(event.target);
    // Switching windows also fires focusout, but the field keeps focus.
    if (!form || document.activeElement === event.target) return;
    const state = stateOf(form);
    state.typing = null;
    if (state.dirty || event.target.validity.badInput) commit(form);
  });

  document.addEventListener('submit', event => {
    if (!event.target.matches('[data-autosave]')) return;
    event.preventDefault();
    commit(event.target);
  });

  document.addEventListener('htmx:configRequest', event => {
    const form = event.target;
    if (!form.matches?.('[data-autosave]')) return;
    event.detail.headers.Accept = 'application/json';
    // A queued request reads the form now, so it carries every edit made so far.
    const state = stateOf(form);
    state.sent = new Map(fieldsOf(form).map(field => [field, valueOf(field)]));
    state.dirty = state.rejected = false;
    unsettled.add(form);
    report(form, 'Saving…');
  });

  function readResult(xhr) {
    const unconfirmed = 'Could not confirm the change. Check your connection and sign-in.';
    if (xhr.status === 404) return {error: 'No longer available. Refresh the page.'};
    if (xhr.status === 403) return {error: 'Not allowed. Refresh the page and try again.'};
    // An expired session answers with the login page, which must not count as saved.
    if (!xhr.getResponseHeader('Content-Type')?.includes('application/json')) {
      return {error: unconfirmed};
    }
    const data = JSON.parse(xhr.responseText);
    return xhr.status < 400 ? data : {error: data.message || unconfirmed};
  }

  document.addEventListener('htmx:afterRequest', event => {
    const form = event.target;
    if (!form.matches?.('[data-autosave]')) return;
    const state = stateOf(form);
    const {sent} = state;
    state.sent = null;
    const changed = Array.from(sent.keys()).filter(field => sent.get(field) !== storedValue(field));
    const result = readResult(event.detail.xhr);

    if (result.error) {
      for (const field of changed) {
        if (valueOf(field) !== sent.get(field)) continue;
        // A list or checkbox must not keep showing a choice that was not stored.
        // Typed text stays so it can be corrected.
        if (isToggle(field)) {
          setValue(field, storedValue(field));
        } else {
          field.classList.add('is-invalid');
          state.rejected = true;
        }
      }
      report(form, `Not saved. ${result.error}`, 'danger');
      settle(form);
      return;
    }

    for (const [field, value] of sent) {
      stored.set(field, value);
      field.classList.remove('is-invalid');
    }
    // Show what the server stored, unless the user has already changed it again.
    for (const [name, value] of Object.entries(result.values)) {
      const field = form.elements.namedItem(name);
      if (!field || valueOf(field) !== sent.get(field)) continue;
      setValue(field, value);
      stored.set(field, valueOf(field));
    }
    if (!state.dirty) report(form, 'Saved', 'success');
    settle(form);
    htmx.trigger(form, 'autosave:saved', {changed: changed.map(field => field.name)});
  });

  window.addEventListener('beforeunload', event => {
    if (!Array.from(unsettled).some(form => form.isConnected)) return;
    event.preventDefault();
    event.returnValue = true;
  });
})();

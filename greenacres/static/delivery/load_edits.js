// Keep editors outside the replaced plan so a response cannot overwrite the next keystroke.
(() => {
  const byId = id => document.getElementById(id);
  const csrf = document.querySelector('[name="csrfmiddlewaretoken"]').value;
  const height = byId('shed-height-override-form');
  const defaults = document.querySelector('#load-visualization-defaults-modal form');
  let queue = Promise.resolve();
  let pending = 0;

  function report(target, message, failed = false) {
    target.textContent = message;
    target.classList.toggle('text-danger', failed);
    target.classList.toggle('text-muted', !failed);
  }

  async function refresh(shared) {
    const url = new URL(location.pathname, location.origin);
    if (!shared) url.searchParams.set('panel', 'visualization');
    const response = await fetch(url, {cache: 'no-store'});
    if (!response.ok || response.redirected) throw new Error();
    const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
    const id = shared ? 'deck-panels' : 'load-plan';
    const next = doc.getElementById(id);
    if (!next) throw new Error();
    for (const details of next.querySelectorAll('details[id]')) {
      details.open = Boolean(byId(details.id)?.open);
    }
    if (shared) byId('height-profiles').replaceWith(doc.getElementById('height-profiles'));
    byId(id).replaceWith(next);
    initLoadVisualization();
    htmx.process(next);
  }

  // Serialize writes and redraws. A slow response must never replace a newer plan.
  function save(url, body, shared = false) {
    pending++;
    const task = queue.then(async () => {
      const response = await fetch(url, {
        method: 'POST', headers: {'X-CSRFToken': csrf, Accept: 'application/json'}, body
      });
      if (response.status === 409) {
        await refresh(false);
        throw new Error('The deck changed. Check the new order and try again.');
      }
      if (response.redirected || !response.headers.get('Content-Type')?.includes('application/json')) {
        throw new Error('Could not confirm the change. Check your connection and sign-in.');
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.message || 'Change rejected. Check the values.');
      try {
        await refresh(shared);
      } catch {
        throw new Error('Saved, but the diagram could not update. Check the plan before loading.');
      }
    }).finally(() => { pending--; });
    queue = task.catch(() => {});
    return task;
  }

  async function changePosition(control, values) {
    const panel = byId('shed-positions');
    if (panel.inert) return;
    panel.inert = true;
    report(byId('shed-plan-status'), 'Saving…');
    try {
      await save(control.dataset.url, new URLSearchParams(values));
      report(byId('shed-plan-status'), 'Saved');
      const replacement = byId(control.id);
      if (replacement) {
        (replacement.disabled ? replacement.closest('li') : replacement).focus({preventScroll: true});
      }
    } catch (error) {
      panel.inert = false;
      if (control.tagName === 'SELECT') control.value = control.dataset.saved;
      report(byId('shed-plan-status'), error.message, true);
    }
  }

  document.addEventListener('click', event => {
    const button = event.target.closest('#shed-positions button[data-direction]');
    if (!button) return;
    const {deck, direction, neighbor} = button.dataset;
    changePosition(button, {deck, direction, neighbor});
  });
  // Each clamp choice is saved with the suggestion that was on screen (load_clamps.js).
  const saveClamps = (select, note = '') => changePosition(select, {
    clamps: select.value, note, conditions: select.dataset.conditions,
    suggestion: select.dataset.suggestion || '', suggestion_reason: select.dataset.suggestionReason || ''
  });
  const reasonForm = select => select.parentElement.querySelector('[data-clamp-reason]');
  document.addEventListener('change', event => {
    const select = event.target;
    if (!select.matches('#shed-positions select')) return;
    const form = reasonForm(select);
    form.hidden = !(select.value === 'no' && select.dataset.suggestion === 'required');
    if (form.hidden) saveClamps(select);
    else form.elements.note.focus();
  });
  document.addEventListener('submit', event => {
    const form = event.target.closest('[data-clamp-reason]');
    if (!form) return;
    event.preventDefault();
    saveClamps(byId('clamp-' + form.dataset.clampReason), form.elements.note.value.trim());
  });
  document.addEventListener('click', event => {
    const keep = event.target.closest('[data-clamp-keep]');
    const cancel = event.target.closest('[data-clamp-cancel]');
    if (cancel) {
      const form = cancel.closest('form');
      const select = byId('clamp-' + form.dataset.clampReason);
      select.value = select.dataset.saved;
      form.hidden = true;
      select.focus();
    } else if (keep) {
      const select = byId('clamp-' + keep.dataset.clampKeep);
      select.value = select.dataset.saved;
      select.dispatchEvent(new Event('change', {bubbles: true}));
    }
  });

  function autosave(form) {
    const modal = form.closest('.modal');
    const status = form.querySelector('[role=status]');
    let timer, dirty = false, busy = false, closing = false, saved;
    function schedule() {
      dirty = true;
      report(status, 'Editing…');
      clearTimeout(timer);
      timer = setTimeout(flush, 500);
    }
    async function flush() {
      clearTimeout(timer);
      if (busy || !dirty) return;
      if (!form.checkValidity()) {
        report(status, 'Check the highlighted fields. Changes are pending.', true);
        if (closing) form.reportValidity();
        closing = false;
        return;
      }
      dirty = false;
      busy = true;
      report(status, 'Saving…');
      try {
        const submitted = new FormData(form);
        await save(form.action, submitted);
        saved = submitted;
        busy = false;
        if (dirty) return flush();
        discard.hidden = true;
        report(status, 'Saved');
        if (closing) bootstrap.Modal.getInstance(modal).hide();
      } catch (error) {
        busy = false;
        closing = false;
        if (dirty) return flush();
        dirty = true;
        report(status, error.message || 'Could not save. Check the values and try again.', true);
        form.querySelector('.discard-edits').hidden = false;
      }
    }
    const discard = document.createElement('button');
    discard.type = 'button';
    discard.className = 'btn btn-sm btn-outline-danger discard-edits';
    discard.textContent = 'Discard unsaved edits';
    discard.hidden = true;
    status.after(discard);
    discard.addEventListener('click', () => {
      if (busy) return;
      clearTimeout(timer);
      dirty = false;
      for (const [name, value] of saved) form.elements[name].value = value;
      bootstrap.Modal.getInstance(modal).hide();
    });
    modal.addEventListener('show.bs.modal', () => {
      dirty = busy = closing = false;
      saved = new FormData(form);
      discard.hidden = true;
      report(status, 'Changes save automatically');
    });
    form.addEventListener('input', () => {
      discard.hidden = false;
      schedule();
    });
    form.addEventListener('submit', event => {
      event.preventDefault();
      flush();
    });
    modal.addEventListener('hide.bs.modal', event => {
      if (!dirty && !busy) return;
      event.preventDefault();
      closing = true;
      flush();
    });
    window.addEventListener('beforeunload', event => {
      if (!dirty && !busy && !pending) return;
      event.preventDefault();
      event.returnValue = true;
    });
    return schedule;
  }
  autosave(defaults);
  const scheduleHeight = autosave(height);
  byId('use-height-estimate').addEventListener('click', () => {
    height.elements.height_feet.value = '';
    height.elements.height_inches.value = '';
    height.elements.height_override_note.value = '';
    scheduleHeight();
  });

  const trailerForm = byId('trailer-form');
  const trailerModal = bootstrap.Modal.getOrCreateInstance(byId('trailer-modal'));
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-trailer-action]');
    if (!button) return;
    const edit = button.dataset.trailerAction === 'edit';
    const select = byId('load-trailer');
    byId('trailer-title').textContent = edit ? 'Edit fifth-wheel trailer' : 'New fifth-wheel trailer';
    trailerForm.elements.profile_id.value = edit ? select.value : '';
    trailerForm.elements.namedItem('name').value = edit ? select.selectedOptions[0].text : '';
    for (const deck of JSON.parse(byId('load-visualization-data').textContent).decks) {
      trailerForm.elements[deck.name + '_length_ft'].value = deck.length;
      trailerForm.elements[deck.name + '_height_inches'].value = deck.height_inches;
    }
    report(trailerForm.querySelector('[role=status]'), '');
    trailerModal.show();
  });
  document.addEventListener('change', async event => {
    const select = event.target;
    if (select.id !== 'load-trailer') return;
    select.disabled = true;
    report(byId('trailer-status'), 'Switching…');
    try {
      await save(select.dataset.url, new URLSearchParams({action: 'select', profile_id: select.value}), true);
      report(byId('trailer-status'), 'Trailer changed');
    } catch (error) {
      select.disabled = false;
      select.selectedIndex = Array.from(select.options).findIndex(option => option.defaultSelected);
      report(byId('trailer-status'), error.message, true);
    }
  });
  trailerForm.addEventListener('submit', async event => {
    event.preventDefault();
    const status = trailerForm.querySelector('[role=status]');
    const submit = trailerForm.querySelector('button[type=submit]');
    submit.disabled = true;
    report(status, 'Saving…');
    try {
      await save(trailerForm.getAttribute('action'), new FormData(trailerForm), true);
      trailerModal.hide();
      report(byId('trailer-status'), 'Trailer saved');
    } catch (error) {
      report(status, error.message, true);
    } finally {
      submit.disabled = false;
    }
  });

  // The two shared forms change every load. Apply each group as a single validated edit.
  const style = byId('height-profile-style');
  const width = byId('height-profile-width');
  function fillProfile() {
    const row = Array.from(byId('height-profiles').rows).find(row =>
      row.dataset.style === style.value && row.dataset.width === width.value);
    byId('height-profile-feet').value = row?.dataset.feet ?? '';
    byId('height-profile-inches').value = row?.dataset.inches ?? '0';
  }
  style.addEventListener('change', fillProfile);
  width.addEventListener('change', fillProfile);
  document.querySelectorAll('#height-settings-modal form').forEach(form => {
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const status = form.querySelector('[role=status]');
      const button = form.querySelector('[type=submit]');
      button.disabled = true;
      report(status, 'Applying…');
      try {
        await save(form.action, new FormData(form), true);
        report(status, 'Applied to all loads');
      } catch (error) {
        report(status, error.message, true);
      } finally {
        button.disabled = false;
      }
    });
  });
})();

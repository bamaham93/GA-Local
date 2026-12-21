(() => {
  const one = (selector, root = document) => root.querySelector(selector);
  const all = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const headers = {'X-Requested-With': 'XMLHttpRequest'};
  const modal = one('#extra-load-item-plan-modal');
  const sheet = one('#extra-sheet');
  const form = one('#extra-action');
  const search = one('#extra-search');
  const filter = one('#extra-filter');
  const expanded = new Set(['unassigned']);
  let busy = false;
  let timer;

  function setupEditor() {
    const editor = one('#extra-editor');
    if (!editor) return;
    const loads = JSON.parse(one('#shed-loads', editor).textContent);
    const {load, contained_in_sheds: sheds} = editor.elements;
    function syncSheds() {
      for (const option of sheds.options) {
        option.hidden = String(loads[option.value]) !== load.value;
        if (option.hidden) option.selected = false;
      }
      sheds.parentElement.hidden = !load.value || !one('option:not([hidden])', sheds);
    }
    load.addEventListener('change', syncSheds);
    syncSheds();
  }
  setupEditor();
  if (!form) return;

  function feedback(message, failed = false) {
    const box = one('#extra-feedback');
    box.textContent = message;
    box.classList.toggle('alert-danger', failed);
    box.classList.toggle('alert-success', !failed);
    box.hidden = false;
    clearTimeout(timer);
    timer = setTimeout(() => { box.hidden = true; }, failed ? 7000 : 3500);
  }

  function selection() {
    return all('[data-select-item]:checked').filter(el => !el.closest('[hidden]'));
  }
  function updateBulk() {
    if (!search) return;
    const count = selection().length;
    one('#extra-bulk').hidden = !count;
    one('#selected-count').textContent = count + ' selected';
  }
  function filterRows() {
    if (!search) return;
    const term = search.value.toLowerCase().trim();
    let matched = 0;
    for (const section of all('[data-group]')) {
      const group = section.dataset.group;
      const active = ['assigned', 'unassigned'].includes(group);
      const eligible = !filter.value || group === filter.value ||
        (filter.value === 'open' && active) || (filter.value === 'attention' && group === 'assigned');
      let count = 0;
      for (const row of all('[data-extra-row]', section)) {
        row.hidden = !eligible || (filter.value === 'attention' && !row.dataset.attentionRow) ||
          !row.textContent.toLowerCase().includes(term);
        if (!row.hidden) count++;
        else if (one('[data-select-item]', row)) one('[data-select-item]', row).checked = false;
      }
      matched += count;
      const filtering = Boolean(term || filter.value);
      section.hidden = filtering && !count;
      const panel = one('.accordion-collapse', section);
      const show = filtering || expanded.has(group);
      panel.classList.toggle('show', show);
      const button = one('.accordion-button', section);
      button.classList.toggle('collapsed', !show);
      button.setAttribute('aria-expanded', String(show));
      one('.badge', button).textContent = count;
      const checkbox = one('[data-select-group]', section);
      if (checkbox) checkbox.checked = false;
    }
    one('#no-matches').hidden = Boolean(matched) || !(term || filter.value);
    updateBulk();
  }
  function filterCargo() {
    const input = one('#cargo-search');
    if (!input) return;
    const query = input.value.toLowerCase().trim();
    for (const el of all('[data-candidate]')) el.hidden = !el.textContent.toLowerCase().includes(query);
    if (query) one('#other-extras').open = Boolean(one('#other-extras [data-candidate]:not([hidden])'));
  }
  search?.addEventListener('input', filterRows);
  filter?.addEventListener('change', filterRows);
  document.addEventListener('input', e => {
    if (e.target.id === 'cargo-search') filterCargo();
  });
  document.addEventListener('change', e => {
    if (e.target.matches('[data-select-group]')) {
      for (const el of all('tr:not([hidden]) [data-select-item]', e.target.closest('table'))) el.checked = e.target.checked;
    }
    if (e.target.matches('[data-select-group],[data-select-item]')) updateBulk();
  });
  for (const type of ['shown.bs.collapse', 'hidden.bs.collapse']) {
    document.addEventListener(type, e => {
      const group = e.target.closest('[data-group]')?.dataset.group;
      if (group) type.startsWith('shown') ? expanded.add(group) : expanded.delete(group);
    });
  }
  filterRows();

  async function refresh(message) {
    const workspace = one('#extra-workspace');
    if (!workspace) {
      const query = one('#cargo-search')?.value || '';
      document.addEventListener('htmx:afterSwap', () => {
        if (one('#cargo-search')) {
          one('#cargo-search').value = query;
          filterCargo();
        }
      }, {once: true});
      document.dispatchEvent(new CustomEvent('extra-load-item:assigned'));
    } else {
      const response = await fetch(location.href, {headers});
      const replacement = new DOMParser().parseFromString(await response.text(), 'text/html').querySelector('#extra-workspace');
      if (!response.ok || !replacement) throw new Error('Saved. Refresh to see the updated items.');
      workspace.replaceWith(replacement);
      filterRows();
    }
    feedback(message);
  }

  async function openEditor(url) {
    const response = await fetch(url, {headers});
    const html = await response.text();
    if (!response.ok || response.redirected || !html.includes('id="extra-editor"')) throw new Error('Cannot open the editor. Refresh and sign in again.');
    one('#extra-content').innerHTML = html;
    setupEditor();
    sheet.showModal();
    sheet.scrollTop = 0;
    one('#extra-editor [name=name]').focus();
  }

  async function submit(target, data) {
    if (busy) return;
    busy = true;
    try {
      const response = await fetch(target.action, {method: 'POST', headers, body: data});
      if (response.redirected) throw new Error('Session expired. Sign in and try again.');
      if (!response.headers.get('Content-Type')?.includes('application/json')) {
        if (target !== form && response.ok) {
          one('#extra-content').innerHTML = await response.text();
          setupEditor();
          one('#extra-content .errorlist')?.scrollIntoView({block:'center'});
          return;
        }
        throw new Error('Could not save. Check the destination and refresh.');
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Unable to save the change.');
      target.closest('dialog')?.close();
      await refresh(result.message);
    } catch (error) {
      const dialog = target.closest('dialog[open]');
      if (dialog) {
        const alert = one('[role=alert]', dialog) || document.createElement('div');
        alert.setAttribute('role','alert');
        alert.className = 'alert alert-danger';
        alert.textContent = error.message;
        target.prepend(alert);
        dialog.scrollTop = 0;
      } else feedback(error.message, true);
    } finally {
      busy = false;
    }
  }

  let operation;
  const titles = {move:'Choose a load', receive:'Mark received', reopen:'Undo receipt',
    unassign:'Return to unassigned', cancel:'Cancel item', restore:'Restore item'};
  function perform(loadId) {
    const data = new FormData(form);
    data.set('action', operation.action);
    for (const value of operation.items) data.append('items', value);
    if (loadId) data.set('load_id', loadId);
    submit(form, data);
  }
  function filterLoads() {
    const term = one('#find-load').value.toLowerCase().trim();
    for (const button of all('[data-load-id]', form)) {
      button.hidden = !button.textContent.toLowerCase().includes(term);
      button.disabled = button.dataset.loadId === operation.current;
    }
  }
  one('#find-load').addEventListener('input', filterLoads);
  function start(button) {
    if (busy) return;
    form.reset();
    one('[role=alert]', form)?.remove();
    const row = button.closest('[data-item-id]')?.dataset;
    const action = button.dataset.task;
    const items = row ? [row.itemId + ':' + row.version] : selection().map(el => el.value);
    if (!items.length) return;
    operation = {action, items, current:row?.current, here:button.dataset.here};
    if (operation.here && !row.current) return perform(operation.here);
    const choose = action === 'move' && !operation.here;
    one('#extra-operation').textContent = operation.here ? 'Move to this load' : titles[action];
    const warn = ['move','unassign','cancel'].includes(action) && (!row || row.packed || operation.here);
    one('#extra-summary').textContent = (row?.label || items.length + ' items') +
      (warn ? ' · Changing loads clears any previous shed placement.' : '');
    one('#extra-targets').hidden = !choose;
    one('#extra-confirm').hidden = choose;
    filterLoads();
    modal.showModal();
    if (choose) one('#find-load').focus();
  }
  document.addEventListener('submit', e => {
    if (e.target === form) {
      e.preventDefault();
      if (!one('#extra-confirm').hidden) perform(operation.here);
    } else if (sheet.contains(e.target)) {
      e.preventDefault();
      submit(e.target, new FormData(e.target));
    }
  });
  document.addEventListener('click', async e => {
    const button = e.target.closest('button,a');
    if (!button) return;
    if (button.matches('[data-extra-edit]') && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      try { await openEditor(button.href); } catch (error) { feedback(error.message, true); }
    } else if (button.matches('[data-dismiss-extra]')) button.closest('dialog').close();
    else if (button.matches('[data-task]')) start(button);
    else if (button.matches('[data-load-id]') && form.contains(button)) perform(button.dataset.loadId);
    else if (button.matches('[data-attention]')) { filter.value = 'attention'; filterRows(); }
    else if (button.matches('[data-copy-po]')) {
      try {
        await navigator.clipboard.writeText(one('#po-text').textContent);
        feedback('PO copied.');
      } catch {
        window.getSelection().selectAllChildren(one('#po-text'));
        feedback('PO selected. Use Copy to finish.');
      }
    }
  });
})();

// The email builder. Everything is kept in `state`; each change redraws from it.
const data = JSON.parse(document.getElementById('builder-data').textContent);
const parts = new Map(data.parts.map((part) => [part.key, part]));
const $ = (id) => document.getElementById(id);
const token = $('builder-csrf').querySelector('input').value;
let state = data.state;
let saved = JSON.stringify(state);
let lastField = null; // where a fill-in goes
let drag = null; // { move: index } or { add: section }
let previewTimer = null;
let previewCount = 0;

/** Build an element. Text is always set as text, never as HTML. */
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== 'list') node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}

const newSection = (part) => ({ id: null, kind: part ? 'part' : 'text', part: part || '', heading: '', text: '', everyone: true, categories: [] });
const label = (section) => (section.kind === 'text' ? 'Text' : parts.get(section.part)?.label || 'No longer available');
const audience = () => data.categories.filter((item) => state.categories.includes(item.id));

function changed() {
  const dirty = JSON.stringify(state) !== saved;
  $('save-email').textContent = dirty ? 'Save changes' : 'Saved';
  $('test-email').querySelector('button').title = dirty ? 'Tests the saved version' : '';
  clearTimeout(previewTimer);
  previewTimer = setTimeout(preview, 400);
}

function say(kind, lines) {
  const box = $('builder-status');
  box.replaceChildren();
  if (!lines.length) return;
  box.append(el('div', { className: `alert alert-${kind} mb-0` }, ...(lines.length === 1 ? [lines[0]] : [el('ul', { className: 'mb-0' }, ...lines.map((line) => el('li', {}, line)))])));
  if (kind !== 'success') box.scrollIntoView({ block: 'center' });
}

function chip(text, checked, onchange, name) {
  const input = el('input', { type: 'checkbox', checked, onchange: (event) => onchange(event.target.checked) });
  if (name) input.setAttribute('aria-label', name);
  return el('label', { className: 'builder-chip' }, input, text);
}

function toggle(list, id, on) {
  return on ? [...new Set([...list, id])] : list.filter((item) => item !== id);
}

function drawAudience(section, number) {
  const row = el('div', { className: 'builder-audience', role: 'group' });
  row.setAttribute('aria-label', `Who gets section ${number}`);
  row.append(chip('Everyone', section.everyone, (on) => {
    section.everyone = on;
    if (on) section.categories = [];
    draw();
  }));
  for (const item of audience()) {
    row.append(chip(item.name, !section.everyone && section.categories.includes(item.id), (on) => {
      section.categories = toggle(section.everyone ? [] : section.categories, item.id, on);
      section.everyone = false;
      draw();
    }));
  }
  if (!section.everyone && !section.categories.length) row.append(el('span', { className: 'text-danger small align-self-center' }, 'Choose who gets this'));
  return row;
}

function move(from, to) {
  if (to < 0 || to >= state.sections.length) return;
  state.sections.splice(to, 0, ...state.sections.splice(from, 1));
  draw();
}

function drawSection(section, index) {
  const number = index + 1;
  const part = parts.get(section.part);
  const item = el('li', { className: 'builder-section' });
  // Not a <button>: Firefox will not start a drag from one.
  const handle = el('span', { role: 'button', tabIndex: 0, className: 'builder-handle', title: 'Drag to move' }, '⠿');
  handle.setAttribute('aria-label', `Move section ${number}. Use the up and down arrow keys.`);
  handle.addEventListener('keydown', (event) => {
    const step = { ArrowUp: -1, ArrowDown: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    move(index, index + step);
    document.querySelectorAll('.builder-handle')[Math.min(Math.max(index + step, 0), state.sections.length - 1)]?.focus();
  });
  // Only the handle starts a drag, so text can still be selected with the mouse.
  handle.addEventListener('pointerdown', () => { item.draggable = true; });
  item.addEventListener('dragstart', (event) => {
    drag = { move: index };
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', String(index));
    item.classList.add('dragging');
  });
  item.addEventListener('dragend', () => { drag = null; draw(); });
  const button = (text, name, onclick, disabled = false) => {
    const node = el('button', { type: 'button', className: 'btn btn-sm btn-outline-secondary', onclick, disabled }, text);
    node.setAttribute('aria-label', name);
    return node;
  };
  item.append(el('div', { className: 'd-flex align-items-center gap-2 mb-2' }, handle,
    el('strong', { className: 'me-auto' }, label(section), part?.file ? el('span', { className: 'badge text-bg-light border ms-2' }, 'Attachment') : ''),
    button('↑', `Move section ${number} up`, () => move(index, index - 1), index === 0),
    button('↓', `Move section ${number} down`, () => move(index, index + 1), index === state.sections.length - 1),
    button('Remove', `Remove section ${number}`, () => { state.sections.splice(index, 1); draw(); })));
  const field = (name, node) => {
    node.value = section[name];
    node.className = 'form-control mb-2';
    node.setAttribute('aria-label', `${name === 'text' ? 'Text' : 'Heading'} of section ${number}`);
    node.dataset.fillable = '';
    node.addEventListener('input', () => { section[name] = node.value; changed(); });
    item.append(node);
  };
  if (!part?.file) field('heading', el('input', { maxLength: 120, placeholder: part ? `Heading (${part.label})` : 'Heading (optional)' }));
  if (section.kind === 'text') field('text', el('textarea', { rows: 3, placeholder: 'Write something' }));
  else item.append(el('p', { className: 'small text-muted mb-0' }, part?.help || 'Remove this section.'));
  item.append(drawAudience(section, number));
  return item;
}

function draw() {
  $('sections').replaceChildren(...state.sections.map(drawSection));
  $('no-sections').hidden = state.sections.length > 0;
  $('email-categories').replaceChildren(...data.categories.map((item) => chip(item.name, state.categories.includes(item.id), (on) => {
    state.categories = toggle(state.categories, item.id, on);
    // A section cannot go to a category the email does not go to.
    if (!on) for (const section of state.sections) section.categories = toggle(section.categories, item.id, false);
    draw();
  })));
  const reach = audience().map((item) => `${item.name}: ${item.people.join(', ') || 'no one yet'}`);
  if (data.direct) reach.unshift(`${data.direct} always gets the sections marked Everyone`);
  $('email-reach').textContent = reach.length ? `${reach.join('. ')}.` : 'Choose at least one category.';
  const chosen = $('preview-as').value;
  $('preview-as').replaceChildren(...(data.direct ? [el('option', { value: '' }, data.direct)] : []),
    ...audience().map((item) => el('option', { value: String(item.id) }, item.name)));
  if ([...$('preview-as').options].some((option) => option.value === chosen)) $('preview-as').value = chosen;
  changed();
}

const post = (url) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token }, body: JSON.stringify(state) });

async function preview() {
  const mine = ++previewCount;
  const problem = (text) => { $('preview-subject').textContent = text; $('preview-files').textContent = ''; $('preview-frame').srcdoc = ''; };
  try {
    const response = await post(`${data.urls.preview}?as=${encodeURIComponent($('preview-as').value)}`);
    const reply = await response.json();
    if (mine !== previewCount) return; // a newer change is on its way
    if (reply.problems) { problem(reply.problems[0]); return; }
    if (reply.empty) { problem('They get nothing, so no email is sent to them.'); return; }
    $('preview-subject').replaceChildren(el('strong', {}, 'Subject: '), reply.subject);
    $('preview-files').textContent = reply.files.length ? `Attached: ${reply.files.join(', ')}` : 'No attachments';
    $('preview-frame').srcdoc = reply.html;
  } catch (error) {
    console.error(error);
    if (mine === previewCount) problem('The preview could not be loaded.');
  }
}

async function save() {
  const button = $('save-email');
  button.disabled = true;
  try {
    const response = await post(data.urls.save);
    const reply = await response.json();
    if (reply.problems) { say('warning', reply.problems); return; }
    state = reply.state;
    saved = JSON.stringify(state);
    draw();
    say('success', [state.enabled ? 'Saved. This email is on.' : 'Saved. This email is off, so it sends nothing.']);
  } catch (error) {
    console.error(error);
    say('danger', ['CrossCut could not be reached, so this was not saved.']);
  } finally {
    button.disabled = false;
  }
}

// --- Dropping: one handler for moving a section and for adding one ---
const list = $('sections');
const clearMarks = () => {
  for (const node of list.children) node.classList.remove('drop-before', 'drop-after');
  $('no-sections').classList.remove('drop-here');
};
function dropIndex(y) {
  const nodes = [...list.children];
  const at = nodes.findIndex((node) => { const box = node.getBoundingClientRect(); return y < box.top + box.height / 2; });
  return at === -1 ? nodes.length : at;
}
for (const zone of [list, $('no-sections')]) {
  zone.addEventListener('dragover', (event) => {
    if (!drag) return;
    event.preventDefault();
    clearMarks();
    const at = dropIndex(event.clientY);
    if (!list.children.length) $('no-sections').classList.add('drop-here');
    else if (at < list.children.length) list.children[at].classList.add('drop-before');
    else list.lastElementChild.classList.add('drop-after');
  });
  zone.addEventListener('dragleave', (event) => { if (!zone.contains(event.relatedTarget)) clearMarks(); });
  zone.addEventListener('drop', (event) => {
    if (!drag) return;
    event.preventDefault();
    let at = dropIndex(event.clientY);
    if (drag.add) state.sections.splice(at, 0, drag.add);
    else {
      const [section] = state.sections.splice(drag.move, 1);
      if (drag.move < at) at -= 1;
      state.sections.splice(at, 0, section);
    }
    drag = null;
    draw();
  });
}

function choice(name, help, make) {
  const add = el('button', { type: 'button', className: 'btn btn-sm btn-outline-success', onclick: () => { state.sections.push(make()); draw(); list.lastElementChild.scrollIntoView({ block: 'nearest' }); } }, 'Add');
  add.setAttribute('aria-label', `Add ${name}`);
  const node = el('div', { className: 'builder-choice', draggable: true }, el('div', {}, el('strong', {}, name), el('div', { className: 'small text-muted' }, help)), add);
  node.addEventListener('dragstart', (event) => {
    drag = { add: make() };
    event.dataTransfer.effectAllowed = 'copyMove';
    event.dataTransfer.setData('text/plain', name);
  });
  node.addEventListener('dragend', () => { drag = null; clearMarks(); });
  return node;
}
$('palette').append(choice('Text', 'Your own wording.', () => newSection('')),
  ...data.parts.map((part) => choice(part.label, part.help, () => newSection(part.key))));

// --- Fill-ins ---
document.addEventListener('focusin', (event) => { if (event.target.matches?.('[data-fillable]')) lastField = event.target; });
$('fill-ins').append(...data.fillIns.map((item) => el('button', {
  type: 'button', className: 'btn btn-sm btn-outline-secondary',
  onclick: () => {
    const field = lastField?.isConnected ? lastField : $('email-subject');
    field.setRangeText(`{{${item.key}}}`, field.selectionStart, field.selectionEnd, 'end');
    field.dispatchEvent(new Event('input', { bubbles: true }));
    field.focus();
  },
}, item.label)));

$('email-name').value = state.name;
$('email-subject').value = state.subject;
$('email-enabled').checked = state.enabled;
$('email-name').addEventListener('input', (event) => { state.name = event.target.value; changed(); });
$('email-subject').addEventListener('input', (event) => { state.subject = event.target.value; changed(); });
$('email-enabled').addEventListener('change', (event) => { state.enabled = event.target.checked; changed(); });
$('preview-as').addEventListener('change', preview);
$('save-email').addEventListener('click', save);
window.addEventListener('beforeunload', (event) => { if (JSON.stringify(state) !== saved) event.preventDefault(); });
draw();

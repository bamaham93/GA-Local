// The send pages: leaving people out, adding one-time recipients, and drawing the sheds for the Loading Brief.
import { drawLoad, within } from '../delivery/load_pictures.js';

const form = document.getElementById('send-built-email');
const send = form.querySelector('[data-send]');
const rows = document.getElementById('one-offs');
let next = 0;

document.getElementById('add-one-off')?.addEventListener('click', () => {
  const row = document.getElementById('one-off-row').content.cloneNode(true).firstElementChild;
  for (const input of row.querySelectorAll('[data-name]')) input.name = `extra-${next}-${input.dataset.name}`;
  next += 1;
  row.querySelector('[data-remove]').addEventListener('click', () => row.remove());
  rows.append(row);
  row.querySelector('input').focus();
});

// The server is told who to leave out, so someone missing from this page is never silently dropped.
form.addEventListener('submit', () => {
  for (const old of form.querySelectorAll('input[name="skip"]')) old.remove();
  for (const box of form.querySelectorAll('[data-keep]:not(:checked)')) {
    const input = document.createElement('input');
    Object.assign(input, { type: 'hidden', name: 'skip', value: box.value });
    form.append(input);
  }
});

const status = document.getElementById('brief-picture-status');
if (status) {
  status.textContent = 'Drawing the sheds for the Loading Brief…';
  if (send) send.disabled = true;
  try {
    const { key, pictures } = await within(20000, drawLoad(status.dataset.models, ['guide', 'side', 'top']));
    const body = new FormData();
    body.set('csrfmiddlewaretoken', form.elements.csrfmiddlewaretoken.value);
    body.set('key', key);
    for (const [name, picture] of Object.entries(pictures)) body.set(name, picture);
    const response = await fetch(status.dataset.save, { method: 'POST', body });
    if (!response.ok) throw new Error(`The pictures were not saved (${response.status})`);
    status.textContent = 'The Loading Brief shows the real sheds.';
  } catch (error) {
    console.error(error);
    status.textContent = 'The real sheds could not be drawn, so the Loading Brief will use the block drawing.';
  }
  if (send) send.disabled = false;
}

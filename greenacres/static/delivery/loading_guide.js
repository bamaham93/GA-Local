// The Loading Guide link: draw the real sheds first, then open the PDF. If that fails, open it as a schematic.
import { drawLoad, within } from './load_pictures.js';

const form = document.getElementById('loading-guide-form');
let busy = false;

function label(text) {
  const link = document.getElementById('loading-guide-link'); // replaced when the plan refreshes
  if (link) link.textContent = text;
}

document.addEventListener('click', async (event) => {
  const link = event.target.closest('#loading-guide-link');
  if (!link) return;
  event.preventDefault();
  if (busy) return;
  busy = true;
  const target = event.ctrlKey || event.metaKey || event.shiftKey ? '_blank' : '_self';
  label('Drawing sheds…');
  try {
    const { key, pictures } = await within(20000, drawLoad(form.dataset.url, ['side', 'view']));
    form.elements.key.value = key;
    form.elements.side.value = pictures.side;
    form.elements.view.value = pictures.view;
    form.target = target;
    form.submit();
  } catch (error) {
    console.error(error);
    window.open(link.href, target);
  }
  busy = false;
  label('Loading Guide PDF');
});

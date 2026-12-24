// Adds the real sheds to the load email's preview. Nothing is sent from here.
import { drawLoad, within } from './load_pictures.js';

const form = document.getElementById('draw-load-picture');
const send = document.getElementById('send-load-email-button');
const status = document.getElementById('load-picture-status');

status.textContent = 'Drawing the sheds for the picture…';
if (send) send.disabled = true;
try {
  const { key, pictures } = await within(20000, drawLoad(form.dataset.url, ['email']));
  form.elements.key.value = key;
  form.elements.picture.value = pictures.email;
  form.submit();
} catch (error) {
  console.error(error);
  status.textContent = 'The real sheds could not be drawn, so this email uses the schematic.';
  if (send) send.disabled = false;
}

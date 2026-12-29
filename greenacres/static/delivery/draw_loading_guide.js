// Opening the Loading Guide: draw the real sheds, then ask for the PDF. If that fails, open the schematic PDF.
import { drawLoad, within } from './load_pictures.js';

const form = document.getElementById('draw-loading-guide');
try {
  const { key, pictures } = await within(20000, drawLoad(form.dataset.url, ['guide', 'side', 'top']));
  form.elements.key.value = key;
  for (const [name, picture] of Object.entries(pictures)) form.elements[name].value = picture;
  form.submit();
} catch (error) {
  console.error(error);
  window.location.replace(form.dataset.schematic);
}

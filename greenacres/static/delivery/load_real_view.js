// Load Review draws the real sheds. The schematic is one click away, and comes back by itself if drawing fails.
import { SHIPPING_YARD, PLAIN, Backdrop, backdropChoice, plainWhilePrinting } from '../shed_designer/backdrops.js';
import { factsFor } from './load_shed.js';

const STORE = 'load.view.v2'; // v1 was from when the schematic was the default
const yard = backdropChoice('load.backdrop', [SHIPPING_YARD]);
let scene = null;

const remembered = () => { try { return localStorage.getItem(STORE); } catch { return null; } };
const remember = (view) => { try { localStorage.setItem(STORE, view); } catch { /* private window: use it for this page only */ } };
const plan = () => JSON.parse(document.getElementById('load-visualization-data').textContent);

function status(text, failed = false) {
  const target = document.getElementById('load-real-status');
  target.textContent = text;
  target.classList.toggle('text-danger', failed);
}

function show(view) {
  const real = view === 'real';
  document.getElementById('load-visualization').classList.toggle('d-none', real);
  document.getElementById('load-visualization-legend').classList.toggle('d-none', real);
  document.getElementById('load-real-view').hidden = !real;
  document.getElementById('load-real-comparison').hidden = !real;
  for (const name of ['front', 'passenger']) document.getElementById('load-view-' + name).hidden = !real;
  document.getElementById('load-yard-option').hidden = !real;
  document.querySelectorAll('[data-load-view]').forEach((button) => {
    const on = button.dataset.loadView === view;
    button.classList.toggle('active', on);
    button.setAttribute('aria-pressed', on);
  });
}

function dress() {
  if (!scene || (scene.backdrop?.id ?? PLAIN) === yard.id) return;
  try {
    scene.setBackdrop(yard.id === PLAIN ? null : new Backdrop(yard.id));
  } catch (error) {
    console.warn('Shipping yard unavailable', error);
    scene.setBackdrop(null); // the load matters more than its surroundings
  }
}

async function openReal() {
  show('real');
  const data = plan(), box = document.getElementById('load-real-view');
  try {
    if (!scene) status('Loading shed shapes…');
    const [{ LoadScene }, facts] = await Promise.all([import('./load_scene.js'), factsFor(box.dataset.url, data)]);
    scene ??= new LoadScene();
    scene.setModels(facts);
    // The plan may have been replaced, or the schematic chosen, while this was loading.
    const current = document.getElementById('load-real-view');
    if (current.hidden) { status(''); return; }
    scene.attach(current, document.getElementById('load-real-comparison'), plan(),
      { clamps: !!document.querySelector('[data-clamp-suggestion]') });
    dress();
    status('');
  } catch (error) {
    console.error(error);
    show('schematic');
    status('The real shapes could not be shown, so this is the schematic. The load plan is not affected.', true);
  }
}

function setUp() {
  const buttons = document.querySelectorAll('[data-load-view]');
  if (!buttons.length || buttons[0].dataset.ready) return;
  buttons[0].dataset.ready = 'true';
  buttons.forEach((button) => button.addEventListener('click', () => {
    remember(button.dataset.loadView);
    status('');
    if (button.dataset.loadView === 'real') openReal();
    else show('schematic');
  }));
  for (const name of ['left', 'right', 'top', 'bottom', 'side', 'front', 'passenger', 'in', 'out', 'reset']) {
    document.getElementById('load-view-' + name).addEventListener('click', () => {
      if (!document.getElementById('load-real-view').hidden) scene?.look(name);
    });
  }
  const box = document.getElementById('load-yard');
  box.checked = yard.id === SHIPPING_YARD;
  box.addEventListener('change', () => { yard.set({ id: box.checked ? SHIPPING_YARD : PLAIN }); dress(); });
  // Both drawings share one selection. The schematic owns it and fills in the details below the drawing.
  document.getElementById('load-visualization').addEventListener('click', (event) => {
    scene?.select(event.target.closest?.('[data-item]')?.dataset.item);
  }, true);
  if (remembered() !== 'schematic') openReal();
}

plainWhilePrinting(() => scene?.setPrinting(true), () => scene?.setPrinting(false));
document.addEventListener('load-visualization:ready', setUp);
setUp();

// Load Review draws the real sheds. The schematic is one click away, and comes back by itself if drawing fails.
const STORE = 'load.view.v2'; // v1 was from when the schematic was the default
let scene = null, models = null, loading = null;

const remembered = () => { try { return localStorage.getItem(STORE); } catch { return null; } };
const remember = (view) => { try { localStorage.setItem(STORE, view); } catch { /* private window: use it for this page only */ } };
const plan = () => JSON.parse(document.getElementById('load-visualization-data').textContent);
const shedIds = (data) => data.decks.flatMap((deck) => deck.boxes).filter((box) => box.shed_id).map((box) => String(box.shed_id));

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
  document.querySelectorAll('[data-load-view]').forEach((button) => {
    const on = button.dataset.loadView === view;
    button.classList.toggle('active', on);
    button.setAttribute('aria-pressed', on);
  });
}

async function fetchModels(url) {
  const response = await fetch(url, { cache: 'no-store', headers: { Accept: 'application/json' } });
  if (!response.ok || response.redirected) throw new Error();
  return response.json();
}

async function openReal() {
  show('real');
  const data = plan(), box = document.getElementById('load-real-view');
  try {
    if (!scene) status('Loading shed shapes…');
    if (!models || shedIds(data).some((id) => !models.sheds[id])) {
      loading ??= Promise.all([import('./load_scene.js'), fetchModels(box.dataset.url)]).finally(() => { loading = null; });
      const [{ LoadScene }, fresh] = await loading;
      models = fresh;
      scene ??= new LoadScene();
      scene.setModels(models);
    }
    // The plan may have been replaced, or the schematic chosen, while this was loading.
    const current = document.getElementById('load-real-view');
    if (current.hidden) { status(''); return; }
    scene.attach(current, document.getElementById('load-real-comparison'), plan());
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
  // Both drawings share one selection. The schematic owns it and fills in the details below the drawing.
  document.getElementById('load-visualization').addEventListener('click', (event) => {
    scene?.select(event.target.closest?.('[data-item]')?.dataset.item);
  }, true);
  if (remembered() !== 'schematic') openReal();
}

document.addEventListener('load-visualization:ready', setUp);
setUp();

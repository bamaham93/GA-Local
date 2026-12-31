// Controls for the Site view: how far the yard falls, which way, and what to show.
import { DEFAULT_SITE, SLOPES, measurements } from './site.js';

const $ = (s) => document.querySelector(s);
const EXTRA_CHARGE_ABOVE = 12; // inches of drop

const COPY = {
  yard: ['Measure from a level line', 'Start at the high end. At the low end, measure straight down from the level line to the grass. The dashed line follows the original ground.'],
  cut: ['A look beneath the stone', (drop) => `The gray layer is crushed stone. ${drop
    ? 'In this example, we cut into the high side and build up the low side with fill (light brown). The dashed line shows the original slope.'
    : 'The original ground is level, so this example needs no cut or fill.'}`],
  done: ['A level base for the shed', 'The crushed stone pad sits level even when the surrounding yard slopes. It extends 6 inches past the shed on every side. Hide the shed to see the entire pad.'],
};
const WALL_COPY = {
  cut: ['Inside the retaining wall', 'The gravel behind the stacked 4×4 timbers supports the level surface in this example. The cut passes through a steel rebar pin. This illustration omits construction details and is for discussion only.'],
  done: ['A level pad with a retaining wall', 'The timber wall wraps around both downhill corners and follows the sides of the pad back toward higher ground. Select Inspect wall cutaway to see the materials. Wall work is arranged separately.'],
};

/** getViewer() is null until 3D is ready. The panel keeps its settings while other views are open. */
export function initSitePanel(getViewer) {
  let options = { ...DEFAULT_SITE }, open = false;
  $('#siteSlope').innerHTML = SLOPES.map((s) => `<option value="${s.id}">${s.name}</option>`).join('');

  function refresh() {
    const { stage, drop, wall, detail } = options;
    const [heading, caption] = (wall && WALL_COPY[stage]) || COPY[stage];
    $('#siteHeading').textContent = heading;
    $('#siteCaption').textContent = typeof caption === 'function' ? caption(drop) : caption;
    $('#siteDrop').value = drop;
    $('#siteReading').textContent = `${drop} inches`;
    $('#siteSlope').value = options.slope;
    $('#siteShed').checked = options.shed; $('#siteShed').disabled = stage !== 'done';
    $('#siteMeasure').checked = options.guide; $('#siteMeasure').disabled = detail;
    $('#siteWall').checked = wall;
    $('#siteDetail').hidden = $('#siteWallNote').hidden = !wall;
    $('#siteDetail').textContent = detail ? 'Back to full cutaway' : 'Inspect wall cutaway';
    $('#siteReference').hidden = !open || !wall || stage === 'yard';
    const extra = drop > EXTRA_CHARGE_ABOVE;
    $('#siteNotice').classList.toggle('extra', extra);
    $('#siteNotice').textContent = extra
      ? `Over ${EXTRA_CHARGE_ABOVE} inches of drop. An additional site prep charge applies.`
      : `An extra slope charge applies only above ${EXTRA_CHARGE_ABOVE} inches of drop.`;
    document.querySelectorAll('[data-site-stage]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.siteStage === stage));
    document.querySelectorAll('[data-site-drop]').forEach((b) => b.setAttribute('aria-pressed', +b.dataset.siteDrop === drop));
  }

  function change(changes, reframe = false) {
    options = { ...options, ...changes };
    refresh();
    getViewer()?.setSite(options, reframe);
  }

  /** Redraw the lines and labels over the current picture, after every frame. */
  function measure() {
    const viewer = getViewer(), guide = $('#siteGuide'), shape = open && viewer?.site?.userData.shape;
    guide.toggleAttribute('hidden', !shape || (!options.guide && !options.detail));
    if (!shape) return;
    $('#siteGrade').textContent = `Measured across the shed’s ${shape.run} ft ${['front', 'back'].includes(options.slope) ? 'width' : 'length'} · ${(shape.grade * 100).toFixed(2)}% grade`;
    const width = viewer.container.clientWidth, height = viewer.container.clientHeight;
    viewer.site.updateMatrixWorld(true);
    const project = (point) => { const p = viewer.project(viewer.site.localToWorld(viewer.controls.target.clone().set(...point))); return [p.x, p.y]; };
    const front = Math.sign(viewer.site.worldToLocal(viewer.camera.position.clone()).z) || 1;
    guide.innerHTML = measurements(shape, options, project, { width, height, front });
  }

  $('#siteDrop').addEventListener('input', (e) => change({ drop: +e.target.value }));
  $('#siteSlope').addEventListener('change', (e) => change({ slope: e.target.value }, true));
  $('#siteShed').addEventListener('change', (e) => change({ shed: e.target.checked }));
  $('#siteMeasure').addEventListener('change', (e) => change({ guide: e.target.checked }));
  $('#siteWall').addEventListener('change', (e) => change({ wall: e.target.checked, detail: false, stage: e.target.checked && options.stage === 'yard' ? 'cut' : options.stage }, true));
  $('#siteDetail').addEventListener('click', () => change({ stage: 'cut', detail: !options.detail }, true));
  $('#siteSide').addEventListener('click', () => { change({ detail: false }); getViewer()?.sideView(); });
  $('#sitePanel').addEventListener('click', (e) => {
    const { siteStage, siteDrop } = e.target.closest('button')?.dataset ?? {};
    if (siteStage) change({ stage: siteStage, detail: false }, true);
    if (siteDrop) change({ drop: +siteDrop });
  });
  refresh();

  return {
    measure,
    show(on) {
      open = on;
      $('#sitePanel').hidden = !on;
      if (on) $('#panel').scrollTop = 0;
      document.querySelector('[data-tool="site"]').classList.toggle('on', on);
      refresh();
      measure();
    },
  };
}

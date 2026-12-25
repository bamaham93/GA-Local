// Shows whether there is room between neighbors on Load Review. It changes nothing on the load.
import { designsOf, factsFor, gap, isCurrent } from './load_shed.js';
import { checkSpacing } from './spacing_rules.js';

const RESULTS = { ok: ['Clear', 'text-success'], measure: ['Measure eaves', 'text-warning-emphasis'], short: ['Too tight', 'text-danger'], touch: ['Would touch', 'text-danger'], over: ['Past the trailer', 'text-danger'] };
const make = (tag, text = '', className = '') => Object.assign(document.createElement(tag), { textContent: text, className });
let kept; // open or closed, once someone has chosen
const list = (words) => (words.length > 1 ? `${words.slice(0, -1).join(', ')} and ${words.at(-1)}` : words[0]);

/** What the room is for, so the planner can check it. */
const parts = ({ rear, front, clamp, margin }) => [
  [rear, 'roof ahead'], [front, 'own roof'], [clamp, 'clamps'], [margin, 'gap'],
].filter(([inches]) => Math.round(inches) > 0).map(([inches, name]) => `${gap(inches)} ${name}`).join(' + ');

function explain(row) {
  const names = `${row.ahead.label} and ${row.box.label}`;
  if (row.status === 'touch') return `${names} would touch. Add ${gap(row.short)}.`;
  if (row.status === 'short') return row.margin < 1 ? 'No gap is planned between them.' : `Add ${gap(row.short)} to keep the full gap.`;
  if (row.status === 'measure') {
    const planned = row.room >= 1 ? `Only ${gap(row.room)} is planned for them` : 'No room is planned for them';
    return `Signature eaves on ${list(row.unmeasured)} are not measured. ${planned}. As drawn, this needs ${gap(row.short)} more.`;
  }
  return row.closer ? `The roof edges are at different heights. These could sit up to ${gap(row.closer)} closer and still keep ${gap(row.margin)} everywhere.` : '';
}

function render(target, { rows, rear, widest }, open) {
  const results = rear ? [...rows, rear] : rows;
  if (!results.length) { target.replaceChildren(); return; }
  const count = (...statuses) => results.filter((row) => statuses.includes(row.status)).length;
  const bad = count('touch', 'short', 'over'), measure = count('measure');
  const details = make('details');
  details.open = open ?? bad > 0;
  const summary = make('summary', 'Space between items', 'fw-semibold');
  const words = bad ? `${bad} to fix` : measure ? `${measure} to measure` : 'All clear';
  summary.append(' ', make('span', `· ${words}`, bad ? RESULTS.short[1] : measure ? RESULTS.measure[1] : RESULTS.ok[1]));
  const table = make('table', '', 'table table-sm table-bordered align-middle small mt-2 mb-1');
  const head = table.createTHead().insertRow(), body = table.createTBody();
  table.tHead.className = 'table-light';
  for (const text of ['Hitch to rear', 'Planned, wall to wall', 'Needed', 'Result']) head.append(Object.assign(make('th', text), { scope: 'col' }));
  const add = (name, planned, needed, status, note) => {
    const line = body.insertRow(), result = make('td');
    result.append(make('strong', RESULTS[status][0], RESULTS[status][1]), note ? `. ${note}` : '');
    line.append(Object.assign(make('th', name), { scope: 'row' }), make('td', planned), make('td', needed), result);
  };
  for (const row of rows) add(`${row.ahead.label} → ${row.box.label}`, gap(row.planned), `${gap(row.needed)} (${parts(row)})`, row.status, explain(row));
  if (rear) {
    const past = Math.round(rear.past);
    const note = past >= 1 ? `The last roof ends ${gap(past)} past the trailer${bad + measure > (rear.status === 'ok' ? 0 : 1) ? ', counting the room needed above' : ''}.` : `${gap(rear.past)} to spare behind the last roof.`;
    add(`${rear.box.label} → trailer end`, '—', '—', rear.status, note);
  }
  const wrap = make('div', '', 'table-responsive');
  wrap.append(table);
  details.append(summary, wrap, make('p', `${widest ? `Widest: ${widest.box.label}, ${gap(widest.width)} with eaves as drawn. CrossCut does not record a trailer width. ` : ''}A check on the plan, not a change to it. Clamps are counted on the leading eave. Sheds are taken as centered. Door hardware is not counted.`, 'small text-muted mb-0'));
  target.replaceChildren(details);
}

async function show() {
  const target = document.getElementById('load-spacing');
  if (!target) return;
  const plan = JSON.parse(document.getElementById('load-visualization-data').textContent);
  try {
    const facts = await factsFor(document.getElementById('load-real-view').dataset.url, plan);
    if (!target.isConnected) return; // the plan was replaced while this was loading
    if (!isCurrent(facts, plan)) throw new Error('The load changed somewhere else');
    render(target, checkSpacing(plan, designsOf(facts)), kept);
    target.querySelector('summary')?.addEventListener('click', () => { kept = !target.querySelector('details').open; });
  } catch (error) {
    console.error(error);
    target.replaceChildren(make('p', 'The space between items could not be checked. Refresh the page to try again.', 'small text-muted mb-0'));
  }
}

document.addEventListener('load-visualization:ready', show);
show();

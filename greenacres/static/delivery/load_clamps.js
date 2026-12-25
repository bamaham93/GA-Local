// Shows a clamp suggestion under each shed's clamp choice on Load Review. The planner still decides.
import { factsFor, gap, isCurrent, shedDesign } from './load_shed.js';
import { suggestClamps } from './clamp_rules.js';

const LABELS = { required: 'Clamps required', review: 'Review', not_required: 'Not required', not_applicable: 'Not applicable' };

function shapes(facts) {
  const known = new Map();
  return (id) => {
    if (!known.has(id)) {
      const shed = facts.sheds[id];
      let result = { reason: shed?.reason || 'This shed is not on the load' };
      if (shed?.design) {
        try { result = shedDesign(shed); } catch (error) { console.error(error); result = { reason: 'The Designer could not read this shed' }; }
      }
      known.set(id, result);
    }
    return known.get(id);
  };
}

/** What adding clamps to this shed would do to its deck. */
function space(plan, id) {
  for (const deck of plan.decks) for (const box of deck.boxes) if (String(box.shed_id) === id) {
    if (box.clamps_required || !plan.clamp_allowance_inches) return '';
    const left = deck.remaining_inches - plan.clamp_allowance_inches;
    return ` Clamps add ${gap(plan.clamp_allowance_inches)}, leaving the ${deck.name} deck ${left < 0 ? `${gap(left)} over` : `${gap(left)} to spare`}.`;
  }
  return '';
}

async function show() {
  const targets = [...document.querySelectorAll('[data-clamp-suggestion]')];
  if (!targets.length) return;
  const plan = JSON.parse(document.getElementById('load-visualization-data').textContent);
  let results = null, problem = 'No suggestion could be worked out. Review the clamps yourself.';
  try {
    const facts = await factsFor(document.getElementById('load-real-view').dataset.url, plan);
    if (isCurrent(facts, plan)) results = suggestClamps(plan, shapes(facts), facts.clamp_policy);
    else problem = 'This load changed somewhere else. Refresh the page for suggestions.';
  } catch (error) { console.error(error); }
  for (const target of targets) {
    if (!target.isConnected) continue; // the plan was replaced while this was loading
    const id = target.dataset.clampSuggestion, result = results?.get(id);
    target.replaceChildren();
    if (!result) { target.textContent = problem; continue; }
    const select = document.getElementById(`clamp-${id}`);
    select.dataset.suggestion = result.status;
    select.dataset.suggestionReason = result.reason;
    const title = Object.assign(document.createElement('strong'), { textContent: `Suggested: ${LABELS[result.status]}. ` });
    target.append(title, result.reason + (result.status === 'required' ? space(plan, id) : ''));
    const differs = result.status === 'required' && select.dataset.saved === 'no';
    target.classList.toggle('text-danger', differs);
    target.classList.toggle('text-muted', !differs);
  }
}

document.addEventListener('load-visualization:ready', show);
show();

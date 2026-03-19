// Shared checklist panel logic used by loads.html and review_load.html.

function getCsrfToken() {
  const cookieValue = document.cookie
    .split('; ')
    .find((row) => row.startsWith('csrftoken='));
  return cookieValue ? decodeURIComponent(cookieValue.split('=')[1]) : '';
}

function renderChecklistPanel(panel, data) {
  const statusEl = panel.querySelector('.checklist-status');
  const itemsEl = panel.querySelector('.checklist-items');
  if (!data.items.length) {
    statusEl.textContent = 'No checklist configured for this category.';
    itemsEl.innerHTML = '';
    return;
  }

  const summaryName = data.template_name ? `${data.template_name}: ` : '';
  statusEl.textContent = `${summaryName}${data.completed_count}/${data.total_count} complete`;

  itemsEl.innerHTML = '';
  data.items.forEach((item) => {
    const label = document.createElement('label');
    label.className = 'form-check d-flex align-items-center gap-2 mb-1';

    const input = document.createElement('input');
    input.className = 'form-check-input checklist-toggle';
    input.type = 'checkbox';
    input.dataset.target = data.target_type;
    input.dataset.objectId = data.object_id;
    input.dataset.templateItemId = item.template_item_id;
    if (item.is_completed) {
      input.checked = true;
    }

    const span = document.createElement('span');
    span.className = 'small';
    span.textContent = item.label;

    label.appendChild(input);
    label.appendChild(span);
    itemsEl.appendChild(label);
  });
}

async function loadChecklist(panel) {
  const target = panel.dataset.checklistTarget;
  const objectId = panel.dataset.checklistObjectId;
  const statusEl = panel.querySelector('.checklist-status');
  statusEl.textContent = 'Loading checklist\u2026';
  try {
    const response = await fetch(`/inventory/checklists/${target}/${objectId}/`);
    if (!response.ok) throw new Error('Unable to load checklist');
    const data = await response.json();
    renderChecklistPanel(panel, data);
  } catch (err) {
    console.error(err);
    statusEl.textContent = 'Checklist unavailable.';
  }
}

document.querySelectorAll('.checklist-panel').forEach((panel) => {
  loadChecklist(panel);
});

document.addEventListener('change', async (event) => {
  const checkbox = event.target.closest('.checklist-toggle');
  if (!checkbox) return;

  const target = checkbox.dataset.target;
  const objectId = checkbox.dataset.objectId;
  const templateItemId = checkbox.dataset.templateItemId;
  checkbox.disabled = true;
  try {
    const response = await fetch(
      `/inventory/checklists/${target}/${objectId}/${templateItemId}/toggle/`,
      {
        method: 'POST',
        headers: {
          'X-CSRFToken': getCsrfToken(),
          'X-Requested-With': 'XMLHttpRequest',
        },
      }
    );
    if (!response.ok) throw new Error('Unable to toggle checklist item');
    const panel = checkbox.closest('.checklist-panel');
    await loadChecklist(panel);
  } catch (err) {
    console.error(err);
    checkbox.checked = !checkbox.checked;
  } finally {
    checkbox.disabled = false;
  }
});

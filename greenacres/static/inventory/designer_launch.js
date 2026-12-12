// Keep the edit form intact when opening its saved version in another tab.
(() => {
  const form = document.getElementById('shedEditForm');
  const link = document.getElementById('openIn3D');
  const prompt = document.getElementById('designerSavePrompt');
  if (!form || !link || !prompt) return;
  const snapshot = () => JSON.stringify([...new FormData(form)]);
  const initial = snapshot();
  link.addEventListener('click', (event) => {
    if (snapshot() === initial && form.dataset.hasErrors !== 'true') return;
    event.preventDefault();
    prompt.showModal();
  });
  prompt.querySelector('[data-designer-save]').addEventListener('click', () => {
    let flag = form.querySelector('[name="open_in_3d"]');
    if (!flag) { flag = document.createElement('input'); flag.type = 'hidden'; flag.name = 'open_in_3d'; form.append(flag); }
    flag.value = '1';
    prompt.close();
    form.requestSubmit();
  });
  for (const selector of ['[data-designer-saved]', '[data-designer-cancel]']) {
    prompt.querySelector(selector).addEventListener('click', () => prompt.close());
  }
})();

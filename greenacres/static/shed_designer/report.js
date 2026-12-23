// Download a PDF report: 3D and top views, then everything on the Details tab.

/** Picture both views, then put the viewer back the way the person had it. */
async function capture(viewer) {
  const mode = viewer.mode;
  const position = viewer.camera.position.clone();
  const target = viewer.controls.target.clone();
  const restore = () => {
    if (viewer.mode !== mode) viewer.setMode(mode);
    viewer.anim = null;
    viewer.camera.position.copy(position);
    viewer.controls.target.copy(target);
    viewer.controls.update();
    viewer.invalidate();
  };
  try {
    // Keep the angle on screen for the 3D picture when already in 3D.
    if (viewer.mode !== '3d') viewer.setMode('3d');
    const view3d = viewer.snapshot();
    viewer.setMode('top');
    const viewTop = viewer.snapshot();
    restore();
    const toBlob = async (url) => (await fetch(url)).blob();
    return [await toBlob(view3d), await toBlob(viewTop)];
  } catch (error) {
    restore();
    throw error;
  }
}

export function initReport({ dialog, closeDialog, toast, esc, getViewer, getRows, getState }) {
  const url = document.body.dataset.reportUrl;
  if (!url) return;
  document.addEventListener('click', (event) => {
    if (!event.target.closest('[data-report]')) return;
    const serial = getState().sourceImport?.source?.serial || '';
    dialog('PDF Report', `<form id="reportForm">
      <input class="field" name="customer_id" placeholder="Customer ID (blank uses the shed record)" aria-label="Customer ID" maxlength="40">
      <input class="field" name="serial" placeholder="Serial number (optional)" aria-label="Serial number" maxlength="40" value="${esc(serial)}">
      <button class="btn-start" type="submit">Download PDF</button></form>`, (body) => {
      const form = body.querySelector('#reportForm');
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const viewer = getViewer();
        if (!viewer) return toast('The design is not ready yet. Please try again.');
        const button = form.querySelector('[type=submit]');
        button.disabled = true;
        try {
          const data = new FormData(form);
          const [view3d, viewTop] = await capture(viewer);
          data.append('view_3d', view3d, '3d.png');
          data.append('view_top', viewTop, 'top.png');
          data.append('details', JSON.stringify(getRows()));
          data.append('notes', getState().notes || '');
          const csrf = document.cookie.split('; ').find((c) => c.startsWith('csrftoken='));
          const response = await fetch(url, {
            method: 'POST', body: data, credentials: 'same-origin',
            headers: csrf ? { 'X-CSRFToken': decodeURIComponent(csrf.slice('csrftoken='.length)) } : {},
          });
          if (!response.ok || response.headers.get('Content-Type') !== 'application/pdf') {
            const result = await response.json().catch(() => ({}));
            throw new Error(result.error || 'The report could not be created. Please try again.');
          }
          const link = document.createElement('a');
          link.href = URL.createObjectURL(await response.blob());
          link.download = response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] || 'shed-report.pdf';
          link.click();
          setTimeout(() => URL.revokeObjectURL(link.href), 1000);
          closeDialog();
        } catch (error) {
          toast(error.message);
        } finally {
          button.disabled = false;
        }
      });
    });
  });
}

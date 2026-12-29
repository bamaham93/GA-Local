// PDFs of the design: a two-page staff report, and a one-page sheet for the customer.

/** The current picture at a fixed shape, with the building filling it. Leaves the viewer resized. */
function framed(viewer, width, height) {
  const { renderer, camera, controls } = viewer;
  renderer.setPixelRatio(1);
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  // Keep the angle on screen, but center and fit the whole building.
  const direction = camera.position.clone().sub(controls.target).normalize();
  viewer.bounds().getCenter(controls.target);
  // fitDistance leaves room for the on-screen buttons, which a page doesn't have.
  camera.position.copy(controls.target).addScaledVector(direction, viewer.fitDistance(direction, controls.target) * 0.72);
  camera.lookAt(controls.target);
  camera.updateMatrixWorld();
  return viewer.snapshot();
}

/** Picture both views, then put the viewer back the way the person had it. */
async function capture(viewer, sizes = null) {
  const design = viewer.cfg;
  const mode = viewer.mode;
  const spin = viewer.spin;
  const position = viewer.camera.position.clone();
  const target = viewer.controls.target.clone();
  const pixelRatio = viewer.renderer.getPixelRatio();
  const restore = () => {
    if (sizes) viewer.renderer.setPixelRatio(pixelRatio);
    viewer.setDesign(design);
    if (viewer.mode !== mode) viewer.setMode(mode);
    if (sizes) viewer.resize();
    viewer.anim = null;
    viewer.camera.position.copy(position);
    viewer.controls.target.copy(target);
    viewer.controls.update();
    viewer.spin = spin;
    viewer.invalidate();
  };
  const picture = (size) => (size ? framed(viewer, ...size) : viewer.snapshot());
  try {
    // The green tint on the wall being edited is not part of the design.
    viewer.setDesign({ ...design, highlight: null });
    // Keep the angle on screen for the 3D picture when already in 3D.
    if (viewer.mode !== '3d') viewer.setMode('3d');
    const view3d = picture(sizes?.view3d);
    viewer.setMode('top');
    const labels = [];
    if (sizes) viewer.plan?.traverse((o) => { if (o.name === 'door-width') labels.push(o); });
    let viewTop;
    try {
      // Door widths are sized for the screen, and are too small to read on paper.
      for (const label of labels) label.scale.setScalar(2.5);
      viewTop = picture(sizes?.top);
    } finally {
      for (const label of labels) label.scale.setScalar(1);
    }
    restore();
    const toBlob = async (url) => (await fetch(url)).blob();
    return [await toBlob(view3d), await toBlob(viewTop)];
  } catch (error) {
    restore();
    throw error;
  }
}

/** Send the pictures and details to CrossCut and save the PDF it returns. */
async function download(url, data, viewer, rows, sizes) {
  const [view3d, viewTop] = await capture(viewer, sizes);
  data.append('view_3d', view3d, '3d.png');
  data.append('view_top', viewTop, 'top.png');
  data.append('details', JSON.stringify(rows));
  const csrf = document.cookie.split('; ').find((c) => c.startsWith('csrftoken='));
  const response = await fetch(url, {
    method: 'POST', body: data, credentials: 'same-origin',
    headers: csrf ? { 'X-CSRFToken': decodeURIComponent(csrf.slice('csrftoken='.length)) } : {},
  });
  if (!response.ok || response.headers.get('Content-Type') !== 'application/pdf') {
    const result = await response.json().catch(() => ({}));
    throw new Error(result.error || 'The PDF could not be created. Please try again.');
  }
  const link = document.createElement('a');
  link.href = URL.createObjectURL(await response.blob());
  link.download = response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] || 'shed-design.pdf';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

export function initReport({ dialog, closeDialog, toast, esc, getViewer, getRows, getSheetRows, getState }) {
  const { reportUrl, sheetUrl } = document.body.dataset;
  if (!reportUrl) return;

  const onSubmit = (body, send) => {
    const form = body.querySelector('form');
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const viewer = getViewer();
      if (!viewer) return toast('The design is not ready yet. Please try again.');
      const button = form.querySelector('[type=submit]');
      button.disabled = true;
      try {
        await send(viewer, new FormData(form));
        closeDialog();
      } catch (error) {
        toast(error.message);
      } finally {
        button.disabled = false;
      }
    });
  };

  const openReport = () => {
    const serial = getState().sourceImport?.source?.serial || '';
    dialog('PDF Report', `<form id="reportForm">
      <input class="field" name="customer_id" placeholder="Customer ID (blank uses the shed record)" aria-label="Customer ID" maxlength="40">
      <input class="field" name="serial" placeholder="Serial number (optional)" aria-label="Serial number" maxlength="40" value="${esc(serial)}">
      <button class="btn-start" type="submit">Download PDF</button></form>`, (body) => onSubmit(body, (viewer, data) => {
      data.append('notes', getState().notes || '');
      return download(reportUrl, data, viewer, getRows());
    }));
  };

  const openSheet = () => {
    const state = getState();
    // Notes on a CrossCut shed may be internal, so staff type what the customer should see.
    const notes = state.sourceImport ? '' : state.notes || '';
    dialog('Customer Sheet', `<form id="sheetForm">
      <p class="m-text">One page with the picture, floor plan and options. It has no prices.</p>
      <input class="field" name="customer" placeholder="Customer name (optional)" aria-label="Customer name" maxlength="80" autocomplete="off">
      <textarea class="notes" name="notes" placeholder="Notes to print for the customer (optional)" aria-label="Notes to print" maxlength="600">${esc(notes.slice(0, 600))}</textarea>
      <button class="btn-start" type="submit">Download PDF</button></form>`, (body) => onSubmit(body, (viewer, data) =>
      download(sheetUrl, data, viewer, getSheetRows(), { view3d: [1800, 900], top: [1200, 500] })));
  };

  document.addEventListener('click', (event) => {
    if (event.target.closest('[data-sheet]')) openSheet();
    else if (event.target.closest('[data-report]')) openReport();
  });
}

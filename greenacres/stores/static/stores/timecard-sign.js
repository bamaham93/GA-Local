(() => {
  const panel = document.querySelector('#tc-export');
  const find = selector => panel.querySelector(selector);
  const form = find('form'), status = find('[role=status]'), preview = find('iframe');
  const pad = find('canvas'), size = find('#tc-size');
  const lines = [...panel.querySelectorAll('.tc-line')].map(node => ({
    check: node.querySelector('input'), image: node.querySelector('img'), x: 0, y: 0
  }));
  let ink, url, revision = 0, dirty = false;
  function refresh() {
    revision++;
    if (url) URL.revokeObjectURL(url);
    url = null;
    preview.hidden = true;
    status.textContent = dirty ? 'Save changes before signing or exporting.' : '';
    for (const {check, image, x, y} of lines) {
      image.hidden = !ink || !check.checked;
      image.style.left = (50 + x / 3.9) + '%';
      image.style.top = (50 + y / 1.3) + '%';
      image.style.width = (size.value / 3.9) + '%';
    }
  }
  document.querySelector('#time-card-review').addEventListener('input', () => {
    dirty = true;
    refresh();
  });
  function drag(element, start, move, end) {
    let active;
    element.onpointerdown = e => {
      if (active != null || e.button !== 0) return;
      active = e.pointerId;
      element.setPointerCapture(active);
      start(e);
    };
    element.onpointermove = e => { if (active === e.pointerId) move(e); };
    element.onlostpointercapture = e => {
      if (active === e.pointerId) { active = null; end(); }
    };
  }
  if (pad) {
    const ctx = pad.getContext('2d', {willReadFrequently:true});
    const file = find('#tc-file');
    function updateInk() {
      // Crop empty margins so preview and PDF use the same ink bounds.
      const {width:w, height:h} = pad;
      const pixels = ctx.getImageData(0, 0, w, h);
      let left = w, top = h, right = -1, bottom = -1;
      for (let i = 0; i < w*h; i++) {
        const data = pixels.data, k = i*4;
        if (Math.min(data[k], data[k+1], data[k+2]) > 230) data[k+3] = 0;
        if (!data[k+3]) continue;
        const x = i%w, y = Math.floor(i/w);
        left = Math.min(left,x); right = Math.max(right,x);
        top = Math.min(top,y); bottom = Math.max(bottom,y);
      }
      ink = null;
      if (right > left && bottom > top) {
        ink = document.createElement('canvas');
        ink.width = right-left+1; ink.height = bottom-top+1;
        ink.getContext('2d').putImageData(pixels, -left, -top);
        const src = ink.toDataURL();
        lines.forEach(line => line.image.src = src);
      }
      refresh();
    }
    function clear() {
      file.value = '';
      ctx.clearRect(0,0,pad.width,pad.height);
      updateInk();
    }
    find('#tc-clear').onclick = clear;
    file.onchange = async () => {
      const selected = file.files[0];
      if (!selected) return;
      clear();
      try {
        if (!['image/png','image/jpeg'].includes(selected.type) || selected.size > 5000000) throw Error();
        const bitmap = await createImageBitmap(selected);
        const scale = Math.min(pad.width/bitmap.width, pad.height/bitmap.height);
        ctx.drawImage(bitmap,0,0,bitmap.width*scale,bitmap.height*scale);
        bitmap.close();
        updateInk();
      } catch { status.textContent = 'Choose a valid PNG or JPEG under 5 MB.'; }
    };
    ctx.lineWidth = 4; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    const point = e => {
      const rect = pad.getBoundingClientRect();
      return [(e.clientX-rect.left)*pad.width/rect.width, (e.clientY-rect.top)*pad.height/rect.height];
    };
    drag(pad, e => { ctx.beginPath(); ctx.moveTo(...point(e)); },
      e => { ctx.lineTo(...point(e)); ctx.stroke(); }, updateInk);
    size.oninput = refresh;
    for (const id of ['all','none']) {
      find('#tc-'+id).onclick = () => {
        lines.forEach(line => line.check.checked = id === 'all');
        refresh();
      };
    }
    for (const line of lines) {
      const {image, check} = line;
      check.onchange = refresh;
      const box = image.parentElement;
      box.querySelector('span').style.width = Number(box.parentElement.dataset.width)/3.9+'%';
      function place(x,y) {
        line.x = Math.max(-80,Math.min(80,Math.round(x)));
        line.y = Math.max(-32,Math.min(32,Math.round(y)));
        refresh();
      }
      let ox, oy;
      const scale = () => 390/box.getBoundingClientRect().width;
      drag(image, e => { ox = e.clientX*scale()-line.x; oy = e.clientY*scale()-line.y; },
        e => place(e.clientX*scale()-ox,e.clientY*scale()-oy), () => {});
      image.onkeydown = e => {
        const delta = {ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
        if (delta) { e.preventDefault(); place(line.x+delta[0],line.y+delta[1]); }
      };
    }
  }
  form.onsubmit = async event => {
    event.preventDefault();
    if (dirty) return refresh();
    const placements = [];
    lines.forEach(({check,x,y},i) => {
      if (check.checked) placements.push([i,x,y,Number(size.value)]);
    });
    if (placements.length && !ink) {
      status.textContent = 'Draw or choose a signature first.';
      return;
    }
    if (ink && !placements.length) {
      status.textContent = 'Select the lines to sign or clear the signature.';
      return;
    }
    refresh();
    const current = revision;
    status.textContent = 'Preparing PDF…';
    try {
      const body = new FormData(form);
      body.set('placements', JSON.stringify(placements));
      if (ink) body.set('signature', await new Promise(resolve => ink.toBlob(resolve)), 'signature.png');
      const response = await fetch(location.href, {method:'POST', body});
      if (!response.ok || response.headers.get('content-type') !== 'application/pdf') {
        const result = await response.json().catch(() => ({}));
        throw Error(result.error || 'Export failed. Reload the review and try again.');
      }
      const blob = await response.blob();
      if (revision !== current) return;
      url = URL.createObjectURL(blob);
      if (event.submitter.value === 'preview') {
        preview.src = url;
        preview.hidden = false;
        preview.scrollIntoView({block:'nearest'});
      } else {
        const link = document.createElement('a');
        link.href = url;
        link.download = 'time-cards-'+body.get('batch_id')+'.pdf';
        link.click();
      }
      status.textContent = placements.length + ' signature(s) applied.';
    } catch (error) { if (current === revision) status.textContent = error.message; }
  };
})();

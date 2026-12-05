// A read-only projection of the planner's deck lists. No packing decisions are made here.
function initLoadVisualization() {
  const canvas = document.getElementById('load-visualization');
  const payload = document.getElementById('load-visualization-data');
  if (!canvas || !payload) return;
  const data = JSON.parse(payload.textContent);
  const detail = document.getElementById('load-visualization-detail');
  const legend = document.getElementById('load-visualization-legend');
  const NS = 'http://www.w3.org/2000/svg';
  const colors = {
    shed: ['#3581c4', '#21639c', '#91b9db'],
    'shade structure': ['#26a69a', '#167d74', '#8dd4c9'],
    'extra item': ['#e9953e', '#b86d23', '#f8c88e'],
    'shed part': ['#9575cd', '#684c9e', '#c9b6e8'],
    item: ['#64748b', '#475569', '#a5b4c4']
  };
  const deckWidth = 14; // Diagram width only. No trailer-width validation is implied.
  const gap = 9;
  const height = 3; // Uniform diagram blocks, not actual shed height.
  const lowerHeight = 1.8;
  const upperHeight = 6;
  const deckThickness = 0.5; // Six inches, so the trailer is visible from above and below.
  let angle = -0.7;
  let elevation = 0.65;
  let zoom = 1;
  let drag = null;

  function openHeightOverride(shedId, heightInches, note = '') {
    const form = document.getElementById('shed-height-override-form');
    const totalInches = Number(heightInches || 0);
    form.action = canvas.dataset.heightEditUrl.replace('/0/', `/${shedId}/`);
    form.querySelector('[name="height_feet"]').value = totalInches ? Math.floor(totalInches / 12) : '';
    form.querySelector('[name="height_inches"]').value = totalInches ? totalInches % 12 : '';
    form.querySelector('[name="height_override_note"]').value = note;
    bootstrap.Modal.getOrCreateInstance(document.getElementById('shed-height-override-modal')).show();
  }

  function node(tag, attrs = {}) {
    const element = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([key, value]) => element.setAttribute(key, value));
    return element;
  }
  function project(x, y, z) {
    return [
      x * Math.cos(angle) - y * Math.sin(angle),
      (x * Math.sin(angle) + y * Math.cos(angle)) * Math.sin(elevation) - z * Math.cos(elevation)
    ];
  }
  function polygon(points, fill, parent, attrs = {}) {
    const element = node('polygon', {
      points: points.map(p => project(...p).join(',')).join(' '),
      fill, stroke: '#273849', 'stroke-width': 0.13, 'stroke-linejoin': 'round',
      ...attrs
    });
    parent.appendChild(element);
    return element;
  }
  function textAt(value, x, y, z, parent, size = 1.8) {
    const [px, py] = project(x, y, z);
    const element = node('text', {x: px, y: py, 'font-size': size,
      fill: '#172b3d', 'text-anchor': 'middle', 'font-weight': '600'});
    element.textContent = value;
    parent.appendChild(element);
  }
  function line(from, to, parent, attrs = {}) {
    const a = project(...from), b = project(...to);
    parent.appendChild(node('line', {
      x1: a[0], y1: a[1], x2: b[0], y2: b[1],
      stroke: '#334155', 'stroke-width': 0.22, ...attrs
    }));
  }
  function wheel(x, y, parent) {
    const ring = [];
    const hub = [];
    for (let i = 0; i < 24; i++) {
      const theta = i * Math.PI / 12;
      ring.push([x + 1.4 * Math.cos(theta), y, 1.4 + 1.4 * Math.sin(theta)]);
      hub.push([x + 0.55 * Math.cos(theta), y, 1.4 + 0.55 * Math.sin(theta)]);
    }
    polygon(ring, '#263240', parent, {'stroke-width': 0.2});
    polygon(hub, '#b8c3cb', parent, {'stroke-width': 0.13});
  }
  function draw() {
    canvas.replaceChildren();
    const layer = node('g');
    canvas.appendChild(layer);
    const all = [];
    const deckPositions = {lower: 0, top: deckWidth + gap};
    data.decks.forEach(deck => {
      const y = deckPositions[deck.name];
      const end = Math.max(deck.length, deck.used);
      const floor = [[0,y,0], [end,y,0], [end,y+deckWidth,0], [0,y+deckWidth,0]];
      polygon(floor, deck.name === 'top' ? '#dcebf7' : '#e3e9ed', layer, {
        'stroke-width': 0.27
      });
      if (deck.used > deck.length) {
        // A dashed boundary shows the rated deck length even when cargo extends past it.
        const a = project(deck.length, y, 0), b = project(deck.length, y+deckWidth, 0);
        layer.appendChild(node('line', {x1:a[0],y1:a[1],x2:b[0],y2:b[1],
          stroke:'#c02b2b','stroke-width':0.32,'stroke-dasharray':'0.8 0.6'}));
      }
      textAt(`${deck.name === 'top' ? 'Top' : 'Lower'} deck · ${deck.length} ft`,
        deck.length/2, y+deckWidth/2, 0.2, layer, 2);
      deck.boxes.forEach((box, index) => {
        const w = Math.min(box.width || 8, deckWidth);
        const x = box.x, cy = y + (deckWidth - w)/2;
        all.push({box, index, x, y:cy, w,
          depth: project(x+box.length/2, cy+w/2, height/2)[1]});
      });
    });
    all.sort((a,b) => a.depth-b.depth).forEach(({box,index,x,y,w}) => {
      const x2 = x+box.length, y2 = y+w, z = height;
    const upper = data.decks.find(deck => deck.name === 'top');
    const lower = data.decks.find(deck => deck.name === 'lower');
    const upperLength = upper.length, rear = upperLength + lower.length;
    const lowerHeight = 1.8, upperHeight = 6;
    const lowerBottom = lowerHeight - deckThickness, upperBottom = upperHeight - deckThickness;

    // Draw both decks as closed six-inch slabs so the trailer reads from every angle.
    function deckSlab(x1, x2, bottom, top, topColor, sideColor) {
      polygon([[x1,0,top],[x2,0,top],[x2,deckWidth,top],[x1,deckWidth,top]], topColor, layer, {'stroke-width':0.32});
      polygon([[x1,0,bottom],[x2,0,bottom],[x2,deckWidth,bottom],[x1,deckWidth,bottom]], '#aab8c2', layer);
      polygon([[x1,0,bottom],[x2,0,bottom],[x2,0,top],[x1,0,top]], sideColor, layer);
      polygon([[x1,deckWidth,bottom],[x2,deckWidth,bottom],[x2,deckWidth,top],[x1,deckWidth,top]], sideColor, layer);
      polygon([[x1,0,bottom],[x1,deckWidth,bottom],[x1,deckWidth,top],[x1,0,top]], sideColor, layer);
      polygon([[x2,0,bottom],[x2,deckWidth,bottom],[x2,deckWidth,top],[x2,0,top]], sideColor, layer);
    }
    deckSlab(upperLength, rear, lowerBottom, lowerHeight, '#d9e3e9', '#526776');
    deckSlab(0, upperLength, upperBottom, upperHeight, '#c7dceb', '#53748b');
    // Close the raised step between the two deck slabs.
    polygon([[upperLength,0,lowerHeight],[upperLength,deckWidth,lowerHeight],
      [upperLength,deckWidth,upperBottom],[upperLength,0,upperBottom]], '#6f8596', layer);
    // The front coupling makes the raised nose legible even when the load is empty.
    line([0,0,upperBottom],[-2.5,deckWidth/2,upperBottom-0.85],layer,
      {'stroke-width':0.36});
    line([0,deckWidth,upperBottom],[-2.5,deckWidth/2,upperBottom-0.85],layer,
      {'stroke-width':0.36});
    line([-2.5,deckWidth/2,upperBottom-0.85],
      [-2.5,deckWidth/2,upperBottom-2.45],layer,{'stroke-width':0.36});
    const clearanceStart = upperLength + (lower.top_deck_overhang_inches || 0) / 12;
    const clearanceEnd = upperLength + (lower.leading_clearance_inches || 0) / 12;
    if (clearanceEnd > clearanceStart) {
      const clearance = polygon(
        [[clearanceStart,0,lowerHeight+0.08],[clearanceEnd,0,lowerHeight+0.08],
          [clearanceEnd,deckWidth,lowerHeight+0.08],[clearanceStart,deckWidth,lowerHeight+0.08]],
        '#f4b740', layer, {stroke:'#9a6700','stroke-dasharray':'0.35 0.2'}
      );
      const title = node('title');
      title.textContent = 'Clearance between top deck load and first lower deck shed';
      clearance.appendChild(title);
    }
    data.decks.forEach(deck => {
      const offset = deck.name === 'top' ? 0 : upperLength;
      const deckZ = deck.name === 'top' ? upperHeight : lowerHeight;
      deck.boxes.forEach((box, index) => {
        const w = box.width || 8;
        const x = offset+box.x, cy = (deckWidth-w)/2;
        const height = box.shed_height_inches ? box.shed_height_inches / 12 : 3.6;
        all.push({box, index, x, y:cy, w, deckZ, height,
          depth: project(x+box.length/2, cy+w/2, deckZ+height/2)[1]});
      });
    });
    all.sort((a,b) => a.depth-b.depth).forEach(({box,index,x,y,w,deckZ,height}) => {
      const x2 = x+box.length, y2 = y+w, z = deckZ+height;
      const group = node('g', {tabindex:'0', role:'button',
        'aria-label':`${box.label}, ${box.kind}, ${box.length} feet long`});
      layer.appendChild(group);
      const shades = colors[box.kind] || colors.item;
      polygon([[x,y,0],[x2,y,0],[x2,y,z],[x,y,z]], shades[1], group);
      polygon([[x2,y,0],[x2,y2,0],[x2,y2,z],[x2,y,z]], shades[0], group);
      polygon([[x,y,deckZ],[x2,y,deckZ],[x2,y,z],[x,y,z]], shades[1], group);
      polygon([[x2,y,deckZ],[x2,y2,deckZ],[x2,y2,z],[x2,y,z]], shades[0], group);
      polygon([[x,y2,deckZ],[x2,y2,deckZ],[x2,y2,z],[x,y2,z]], shades[1], group);
      polygon([[x,y,deckZ],[x,y2,deckZ],[x,y2,z],[x,y,z]], shades[1], group);
      polygon([[x,y,deckZ],[x2,y,deckZ],[x2,y2,deckZ],[x,y2,deckZ]], '#b6c4ce', group);
      polygon([[x,y,z],[x2,y,z],[x2,y2,z],[x,y2,z]], shades[2], group);
      const frontEaves = (box.front_eaves_inches || 0) / 12;
      const rearEaves = (box.rear_eaves_inches || 0) / 12;
      const rearAllowance = (box.clamp_inches + box.margin_inches) / 12;
      const allowanceAttrs = {stroke:'#9a6700','stroke-dasharray':'0.35 0.2'};
      if (frontEaves > 0) {
        polygon([[x-frontEaves,y,deckZ+height],[x,y,deckZ+height],
          [x,y2,deckZ+height],[x-frontEaves,y2,deckZ+height]], shades[2], group);
      }
      if (rearEaves > 0) {
        polygon([[x2,y,deckZ+height],[x2+rearEaves,y,deckZ+height],
          [x2+rearEaves,y2,deckZ+height],[x2,y2,deckZ+height]], shades[2], group);
      }
      if (rearAllowance > 0) {
        polygon([[x2+rearEaves,y,deckZ+height],[x2+rearEaves+rearAllowance,y,deckZ+height],
          [x2+rearEaves+rearAllowance,y2,deckZ+height],[x2+rearEaves,y2,deckZ+height]], '#f4b740', group, allowanceAttrs);
      }
      const title = node('title');
      title.textContent = `${box.label} — ${box.kind}; base ${box.length} ft; NED front eaves ${box.front_eaves_inches} in; NED rear eaves ${box.rear_eaves_inches} in; clamps ${box.clamp_inches} in; gap after ${box.margin_inches} in; top deck overhang ${box.top_deck_overhang_inches} in; front clearance ${box.front_clearance_inches} in; total ${box.allocated_length.toFixed(2)} ft${box.width ? `, ${box.width} ft wide` : ', width unavailable'}${box.beyond_deck ? '; extends beyond deck length' : ''}`;
      group.appendChild(title);
      if (box.length >= 6) textAt(String(index+1),x+box.length/2,y+w/2,z+0.1,group);
      const select = () => {
        const description = document.createElement('p');
        description.textContent = title.textContent +
          '. The rendered shed height uses its calculated overall height; length and placement remain schematic.';
        detail.replaceChildren(description);
        if (box.height_alert) {
          const alert = document.createElement('div');
          alert.className = `alert alert-${box.height_alert.level} py-2`;
          alert.textContent = `${box.height_alert.label}: ${box.height_alert.message}`;
          detail.appendChild(alert);
        }
        if (box.shed_id && canvas.dataset.heightEditUrl) {
          const clampLabel = document.createElement('label');
          clampLabel.className = 'form-check form-check-inline d-block mt-2';
          const clampToggle = document.createElement('input');
          clampToggle.className = 'form-check-input me-2';
          clampToggle.type = 'checkbox';
          clampToggle.checked = Boolean(box.clamps_required);
          clampToggle.addEventListener('change', async () => {
            const csrf = document.querySelector('[name="csrfmiddlewaretoken"]')?.value;
            const url = canvas.dataset.clampUrl.replace('/0/', `/${box.shed_id}/`);
            const response = await fetch(url, {
              method: 'POST',
              headers: {'X-CSRFToken': csrf, 'X-Requested-With': 'XMLHttpRequest'}
            });
            if (!response.ok) {
              clampToggle.checked = !clampToggle.checked;
              return;
            }
            window.location.reload();
          });
          clampLabel.append(clampToggle, 'Clamps required');
          detail.appendChild(clampLabel);

          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'btn btn-sm btn-outline-primary';
          button.textContent = box.has_height_override ? 'Edit shed height' : 'Set shed height';
          button.dataset.shedId = box.shed_id;
          button.dataset.heightInches = box.shed_height_inches || '';
          button.dataset.heightNote = box.height_override_note || '';
          button.addEventListener('click', () => openHeightOverride(
            box.shed_id, button.dataset.heightInches, button.dataset.heightNote
          ));
          detail.appendChild(button);
        }
      };
      group.addEventListener('click',select);
      group.addEventListener('keydown',event => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault(); select();
        }
      });
    });
    const bounds = [];
    data.decks.forEach(deck => {
      const y = deckPositions[deck.name], end = Math.max(deck.length,deck.used);
      for (const x of [0,end]) for (const dy of [0,deckWidth])
        for (const z of [0,height]) bounds.push(project(x,y+dy,z));
    });
    data.decks.forEach(deck => {
      if (deck.used <= deck.length) return;
      // Keep the deck-end marker above cargo so overhang remains visible.
      const x = deck.name === 'top' ? deck.length : upperLength+deck.length;
      const z = (deck.name === 'top' ? upperHeight : lowerHeight)+Math.max(0.5,...deck.boxes.map(box=>box.shed_height_inches ? box.shed_height_inches/12 : 3.6))+0.15;
      line([x,0,z],[x,deckWidth,z],layer,
        {stroke:'#c02b2b','stroke-width':0.4,'stroke-dasharray':'0.9 0.7'});
    });
    // Foreground tandem tires and labels stay visible beside assigned cargo.
    [rear-13, rear-8].forEach(x => wheel(x, deckWidth+0.3, layer));
    textAt('FRONT / HITCH', -3, -4, upperHeight+1.2, layer, 1.5);
    textAt(`TOP DECK · ${upperLength} ft`, upperLength/2,
      deckWidth+9, -1, layer, 1.6);
    textAt(`LOWER DECK · ${lower.length} ft`, upperLength+lower.length/2,
      deckWidth+9, -1, layer, 1.6);
    const farthest = Math.max(rear, upperLength+lower.used, upper.used);
    const widest = Math.max(deckWidth, ...all.map(item=>item.w));
    const bounds = [];
    const leftEdge = Math.min(-5, (deckWidth-widest)/2-3);
    const rightEdge = Math.max(deckWidth+11, (deckWidth+widest)/2+11);
    for (const x of [-4,farthest]) for (const y of [leftEdge,rightEdge])
      for (const z of [-2,upperHeight+Math.max(0.5,...all.map(item=>item.height))+2])
        bounds.push(project(x,y,z));
    const xs = bounds.map(p=>p[0]), ys = bounds.map(p=>p[1]);
    const minX = Math.min(...xs)-5, maxX = Math.max(...xs)+5;
    const minY = Math.min(...ys)-5, maxY = Math.max(...ys)+5;
    const w = (maxX-minX)/zoom, h = (maxY-minY)/zoom;
    canvas.setAttribute('viewBox', `${(minX+maxX-w)/2} ${(minY+maxY-h)/2} ${w} ${h}`);
  }
  Object.entries(colors).filter(([key]) => key !== 'item').forEach(([key, shades]) => {
    const row = document.createElement('div');
    const marker = document.createElement('span');
    marker.style.cssText = `display:inline-block;width:0.9em;height:0.9em;margin-right:0.5em;background:${shades[0]}`;
    row.append(marker, key);
    legend.appendChild(row);
  });
  const allowanceRow = document.createElement('div');
  const allowanceMarker = document.createElement('span');
  allowanceMarker.style.cssText = 'display:inline-block;width:0.9em;height:0.9em;margin-right:0.5em;background:#f4b740;border:1px dashed #9a6700';
  allowanceRow.append(allowanceMarker, 'clamps, gaps, and deck clearance');
  legend.appendChild(allowanceRow);
  canvas.addEventListener('pointerdown', event => {
    drag = {x:event.clientX, y:event.clientY};
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove', event => {
    if (!drag) return;
    angle += (event.clientX-drag.x)*0.008;
    elevation = Math.max(-1.45,Math.min(1.45,elevation+(event.clientY-drag.y)*0.005));
    drag = {x:event.clientX,y:event.clientY};
    draw();
  });
  canvas.addEventListener('pointerup', () => { drag = null; });
  canvas.addEventListener('pointercancel', () => { drag = null; });
  canvas.addEventListener('wheel', event => {
    event.preventDefault();
    zoom = Math.max(0.5,Math.min(3,zoom*(event.deltaY < 0 ? 1.1 : 0.9)));
    draw();
  }, {passive:false});
  document.getElementById('load-view-left').addEventListener('click', () => {angle -= 0.25;draw();});
  document.getElementById('load-view-right').addEventListener('click', () => {angle += 0.25;draw();});
  document.getElementById('load-view-top').addEventListener('click', () => { elevation = 1.45; draw(); });
  document.getElementById('load-view-bottom').addEventListener('click', () => { elevation = -1.45; draw(); });
  document.getElementById('load-view-reset').addEventListener('click', () => {
    angle = -0.7; elevation = 0.65; zoom = 1; draw();
  });
  document.querySelectorAll('.js-edit-shed-height').forEach(button => {
    button.addEventListener('click', () => openHeightOverride(
      button.dataset.shedId, button.dataset.heightInches, button.dataset.heightNote
    ));
  });
  draw();
}
initLoadVisualization();
document.body.addEventListener('htmx:afterSettle', event => {
  if (event.detail.target && event.detail.target.id === 'deck-panels') {
    initLoadVisualization();
  }
});

// A read-only projection of the planner's deck lists. No packing decisions are made here.
const loadView = {angle: -0.38, elevation: 0.55, zoom: 1, selected: null};
function initLoadVisualization() {
  const canvas = document.getElementById('load-visualization');
  const payload = document.getElementById('load-visualization-data');
  if (!canvas || !payload || canvas.dataset.initialized) return;
  canvas.dataset.initialized = 'true';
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
  const [upper, lower] = data.decks;
  const lowerHeight = lower.height_inches / 12;
  const upperHeight = upper.height_inches / 12;
  const deckThickness = 0.5; // Six inches, so the trailer is visible from above and below.
  let {angle, elevation, zoom} = loadView;
  let drag = null;

  function openHeightOverride(shedId) {
    const form = document.getElementById('shed-height-override-form');
    const box = data.decks.flatMap(deck => deck.boxes).find(item => item.shed_id === Number(shedId));
    if (!box) return;
    document.getElementById('shed-height-override-title').textContent = 'Shed height · ' + box.label;
    const totalInches = Number(box.shed_height_inches);
    const note = box.height_override_note || '';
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
    const radius = Math.min(1.5, lowerHeight / 2);
    const axle = radius;
    const ring = [];
    const hub = [];
    for (let i = 0; i < 24; i++) {
      const theta = i * Math.PI / 12;
      ring.push([x + radius * Math.cos(theta), y, axle + radius * Math.sin(theta)]);
      hub.push([x + radius * 0.4 * Math.cos(theta), y, axle + radius * 0.4 * Math.sin(theta)]);
    }
    line([x, y, axle], [x, y, lowerHeight - deckThickness], parent, {'stroke-width': 0.85});
    polygon(ring, '#263240', parent, {'stroke-width': 0.2});
    polygon(hub, '#b8c3cb', parent, {'stroke-width': 0.13});
  }
  function draw() {
    canvas.replaceChildren();
    const layer = node('g');
    canvas.appendChild(layer);
    const all = [];
    Object.assign(loadView, {angle, elevation, zoom});
    const side = Math.abs(elevation) < 0.22;
    const straightSide = Math.abs(elevation) < 0.001 && Math.abs(angle) < 0.001;
    const frontFacing = Math.sin(angle) < 0;
    const nearSide = Math.cos(angle) >= 0;
    const upperLength = upper.length, rear = upperLength + lower.length;
    const lowerBottom = lowerHeight - deckThickness, upperBottom = upperHeight - deckThickness;

    // Draw both decks as closed six-inch slabs so the trailer reads from every angle.
    function deckSlab(x1, x2, bottom, top, topColor, sideColor) {
      const end = frontFacing ? x1 : x2;
      const edge = nearSide ? deckWidth : 0;
      polygon([[end,0,bottom],[end,deckWidth,bottom],[end,deckWidth,top],[end,0,top]], sideColor, layer);
      polygon([[x1,edge,bottom],[x2,edge,bottom],[x2,edge,top],[x1,edge,top]], sideColor, layer);
      const face = elevation >= 0 ? top : bottom;
      polygon([[x1,0,face],[x2,0,face],[x2,deckWidth,face],[x1,deckWidth,face]], topColor, layer, {'stroke-width':0.25});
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
        const height = box.ground_height_inches != null
          ? Number(box.ground_height_inches) / 12 - deckZ : 3.6;
        all.push({box, index, x, y:cy, w, deckZ, height,
          depth: Math.sin(angle) * (x + box.length / 2)});
      });
    });
    all.sort((a,b) => a.depth-b.depth).forEach(({box,index,x,y,w,deckZ,height}) => {
      const x2 = x+box.length, y2 = y+w, z = deckZ+height;
      const clampStatus = box.clamps_required ? 'Clamps required' :
        (box.clamps_reviewed ? 'No clamps' : 'Review clamps');
      const group = node('g', {tabindex:'0', role:'button',
        'aria-label':`${box.label}, ${box.kind}, ${box.length} feet long${box.shed_id ? ', ' + clampStatus : ''}${box.kind === 'shed' && box.is_kit ? ', KIT' : ''}`});
      layer.appendChild(group);
      const shades = colors[box.kind] || colors.item;
      // Draw only the faces toward the camera. Hidden faces used to cover the roof.
      const end = frontFacing ? x : x2;
      const edge = nearSide ? y2 : y;
      const face = elevation >= 0 ? z : deckZ;
      const key = box.kind + '-' + box.id;
      group.dataset.item = key;
      if (loadView.selected === key) group.classList.add('selected-cargo');
      polygon([[end,y,deckZ],[end,y2,deckZ],[end,y2,z],[end,y,z]], shades[1], group);
      polygon([[x,edge,deckZ],[x2,edge,deckZ],[x2,edge,z],[x,edge,z]], shades[0], group);
      polygon([[x,y,face],[x2,y,face],[x2,y2,face],[x,y2,face]], shades[2], group);
      const frontEaves = (box.front_eaves_inches || 0) / 12;
      const rearEaves = (box.rear_eaves_inches || 0) / 12;
      const clamp = box.clamp_inches / 12;
      const gap = box.margin_inches / 12;
      const allowanceAttrs = {stroke:'#9a6700','stroke-dasharray':'0.35 0.2'};
      if (frontEaves > 0) {
        polygon([[x-frontEaves,y,face],[x,y,face],
          [x,y2,face],[x-frontEaves,y2,face]], shades[2], group);
      }
      if (rearEaves > 0) {
        polygon([[x2,y,face],[x2+rearEaves,y,face],
          [x2+rearEaves,y2,face],[x2,y2,face]], shades[2], group);
      }
      function allowance(start, width, fill) {
        if (!width) return;
        polygon([[start,y,face],[start+width,y,face],[start+width,y2,face],[start,y2,face]],
          fill, group, allowanceAttrs);
      }
      allowance(x2 + rearEaves, clamp, '#dd6b20');
      allowance(x2 + rearEaves + clamp, gap, '#f4b740');
      const title = node('title');
      title.textContent = `${box.label} — ${box.kind}; base ${box.length} ft; NED front eaves ${box.front_eaves_inches} in; NED rear eaves ${box.rear_eaves_inches} in; clamps ${box.clamp_inches} in; gap after ${box.margin_inches} in; top deck overhang ${box.top_deck_overhang_inches} in; front clearance ${box.front_clearance_inches} in; total ${box.allocated_length.toFixed(2)} ft${box.width ? `, ${box.width} ft wide` : ', width unavailable'}${box.beyond_deck ? '; extends beyond deck length' : ''}`;
      group.appendChild(title);
      if (box.kind === 'shed') {
        const [labelX, labelY] = project(x+box.length/2, side ? edge : y+w/2, side ? deckZ+height/2 : face+0.1);
        const label = node('text', {x:labelX, y:labelY, fill:'#10283b',
          'text-anchor':'middle', 'font-weight':'700', 'font-size':Math.min(1.85, box.length/5.6),
          'paint-order':'stroke', stroke:'#e6f2ff', 'stroke-width':0.25});
        const serial = node('tspan', {x:labelX, dy:0});
        serial.textContent = box.label || 'Shed';
        const specs = node('tspan', {x:labelX, dy:1.5, 'font-size':0.95,
          'font-weight':'600'});
        specs.textContent = [box.shed_style, box.shed_size].filter(Boolean).join(' · ');
        if (specs.textContent.length * 0.5 > box.length) {
          specs.setAttribute('textLength', Math.max(1, box.length - 0.6));
          specs.setAttribute('lengthAdjust', 'spacingAndGlyphs');
        }
        label.append(serial, specs);
        group.appendChild(label);
        if (box.clamps_required) {
          const badge = node('text', {x:labelX, y:labelY-2.5, 'text-anchor':'middle',
            'font-size':1.25, 'font-weight':'800', fill:'#542800',
            'paint-order':'stroke', stroke:'#ffdf80', 'stroke-width':0.35});
          badge.textContent = 'CLAMPS';
          group.appendChild(badge);
        }
        if (box.is_kit) {
          group.appendChild(node('rect', {x:labelX-1.5, y:labelY+2.1,
            width:3, height:1.5, rx:0.25, fill:'#fff3cd', 'aria-hidden':'true'}));
          const kit = node('text', {x:labelX, y:labelY+3.2,
            'text-anchor':'middle', 'font-size':1, 'font-weight':'700', fill:'#10283b'});
          kit.textContent = 'KIT';
          group.appendChild(kit);
        }
      } else if (box.length >= 6) {
        textAt(String(index+1),x+box.length/2,y+w/2,z+0.1,group);
      }
      const select = () => {
        loadView.selected = key;
        canvas.querySelector('.selected-cargo')?.classList.remove('selected-cargo');
        group.classList.add('selected-cargo');
        document.querySelectorAll('#shed-positions li').forEach(row => {
          row.classList.toggle('active-shed', row.id === 'shed-position-' + box.shed_id);
        });
        const measure = n => Math.floor(n / 12) + '′ ' + (n % 12) + '″';
        const heading = document.createElement('strong');
        heading.textContent = [box.label, box.shed_style, box.shed_size || box.kind].filter(Boolean).join(' · ');
        const description = document.createElement('div');
        description.className = 'mb-1';
        const parts = [box.allocated_length.toFixed(2) + ' ft allocated'];
        if (box.shed_id) {
          parts.push(measure(box.shed_height_inches) + ' shed height',
            measure(box.ground_height_inches) + ' above ground', clampStatus);
        }
        description.textContent = parts.join(' · ');
        detail.replaceChildren(heading, description);
        if (box.height_override_note) {
          const note = document.createElement('div');
          note.textContent = box.height_override_note;
          detail.appendChild(note);
        }
        if (box.height_alert) {
          const alert = document.createElement('div');
          alert.className = `alert alert-${box.height_alert.level} py-2`;
          alert.textContent = `${box.height_alert.label}: ${box.height_alert.message}`;
          detail.appendChild(alert);
        }
        if (box.shed_id && canvas.dataset.heightEditUrl) {
          const controls = document.createElement('a');
          controls.href = `#shed-position-${box.shed_id}`;
          controls.className = 'btn btn-sm btn-outline-secondary me-2';
          controls.textContent = 'Position and clamps';
          detail.appendChild(controls);

          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'btn btn-sm btn-outline-primary';
          button.textContent = box.has_height_override ? 'Edit shed height' : 'Set shed height';
          button.addEventListener('click', () => openHeightOverride(box.shed_id));
          detail.appendChild(button);
        }
      };
      if (loadView.selected === key && !detail.dataset.restored) {
        detail.dataset.restored = 'true';
        select();
      }
      group.addEventListener('click',select);
      group.addEventListener('keydown',event => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault(); select();
        }
      });
    });
    data.decks.forEach(deck => {
      if (deck.remaining_inches >= 0) return;
      // Keep the deck-end marker above cargo so overhang remains visible.
      const x = deck.name === 'top' ? deck.length : upperLength+deck.length;
      const z = (deck.name === 'top' ? upperHeight : lowerHeight)+Math.max(0.5,...deck.boxes.map(box=>box.ground_height_inches != null ? Number(box.ground_height_inches)/12 - Number(deck.height_inches)/12 : 3.6))+0.15;
      line([x,0,z],[x,deckWidth,z],layer,
        {stroke:'#c02b2b','stroke-width':0.4,'stroke-dasharray':'0.9 0.7'});
    });
    // Foreground tandem tires and labels stay visible beside assigned cargo.
    if (Math.abs(Math.cos(elevation)) > 0.1) {
      for (const offset of [0.30, 0.19]) {
        wheel(rear - lower.length * offset, nearSide ? deckWidth + 0.3 : -0.3, layer);
      }
    }
    // In a true side elevation the common ground-height datum must coincide
    // with the calculated highest shed; labels do not define physical height.
    if (straightSide && data.highest_point) {
      const z = Number(data.highest_point.height_inches) / 12;
      line([0,0,z],[Math.max(rear, upperLength + lower.used, upper.used),0,z],layer,
        {stroke:'#475569','stroke-width':0.12,'stroke-dasharray':'0.45 0.3'});
    }
    textAt(`TOP DECK · ${upperLength} ft`, upperLength/2,
      deckWidth+6, -2, layer, 1.35);
    textAt(`LOWER DECK · ${lower.length} ft`, upperLength+lower.length/2,
      deckWidth+6, -2, layer, 1.35);
    const farthest = Math.max(rear, upperLength+lower.used, upper.used);
    const widest = Math.max(deckWidth, ...all.map(item=>item.w));
    const bounds = [];
    const leftEdge = Math.min(-4, (deckWidth-widest)/2-2);
    const rightEdge = Math.max(deckWidth+7, (deckWidth+widest)/2+11);
    for (const x of [-6,farthest]) for (const y of [leftEdge,rightEdge])
      for (const z of [-2,Math.max(upperHeight+3,...all.map(item=>item.deckZ+item.height))+1])
        bounds.push(project(x,y,z));
    const xs = bounds.map(p=>p[0]), ys = bounds.map(p=>p[1]);
    const minX = Math.min(...xs)-2, maxX = Math.max(...xs)+2;
    const minY = Math.min(...ys)-2, maxY = Math.max(...ys)+2;
    const w = (maxX-minX)/zoom, h = (maxY-minY)/zoom;
    canvas.setAttribute('viewBox', `${(minX+maxX-w)/2} ${(minY+maxY-h)/2} ${w} ${h}`);
  }
  const kinds = new Set(data.decks.flatMap(deck => deck.boxes.map(box => box.kind)));
  Object.entries(colors).filter(([key]) => kinds.has(key)).forEach(([key, shades]) => {
    const row = document.createElement('div');
    const marker = document.createElement('span');
    marker.style.cssText = `display:inline-block;width:0.9em;height:0.9em;margin-right:0.5em;background:${shades[0]}`;
    row.append(marker, key);
    legend.appendChild(row);
  });
  const allowanceRow = document.createElement('div');
  const allowanceMarker = document.createElement('span');
  allowanceMarker.style.cssText = 'display:inline-block;width:0.9em;height:0.9em;margin-right:0.5em;background:#f4b740;border:1px dashed #9a6700';
  const clampMarker = allowanceMarker.cloneNode();
  clampMarker.style.background = '#dd6b20';
  clampMarker.style.marginLeft = '1rem';
  allowanceRow.append(allowanceMarker, 'gaps and deck clearance', clampMarker, 'clamp allowance');
  legend.appendChild(allowanceRow);
  canvas.addEventListener('pointerdown', event => {
    if (event.isPrimary) drag = {x: event.clientX, y: event.clientY};
  });
  canvas.addEventListener('pointermove', event => {
    if (!drag || !event.isPrimary) return;
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 5) return;
    canvas.setPointerCapture(event.pointerId);
    angle += dx * 0.008;
    elevation = Math.max(-Math.PI/2, Math.min(Math.PI/2, elevation + dy * 0.005));
    drag = {x: event.clientX, y: event.clientY, moved: true};
    draw();
  });
  for (const type of ['pointerup', 'pointercancel', 'lostpointercapture', 'pointerleave']) {
    canvas.addEventListener(type, () => { drag = null; });
  }
  function magnify(factor) {
    zoom = Math.max(0.5, Math.min(3, zoom * factor));
    draw();
  }
  canvas.addEventListener('wheel', event => {
    if (!event.shiftKey) return;
    event.preventDefault();
    magnify(event.deltaY < 0 ? 1.1 : 1/1.1);
  }, {passive:false});
  const presets = {
    left: () => { angle -= 0.25; },
    right: () => { angle += 0.25; },
    top: () => { angle = 0; elevation = Math.PI / 2; },
    bottom: () => { angle = 0; elevation = -Math.PI / 2; },
    side: () => { angle = 0; elevation = 0; },
    reset: () => { angle = -0.38; elevation = 0.55; zoom = 1; }
  };
  for (const [name, change] of Object.entries(presets)) {
    document.getElementById('load-view-' + name).addEventListener('click', () => { change(); draw(); });
  }
  document.getElementById('load-view-in').addEventListener('click', () => magnify(1.2));
  document.getElementById('load-view-out').addEventListener('click', () => magnify(1/1.2));
  document.querySelectorAll('.js-edit-shed-height').forEach(button => {
    button.addEventListener('click', () => openHeightOverride(button.dataset.shedId));
  });
  document.querySelectorAll('[data-select-shed]').forEach(button => {
    button.addEventListener('click', () => {
      canvas.querySelector(`[data-item="shed-${button.dataset.selectShed}"]`)?.dispatchEvent(new Event('click'));
    });
  });
  draw();
  // load_real_view.js adds the real-shapes view to each new plan.
  document.dispatchEvent(new Event('load-visualization:ready'));
}
initLoadVisualization();
document.body.addEventListener('htmx:afterSettle', event => {
  if (event.detail.target && event.detail.target.id === 'deck-panels') {
    initLoadVisualization();
  }
});


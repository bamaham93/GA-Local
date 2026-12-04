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
  let angle = -0.7;
  let elevation = 0.65;
  let zoom = 1;
  let drag = null;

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
      const group = node('g', {tabindex:'0', role:'button',
        'aria-label':`${box.label}, ${box.kind}, ${box.length} feet long`});
      layer.appendChild(group);
      const shades = colors[box.kind] || colors.item;
      polygon([[x,y,0],[x2,y,0],[x2,y,z],[x,y,z]], shades[1], group);
      polygon([[x2,y,0],[x2,y2,0],[x2,y2,z],[x2,y,z]], shades[0], group);
      polygon([[x,y,z],[x2,y,z],[x2,y2,z],[x,y2,z]], shades[2], group);
      const title = node('title');
      title.textContent = `${box.label} — ${box.kind}; ${box.length} ft long${box.width ? `, ${box.width} ft wide` : ', width unavailable'}${box.beyond_deck ? '; extends beyond deck length' : ''}`;
      group.appendChild(title);
      if (box.length >= 6) textAt(String(index+1),x+box.length/2,y+w/2,z+0.1,group);
      const select = () => {
        detail.textContent = title.textContent +
          '. Block height and placement are illustrative.';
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
  canvas.addEventListener('pointerdown', event => {
    drag = {x:event.clientX, y:event.clientY};
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove', event => {
    if (!drag) return;
    angle += (event.clientX-drag.x)*0.008;
    elevation = Math.max(0.15,Math.min(1.35,elevation+(event.clientY-drag.y)*0.005));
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
  document.getElementById('load-view-reset').addEventListener('click', () => {
    angle = -0.7; elevation = 0.65; zoom = 1; draw();
  });
  draw();
}
initLoadVisualization();
document.body.addEventListener('htmx:afterSettle', event => {
  if (event.detail.target && event.detail.target.id === 'deck-panels') {
    initLoadVisualization();
  }
});

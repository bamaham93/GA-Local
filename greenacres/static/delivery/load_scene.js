// The planned load drawn with the 3D Designer's own shed models.
// Positions, deck sizes and planned heights come from the load planner. Nothing here changes the plan.
//
// Scene axes, in feet: x runs back from the front of the top deck, y is up from the ground, and z points to
// the driver's left. Zero z is the middle of the trailer.
import * as THREE from '../shed_designer/vendor/three.module.min.js';
import { OrbitControls } from '../shed_designer/vendor/OrbitControls.js';
import { SIGHT, setHaze } from '../shed_designer/backdrops.js';
import { useCatalog } from '../shed_designer/colors.js';
import { heightAt } from '../shed_designer/geometry.js';
import { buildPlan } from '../shed_designer/plan.js';
import { buildShed } from '../shed_designer/shed.js';
import { suggestClamps } from './clamp_rules.js';
import { measure, shedDesign } from './load_shed.js';

const DECK_WIDTH = 8.5; // for drawing only: CrossCut does not record a trailer width
const DECK_THICKNESS = 0.5;
const LENS = 30;     // degrees, for views at an angle
const FLAT_LENS = 3; // nearly no perspective, so sizes near and far can be compared
const VIEWS = {
  reset: { from: [-0.45, 0.42, 1] },
  passenger: { from: [0.45, 0.42, -1] },
  bottom: { from: [0, -1, 0.0001] },
  side: { from: [0, 0.0001, 1], flat: true },
  front: { from: [-1, 0.0001, 0], flat: true, stacked: true }, // the sheds line up, so every tag goes above the load
  top: { from: [0, 1, 0.0001], flat: true, floorplan: true },
};
const CARGO_COLORS = { shed: '#91b9db', 'shade structure': '#26a69a', 'extra item': '#e9953e', 'shed part': '#9575cd', item: '#64748b' };
const paint = (color) => new THREE.MeshLambertMaterial({ color });

function block(length, height, width, material, x, y, z = 0) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(length, height, width), material);
  mesh.position.set(x + length / 2, y + height / 2, z);
  return mesh;
}

export class LoadScene {
  constructor() {
    const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setClearColor('#f3f6f8', 1);
    this.renderer = renderer;
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(LENS, 1, 0.5, 900);
    this.scene.add(new THREE.HemisphereLight('#ffffff', '#c9cbd0', 2.2));
    for (const [x, y, z, strength] of [[-25, 40, 30, 1.1], [30, 25, -30, 0.5]]) {
      const light = new THREE.DirectionalLight('#ffffff', strength);
      light.position.set(x, y, z);
      this.scene.add(light);
    }
    const canvas = renderer.domElement;
    // As in the schematic, a plain scroll moves the page and shift + scroll zooms.
    canvas.addEventListener('wheel', (event) => { if (!event.shiftKey) event.stopImmediatePropagation(); }, { capture: true });
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enablePan = false;
    this.controls.addEventListener('change', () => this.invalidate());
    this.controls.addEventListener('start', () => { this.preset = null; this.stacked = false; }); // turned by hand: leave the view alone
    canvas.addEventListener('webglcontextrestored', () => { renderer.setClearColor('#f3f6f8', 1); this.invalidate(); });
    this.raycaster = new THREE.Raycaster();
    let down = null;
    canvas.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
    canvas.addEventListener('pointerup', (e) => {
      if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 6) this.pick(e);
      down = null;
    });
    this.tags = document.createElement('div');
    this.watcher = new ResizeObserver(() => this.resize());
    this.backdrop = null; // on screen only: picture() draws the plan for the PDF and email without one
    this.sheds = new Map();
    this.stacked = false;
    this.floorplan = false; // the top view shows the Designer's floorplans in place of the sheds
    this.preset = 'reset'; // the view button last used, until someone turns the drawing by hand
  }

  setModels({ colors, sheds, clamp_policy: policy }) {
    useCatalog(colors);
    this.policy = policy;
    // Moving a shed asks for the facts again. Keep the models that did not change.
    const same = JSON.stringify(colors) === this.colors;
    this.colors = JSON.stringify(colors);
    for (const id of [...this.sheds.keys()]) {
      if (!same || JSON.stringify(sheds[id]) !== JSON.stringify(this.facts[id])) this.sheds.delete(id);
    }
    this.facts = sheds;
  }

  /** Surroundings from backdrops.js, or null for the plain background. */
  setBackdrop(backdrop) {
    this.backdrop?.dispose();
    this.backdrop = backdrop;
    if (backdrop) this.scene.add(backdrop.group);
    this.invalidate();
  }

  /** Drop the backdrop while the page prints. */
  setPrinting(on) { this.printing = on; if (this.load && this.container) this.draw(); }

  /** The flat views stand far outside the yard and are for measuring, and from below there is only the ground. */
  showBackdrop(distance) {
    const { backdrop, camera } = this;
    const shown = !!backdrop && !this.printing && camera.fov === LENS && camera.position.y > 1;
    if (backdrop) backdrop.group.visible = shown;
    setHaze(this.scene, shown ? backdrop : null, distance);
    this.tags.classList.toggle('in-yard', shown);
    if (!shown) return false;
    backdrop.group.position.x = this.loadLength / 2;
    backdrop.update(camera, this.controls.target);
    return true;
  }

  /** The drawn shed for an ID, built on first use, or { reason } when it can only be a box. */
  shed(id) {
    if (!this.sheds.has(id)) {
      const facts = this.facts[id];
      let result = { reason: facts?.reason || 'This shed is no longer on the load' };
      if (facts?.design) {
        try {
          const design = shedDesign(facts);
          result = { ...design, model: buildShed(design.config), plan: buildPlan(design.config) };
        } catch (error) {
          console.error(error);
          result = { reason: 'The Designer could not draw this shed' };
        }
      }
      this.sheds.set(id, result);
    }
    return this.sheds.get(id);
  }

  /** `clamps` marks the roof edges a clamp suggestion is about. */
  attach(container, comparison, data, { clamps = false } = {}) {
    this.watcher.disconnect();
    this.container = container;
    container.replaceChildren(this.renderer.domElement, this.tags);
    this.build(data, clamps ? suggestClamps(data, (id) => this.shed(id), this.policy) : null);
    this.compare(comparison, data);
    this.watcher.observe(container);
    this.resize();
    const selected = typeof loadView === 'undefined' ? null : loadView.selected; // global in load_visualization.js
    this.select(selected);
  }

  build(data, suggestions = null) {
    if (this.load) this.scene.remove(this.load);
    const load = this.load = new THREE.Group();
    this.items = new Map();
    this.anchors = [];
    this.tags.replaceChildren();
    const [upper, lower] = data.decks;
    const steel = paint('#53748b'), tire = paint('#263240');
    const top = upper.height_inches / 12, low = lower.height_inches / 12;
    load.add(block(upper.length, DECK_THICKNESS, DECK_WIDTH, steel, 0, top - DECK_THICKNESS));
    load.add(block(lower.length, DECK_THICKNESS, DECK_WIDTH, steel, upper.length, low - DECK_THICKNESS));
    if (top > low) load.add(block(0.4, top - low, DECK_WIDTH, steel, upper.length - 0.4, low - DECK_THICKNESS));
    load.add(block(2.5, 0.4, 1, steel, -2.5, top - DECK_THICKNESS), block(0.5, 2, 0.5, steel, -2.5, top - DECK_THICKNESS - 2));
    const radius = Math.min(1.5, low / 2);
    for (const back of [0.3, 0.19]) for (const side of [-1, 1]) {
      const wheel = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, 0.8, 24), tire);
      wheel.rotation.x = Math.PI / 2;
      wheel.position.set(upper.length + lower.length * (1 - back), radius, side * (DECK_WIDTH / 2 - 0.5));
      load.add(wheel);
    }
    const clear = (color, opacity) => new THREE.MeshLambertMaterial({ color, opacity, transparent: true, depthWrite: false, side: THREE.DoubleSide });
    const gap = clear('#f4b740', 0.4), clamp = clear('#dd6b20', 0.75);
    for (const deck of data.decks) {
      const start = deck.name === 'top' ? 0 : upper.length, y = deck.height_inches / 12;
      deck.boxes.forEach((box, i) => {
        const item = this.place(box, start + box.x, y);
        load.add(item.group);
        const suggestion = suggestions?.get(String(box.shed_id));
        if (suggestion?.status === 'required' && item.model) { item.edge = this.exposedEdge(box, suggestion.parts); item.group.add(item.edge); }
        this.items.set(`${box.kind}-${box.id}`, item);
        // The room kept clear, drawn at the roof edges it protects. The gap also covers what is above and below them.
        const keep = (name, from, inches, material, around = 0) => {
          if (inches > 0) load.add(Object.assign(this.clearance(box, from, inches / 12, y, material, around), { name }));
        };
        const front = start + box.x - box.front_eaves_inches / 12, rear = start + box.x + box.length + box.rear_eaves_inches / 12;
        const ahead = i ? deck.boxes[i - 1].margin_inches : box.front_clearance_inches;
        keep('clamp-room', front - box.clamp_inches / 12, box.clamp_inches, clamp);
        keep('gap-ahead', front - (box.clamp_inches + ahead) / 12, ahead, gap, data.minimum_gap_inches / 12);
        keep('gap-behind', rear, box.margin_inches, gap, data.minimum_gap_inches / 12);
      });
    }
    const total = this.loadLength = upper.length + lower.length;
    this.tag('Hitch', [-5, 0.5, 0], { faces: [-1, 0, 0], hideAt: -0.8 });
    this.tag('Rear', [total + 2, 0.5, 0], { faces: [1, 0, 0], hideAt: -0.8 });
    this.tag("Driver's side", [total / 2, 0, DECK_WIDTH / 2 + 5], { faces: [0, 0, 1] });
    this.tag('Passenger side', [total / 2, 0, -DECK_WIDTH / 2 - 5], { faces: [0, 0, -1] });
    this.outline = new THREE.BoxHelper(load, '#073970');
    this.outline.visible = false;
    load.add(this.outline);
    this.scene.add(load);
    load.updateMatrixWorld(true);
    this.showFloorplans(this.floorplan);
  }

  place(box, x, y) {
    const group = new THREE.Group();
    const shed = box.shed_id ? this.shed(String(box.shed_id)) : {};
    const planned = box.ground_height_inches == null ? 3.6 : box.ground_height_inches / 12 - y;
    let height = planned;
    if (shed.model) {
      height = shed.bounds.height;
      // Door sizes on the floorplan stay readable at trailer scale and when the shed is turned around.
      const turned = shed.loading.front_of_shed !== 'left';
      shed.plan.traverse((o) => { if (o.name === 'door-width') { o.rotation.z = (o.userData.upright ??= o.rotation.z) + (turned ? Math.PI : 0); o.scale.setScalar(2.5); } });
      shed.plan.position.y = 0.08; // just above the deck
      group.add(shed.model); // showFloorplans swaps in the floorplan
      group.position.set(x + box.length / 2, y, 0);
      // The model's left gable faces the hitch until it is turned around.
      group.rotation.y = turned ? Math.PI : 0;
    } else {
      group.add(block(box.length, planned, box.width || 8, paint(CARGO_COLORS[box.kind] || CARGO_COLORS.item), x, y));
    }
    const key = `${box.kind}-${box.id}`;
    group.userData.item = key;
    const flags = [box.clamps_required && 'CLAMPS', box.is_kit && 'KIT'].filter(Boolean).join(' · ');
    const tag = this.tag(box.label, [x + box.length / 2, y + height + 1, 0], {
      key, detail: [box.shed_style, box.shed_size].filter(Boolean).join(' · '), flags,
    });
    return { group, tag, height, flat: !shed.model, model: shed.model, plan: shed.plan };
  }

  /** Room kept clear past one end of an item, following its roof edge, and `around` feet above and below it. */
  clearance(box, from, length, deck, material, around) {
    const { surface, rakeBottom, loading, config } = box.shed_id ? this.shed(String(box.shed_id)) : {}, outline = new THREE.Shape();
    let points;
    if (surface && !box.is_kit) {
      const side = loading.front_of_shed === 'left' ? 1 : -1; // turned the way place() turns the shed
      const top = config.style === 'hip' ? surface.map(([z]) => [z, surface[0][1]]) : surface; // the end of a hip roof is level
      points = [...top.map(([z, y]) => [side * z, y + around]), ...surface.map(([z]) => [side * z, rakeBottom(z) - around]).reverse()];
    } else {
      const half = (box.width || 8) / 2, tall = (box.ground_height_inches == null ? 3.6 : box.ground_height_inches / 12 - deck) + around;
      points = [[-half, 0], [-half, tall], [half, tall], [half, 0]];
    }
    points.forEach(([z, y], i) => (i ? outline.lineTo(-z, y) : outline.moveTo(-z, y)));
    const mesh = new THREE.Mesh(new THREE.ExtrudeGeometry(outline, { depth: length, bevelEnabled: false }), material);
    mesh.rotation.y = Math.PI / 2; // outline x runs across the trailer, and the depth runs toward the rear
    mesh.position.set(from, deck, 0);
    return mesh;
  }

  /** A red line along the parts of the leading roof edge that need a clamp. */
  exposedEdge(box, parts) {
    const { surface, bounds, loading } = this.shed(String(box.shed_id)), edge = new THREE.Group(), red = new THREE.MeshBasicMaterial({ color: '#d7263d' });
    const turned = loading.front_of_shed !== 'left', side = turned ? 1 : -1; // see roofLine in clamp_rules.js
    const roof = surface.map(([z, y]) => [side * z, y]).sort((a, b) => a[0] - b[0]);
    edge.name = 'exposed-edge';
    for (const [from, to] of parts) {
      const across = [from, ...roof.map(([x]) => x).filter((x) => x > from && x < to), to];
      for (let i = 1; i < across.length; i++) {
        // Inside the shed's own group, which is turned around with it.
        const [a, b] = [across[i - 1], across[i]].map((x) => new THREE.Vector3((turned ? 1 : -1) * bounds.length / 2, heightAt(roof, x, roof[0][1]), side * x));
        if (a.distanceTo(b) < 0.05) continue;
        const bar = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.1, a.distanceTo(b), 8), red);
        bar.position.copy(a).add(b).multiplyScalar(0.5);
        bar.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), b.clone().sub(a).normalize());
        edge.add(bar);
      }
    }
    return edge;
  }

  tag(text, position, { key, detail, flags, faces, hideAt = -0.05 } = {}) {
    const element = document.createElement(key ? 'button' : 'span');
    element.className = 'load-tag';
    const title = document.createElement(key ? 'strong' : 'span');
    title.textContent = text;
    element.append(title);
    if (detail) element.append(Object.assign(document.createElement('span'), { textContent: detail, className: 'detail' }));
    if (flags) {
      const flag = document.createElement('div');
      flag.className = 'flag';
      flag.textContent = flags;
      element.append(flag);
    }
    if (key) {
      element.type = 'button';
      element.addEventListener('click', () => this.choose(key));
    }
    this.tags.append(element);
    this.anchors.push({ element, position: new THREE.Vector3(...position), faces: faces && new THREE.Vector3(...faces), hideAt, stacks: !!key });
    return element;
  }

  /** Selecting goes through the schematic, which fills in the details below the drawing and then calls select(). */
  choose(key) {
    document.querySelector(`#load-visualization [data-item="${CSS.escape(key)}"]`)?.dispatchEvent(new Event('click'));
  }

  select(key) {
    if (!this.items) return;
    const item = this.items.get(key);
    for (const { tag } of this.items.values()) tag.classList.toggle('selected', tag === item?.tag);
    this.outline.visible = !!item;
    if (item) this.outline.setFromObject(item.group);
    this.invalidate();
  }

  pick(event) {
    const r = this.renderer.domElement.getBoundingClientRect();
    this.raycaster.setFromCamera(new THREE.Vector2(((event.clientX - r.left) / r.width) * 2 - 1, 1 - ((event.clientY - r.top) / r.height) * 2), this.camera);
    let hit = this.raycaster.intersectObjects([...this.items.values()].map((item) => item.group), true)[0]?.object;
    while (hit && !hit.userData.item) hit = hit.parent;
    if (hit) this.choose(hit.userData.item);
  }

  showFloorplans(on) {
    this.floorplan = on;
    this.controls.enableRotate = !on;
    for (const { group, model, plan, edge } of this.items.values()) if (model) {
      if (edge) edge.visible = !on;
      group.remove(on ? model : plan);
      group.add(on ? plan : model);
    }
  }

  look(name) {
    const turning = name === 'left' || name === 'right';
    if (turning && this.floorplan) this.look('reset'); // a floorplan only makes sense from above
    if (turning) this.stacked = false;
    if (turning || name === 'in' || name === 'out') this.preset = null;
    else this.preset = name;
    const box = new THREE.Box3().setFromObject(this.load), center = box.getCenter(new THREE.Vector3());
    const offset = this.camera.position.clone().sub(this.controls.target);
    if (name === 'in' || name === 'out') offset.multiplyScalar(name === 'in' ? 1 / 1.2 : 1.2);
    else if (turning) offset.applyAxisAngle(new THREE.Vector3(0, 1, 0), name === 'left' ? 0.25 : -0.25);
    else {
      const { from, flat, floorplan, stacked } = VIEWS[name], direction = new THREE.Vector3(...from).normalize();
      this.showFloorplans(!!floorplan);
      this.stacked = !!stacked;
      this.loadTop = box.max.y;
      // Room for the tags: one row, or all of them above the load.
      const rows = [...this.items.values()].reduce((sum, { tag }) => sum + tag.offsetHeight + 4, 0) / (this.container.clientHeight || 1);
      box.max.y += stacked ? (box.max.y - box.min.y) * Math.min(1.5, rows / Math.max(0.3, 0.88 - rows)) : 1.5;
      box.getCenter(center);
      this.camera.fov = flat ? FLAT_LENS : LENS;
      this.camera.updateProjectionMatrix();
      offset.copy(direction).multiplyScalar(this.fit(box, direction, center));
      this.controls.target.copy(center);
    }
    this.camera.position.copy(this.controls.target).add(offset);
    this.controls.update();
    this.invalidate();
  }

  /** Distance that fits the whole load in view, with room for the tags. */
  fit(box, direction, center) {
    const camera = this.camera.clone(), points = [];
    camera.far = 1e5;
    camera.updateProjectionMatrix();
    for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) points.push(new THREE.Vector3(x, y, z));
    let near = 5, far = 5000;
    for (let i = 0; i < 34; i++) {
      const middle = (near + far) / 2;
      camera.position.copy(center).addScaledVector(direction, middle);
      camera.lookAt(center);
      camera.updateMatrixWorld();
      const fits = points.every((p) => { const q = p.clone().project(camera); return q.z < 1 && Math.abs(q.x) < 0.94 && Math.abs(q.y) < 0.92; });
      if (fits) far = middle; else near = middle;
    }
    return far;
  }

  resize() {
    const width = this.container.clientWidth, height = this.container.clientHeight;
    if (!width || !height) return;
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.tags.classList.toggle('compact', width < 600);
    if (this.preset) this.look(this.preset); // keep the whole load in view at the new size
    this.draw();
  }

  invalidate() {
    this.frame ??= requestAnimationFrame(() => { this.frame = null; this.draw(); });
  }

  draw() {
    const view = this.camera.position.clone().sub(this.controls.target), distance = view.length();
    view.normalize();
    // Keep the depth range close around the load. The flat lens stands a long way back.
    this.camera.near = Math.max(0.5, distance - 120);
    this.camera.far = distance + 120;
    if (this.showBackdrop(distance)) this.camera.far = SIGHT;
    this.camera.updateProjectionMatrix();
    this.renderer.render(this.scene, this.camera);
    const width = this.container.clientWidth, height = this.container.clientHeight, placed = [];
    const ceiling = (1 - new THREE.Vector3(this.controls.target.x, this.loadTop + 0.3, 0).project(this.camera).y) / 2 * height;
    const spots = this.anchors.map((anchor) => ({ ...anchor, at: anchor.position.clone().project(this.camera) }));
    for (const { element, at, faces, hideAt, stacks } of spots.sort((a, b) => a.at.z - b.at.z)) {
      // A label on the far side would show through the load, except from well above or below.
      element.hidden = at.z > 1 || (!!faces && faces.dot(view) < hideAt && Math.abs(view.y) < 0.8);
      const half = element.offsetWidth / 2 + 2, x = Math.min(width - half, Math.max(half, (at.x + 1) / 2 * width));
      let y = (1 - at.y) / 2 * height;
      if (stacks && !element.hidden) {
        if (this.stacked) y = Math.min(y, ceiling - element.offsetHeight / 2);
        // The nearest shed's tag stays put. Tags behind it move up until they are clear.
        const w = half, h = element.offsetHeight / 2 + 2;
        for (let hit; (hit = placed.find((p) => Math.abs(p.x - x) < p.w + w && Math.abs(p.y - y) < p.h + h - 0.5));) y = hit.y - hit.h - h;
        placed.push({ x, y, w, h });
      }
      element.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
    }
  }

  dispose() {
    this.watcher.disconnect();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }

  /** A JPEG of the plan. `side` (from the driver's side) and `top` (floorplans, as in Top view) are flat, cover
   *  drawing.frame and are labeled by the PDF. `guide` is at an angle from the driver's side, as Load Review opens.
   *  `email` is from the passenger side, with a title and the T1 and L1 positions that the email's text uses. */
  picture(name, { plan, frame, title }) {
    this.build(plan);
    this.showFloorplans(name === 'top');
    if (name === 'side') return this.sidePicture(frame);
    if (name === 'top') return this.topPicture(frame);
    return name === 'email' ? this.viewPicture(plan, { title, codes: true }) : this.viewPicture(plan, { driver: true });
  }

  render(camera, width, height) {
    const { renderer } = this;
    renderer.setPixelRatio(1);
    renderer.setClearColor('#ffffff', 1);
    renderer.setSize(width, height, false);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    renderer.render(this.scene, camera);
    return renderer.domElement;
  }

  sidePicture({ x_from: from, x_to: to, height }) {
    const width = 2000, camera = new THREE.OrthographicCamera((from - to) / 2, (to - from) / 2, height / 2, -height / 2, 1, 300);
    camera.position.set((from + to) / 2, height / 2, 100);
    return this.render(camera, width, Math.round(width * height / (to - from))).toDataURL('image/jpeg', 0.9);
  }

  topPicture({ x_from: from, x_to: to, half_width: half }) {
    const width = 2000, camera = new THREE.OrthographicCamera((from - to) / 2, (to - from) / 2, half, -half, 1, 300);
    camera.position.set((from + to) / 2, 100, 0);
    camera.up.set(0, 0, -1); // passenger side at the top, as in Top view
    // Print gable door sizes over the shading for the gap they sit in.
    this.load.traverse((o) => { if (o.name === 'door-width') { o.renderOrder = 1; o.material.depthTest = false; } });
    camera.lookAt((from + to) / 2, 0, 0);
    return this.render(camera, width, Math.round(width * 2 * half / (to - from))).toDataURL('image/jpeg', 0.9);
  }

  viewPicture(plan, { title = '', codes = false, driver = false }) {
    const width = 1600, margin = 40, header = title ? 110 : 10, labels = 130, near = driver ? 1 : -1;
    const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 1, 600);
    const box = new THREE.Box3().setFromObject(this.load), center = box.getCenter(new THREE.Vector3());
    camera.position.copy(center).add(new THREE.Vector3(...(driver ? VIEWS.reset.from : [0.3, 0.32, -1])).normalize().multiplyScalar(200));
    camera.lookAt(center);
    camera.updateMatrixWorld();
    // Fit the load itself, so the picture has no wasted space.
    let left = Infinity, right = -Infinity, low = Infinity, high = -Infinity;
    const seen = (point) => point.clone().applyMatrix4(camera.matrixWorldInverse);
    this.load.traverse((o) => {
      if (!o.isMesh) return;
      const part = new THREE.Box3().setFromObject(o);
      for (const x of [part.min.x, part.max.x]) for (const y of [part.min.y, part.max.y]) for (const z of [part.min.z, part.max.z]) {
        const p = seen(new THREE.Vector3(x, y, z));
        left = Math.min(left, p.x); right = Math.max(right, p.x); low = Math.min(low, p.y); high = Math.max(high, p.y);
      }
    });
    const scale = (width - 2 * margin) / (right - left);
    const height = Math.round((high - low) * scale + header + labels + 50);
    Object.assign(camera, { left: left - margin / scale, right: right + margin / scale,
      top: high + (header + labels) / scale, bottom: low - 50 / scale });
    const canvas = Object.assign(document.createElement('canvas'), { width, height });
    const pen = canvas.getContext('2d');
    pen.drawImage(this.render(camera, width, height), 0, 0);
    const place = (x, y, z) => { const p = seen(new THREE.Vector3(x, y, z)); return [margin + (p.x - left) * scale, header + labels + (high - p.y) * scale]; };
    const write = (text, x, y, size, { bold = false, align = 'left', color = '#10283b' } = {}) => {
      pen.font = `${bold ? '700' : '400'} ${size}px Arial, Helvetica, sans-serif`;
      Object.assign(pen, { textAlign: align, textBaseline: 'top', fillStyle: color, strokeStyle: '#ffffff', lineWidth: 7, lineJoin: 'round' });
      pen.strokeText(text, x, y); // keeps a label readable where it crosses a taller neighbor
      pen.fillText(text, x, y);
    };
    if (title) {
      write(title, margin, 20, 38, { bold: true });
      write("Planned layout from the passenger side. For reference; the driver decides the final loading.", margin, 66, 24, { color: '#51626f' });
    }
    const [upper, lower] = plan.decks;
    const end = { bold: true, color: '#8b3c16' };
    write('REAR', ...place(upper.length + lower.length, 1.5, near * DECK_WIDTH / 2), 24, { ...end, align: driver ? 'right' : 'left' });
    write('HITCH', driver ? margin : width - margin, place(-2.5, 1, 0)[1] - 6, 24, { ...end, align: driver ? 'left' : 'right' });
    for (const [deck, start, prefix] of [[upper, 0, 'T'], [lower, upper.length, 'L']]) deck.boxes.forEach((box, i) => {
      const { height: tall, flat } = this.items.get(`${box.kind}-${box.id}`), middle = start + box.x + box.length / 2;
      const y = deck.height_inches / 12 + tall, [x] = place(middle, y, 0);
      const top = place(middle, y, flat ? (box.width || 8) / 2 : 0)[1]; // a flat top is highest along its far edge
      const room = Math.abs(place(middle + box.length / 2, y, 0)[0] - place(middle - box.length / 2, y, 0)[0]) - 12;
      const flags = [box.clamps_required && 'CLAMPS', box.is_kit && 'KIT'].filter(Boolean).join(' · ');
      const lines = [[codes ? `${prefix}${i + 1} · ${box.label}` : box.label, 28, true], [box.shed_style || box.kind, 21], [box.shed_size, 21], [flags, 21, true, '#7a3b00']]
        .filter(([text]) => text).map(([text, size, bold, color]) => {
          pen.font = `${bold ? '700' : '400'} ${size}px Arial, Helvetica, sans-serif`;
          return [text, Math.max(13, Math.min(size, size * room / pen.measureText(text).width)), { bold, color, align: 'center' }];
        });
      let at = top - 14 - lines.reduce((sum, [, size]) => sum + size * 1.2, 0);
      for (const [text, size, options] of lines) { write(text, x, at, size, options); at += size * 1.2; }
    });
    return canvas.toDataURL('image/jpeg', 0.88);
  }

  /** Drawn sizes beside the planner's. The planner's numbers still decide every alert and allowance. */
  compare(target, data) {
    const cell = (tag, text, className = '') => Object.assign(document.createElement(tag), { textContent: text, className });
    const row = (tag, values) => {
      const tr = document.createElement('tr');
      tr.append(...values.map(([text, className], i) => cell(tag === 'th' || i === 0 ? 'th' : 'td', text, className)));
      return tr;
    };
    const difference = (inches) => (inches === 0 ? 'Same' : `${Math.abs(inches) < 12 ? `${Math.abs(inches)}"` : measure(inches)} ${inches > 0 ? 'more' : 'less'}`);
    const table = Object.assign(document.createElement('table'), { className: 'table table-sm table-bordered align-middle small mb-1' });
    const head = table.createTHead(), body = table.createTBody();
    head.className = 'table-light';
    const group = document.createElement('tr');
    for (const [text, rows, columns] of [['Shed', 2, 1], ['Facing on the truck', 2, 1], ['Height', 1, 3], ['Length with eaves', 1, 3]]) {
      group.append(Object.assign(cell('th', text), { rowSpan: rows, colSpan: columns }));
    }
    head.append(group, row('th', [['Planned'], ['Drawn'], ['Drawn is'], ['Planned'], ['Drawn'], ['Drawn is']]));
    let highest = null;
    for (const deck of data.decks) for (const box of deck.boxes) {
      if (!box.shed_id) continue;
      const shed = this.shed(String(box.shed_id));
      if (!shed.model) {
        body.append(row('td', [[box.label], [shed.reason], [measure(box.shed_height_inches)], ['—'], ['—'], ['—'], ['—'], ['—']]));
        highest = Math.max(highest ?? 0, box.ground_height_inches);
        continue;
      }
      const height = shed.bounds.height * 12, length = shed.bounds.length * 12;
      const planned = box.length * 12 + box.eaves_inches;
      highest = Math.max(highest ?? 0, deck.height_inches + height);
      const { rule, reason, unmet } = shed.loading;
      const notes = [rule ? rule[0].toUpperCase() + rule.slice(1) : `Direction not known: ${reason}. Drawn with the left gable at the rear`];
      if (unmet.length) notes.push(`Not possible as well: ${unmet.join(', ')}`);
      if (shed.guessed) notes.push(`${shed.guessed} door or window position${shed.guessed === 1 ? '' : 's'} not saved, drawn where the Designer suggests`);
      if (shed.left) notes.push(`${shed.left} not drawn, no room found`);
      body.append(row('td', [[box.label], [notes.join('. ') + '.'],
        [measure(box.shed_height_inches) + (box.has_height_override ? ' (entered)' : '')], [measure(height)], [difference(Math.round(height) - box.shed_height_inches)],
        [measure(planned)], [measure(length)], [difference(Math.round(length) - planned)]]));
    }
    const wrap = Object.assign(document.createElement('div'), { className: 'table-responsive' });
    wrap.append(table);
    const summary = highest !== null && data.highest_point
      ? ` Highest point: planned ${measure(data.highest_point.height_inches)}, drawn ${measure(highest)}.` : '';
    target.replaceChildren(cell('h3', 'Drawn sizes beside the plan', 'h6'), wrap,
      cell('p', `For checking only. Drawn sizes are estimates from standard wall heights and roof pitches. The planned numbers still decide every alert and allowance.${summary}`, 'small text-muted mb-0'));
  }
}

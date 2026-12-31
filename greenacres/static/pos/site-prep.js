import * as T from "../shed_designer/vendor/three.module.min.js";
import { OrbitControls } from "../shed_designer/vendor/OrbitControls.js";
import {
  PLAIN,
  backdropChoice,
  plainWhilePrinting,
  slopeYard,
} from "../shed_designer/backdrops.js";

const $ = (s) => document.querySelector(s);
const stage = $("#stage"),
  canvas = $("canvas"),
  overlay = $("svg");
const scene = new T.Scene(),
  model = new T.Group(),
  yard = new T.Group();
const camera = new T.OrthographicCamera(-15, 15, 10, -10, 0.1, 150);
let renderer;
try {
  renderer = new T.WebGLRenderer({
    canvas,
    alpha: true,
    antialias: true,
    preserveDrawingBuffer: true, // so the plain picture drawn for printing is the one printed
  });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFSoftShadowMap;
} catch {
  $("#error").hidden = false;
}
const controls = new OrbitControls(camera, canvas);
controls.enablePan = false;
controls.minZoom = 0.7;
controls.maxZoom = 4;
controls.maxPolarAngle = Math.PI / 2;
const light = new T.DirectionalLight(0xfff4dc, 2.1);
light.position.set(-12, 24, 13);
light.castShadow = true;
light.shadow.mapSize.set(2048, 2048);
Object.assign(light.shadow.camera, {
  left: -23,
  right: 23,
  top: 23,
  bottom: -23,
  far: 70,
});
light.shadow.normalBias = 0.025;
scene.add(model, yard, light, new T.HemisphereLight(0xf4faff, 0xf6dfbf, 1.65));

let wall = false,
  detail = false,
  mode = "done",
  printing = false,
  half,
  inches,
  showShed;
const slope = (x) => (-x * inches) / (24 * half);
const materials = new Map();
function surface(color, grain = 0) {
  if (!materials.has(color)) {
    const material = new T.MeshStandardMaterial({ color, side: T.DoubleSide });
    if (grain) {
      const tile = document.createElement("canvas");
      tile.width = tile.height = 256;
      const ctx = tile.getContext("2d");
      ctx.fillStyle = "#eee";
      ctx.fillRect(0, 0, 256, 256);
      for (let i = 0; i < 22000; i++) {
        const v = Math.floor(110 + Math.random() * 145);
        ctx.fillStyle = "rgb(" + [v, v, v] + ")";
        ctx.fillRect(
          Math.random() * 256,
          Math.random() * 256,
          grain,
          grain * 0.8,
        );
      }
      material.map = new T.CanvasTexture(tile);
      material.map.wrapS = material.map.wrapT = T.RepeatWrapping;
    }
    materials.set(color, material);
  }
  return materials.get(color);
}
const turf = surface("#8caa55", 2),
  dirt = surface("#966443", 2);
const stone = surface("#999ea3", 4),
  fill = surface("#ca8b53", 3);
let into = model;
function mesh(geometry, material) {
  const m = new T.Mesh(geometry, material);
  m.castShadow = m.receiveShadow = true;
  into.add(m);
  return m;
}
function face(points, mat) {
  const g = new T.BufferGeometry().setFromPoints(
    points.map((p) => new T.Vector3(...p)),
  );
  g.setIndex([0, 1, 2, 0, 2, 3]);
  g.setAttribute(
    "uv",
    new T.Float32BufferAttribute(
      points.flatMap(([x, y, z]) => [(x + z * 0.3) / 7, (y + z) / 7]),
      2,
    ),
  );
  g.computeVertexNormals();
  mesh(g, mat);
}
// Each strip runs between two x coordinates, with matching front and rear profiles.
function strip(a, b, back, front, low, high, mat, top = mat) {
  const edge = (z, f) => [
    [a, f(a), z],
    [b, f(b), z],
  ];
  const quad = (p, q, m) => face([...p, ...q.reverse()], m);
  quad(edge(front, high), edge(back, high), top);
  quad(edge(front, low), edge(front, high), mat);
  quad(edge(back, high), edge(back, low), mat);
  for (const x of [a, b]) {
    face(
      [
        [x, low(x), front],
        [x, high(x), front],
        [x, high(x), back],
        [x, low(x), back],
      ],
      mat,
    );
  }
}
function ground() {
  const h = half,
    end = h + 3,
    bottom = () => -3.4;
  const lawn = (a, b, z, t) => strip(a, b, z, t, bottom, slope, dirt, turf);
  if (mode === "yard") return lawn(-end, end, -8, 8);
  const front = mode === "cut" ? 0 : 6;
  lawn(-end, end, -8, -6);
  if (front > 0) lawn(-end, end, 6, 8);
  lawn(-end, -h - 2, -6, front);
  lawn(h + 2, end, -6, front);
  // Illustrative balanced grading. Blend back into the lawn at the ends.
  const grade = (x) =>
    (Math.max(0, Math.abs(x) - h) / 2) * slope(Math.sign(x) * (h + 2));
  const native = (x) => Math.min(grade(x), slope(x));
  const pad = (x) => grade(x) + 0.5 * Math.min(1, h + 1 - Math.abs(x));
  const xs = [-h - 2, -h - 1, -h, 0, h, h + 1, h + 2];
  for (let i = 1; i < xs.length; i++) {
    const a = xs[i - 1],
      b = xs[i];
    if (wall && a >= h) {
      lawn(a, b, -6, front);
      continue;
    }
    if (wall && a === 0) {
      strip(0, h, -6, front, bottom, slope, dirt);
      strip(0, h, -6, front, slope, () => 0.5, stone);
      continue;
    }
    strip(a, b, -6, front, bottom, native, dirt);
    if (a >= 0) strip(a, b, -6, front, native, grade, fill);
    if (a >= -h - 1 && b <= h + 1) strip(a, b, -6, front, grade, pad, stone);
  }
}
// The same slope carried on behind and beside the model, with a fence and trees.
const backdrop = backdropChoice("site-prep.backdrop", ["yard"]);
function surroundings() {
  yard.traverse((o) => o.geometry?.dispose());
  yard.clear();
  if (backdrop.id === PLAIN || !half) return;
  const reach = 56,
    end = half + 3,
    front = mode === "cut" ? 0 : 8;
  const under = (x) => Math.min(-3.4, slope(x) - 1.5);
  into = yard;
  strip(-reach, reach, -44, -8, under, slope, dirt, turf);
  strip(-reach, -end, -8, front, under, slope, dirt, turf);
  strip(end, reach, -8, front, under, slope, dirt, turf);
  into = model;
  yard.add(slopeYard(slope, { reach }));
}
function showYard() {
  const away = camera.position.clone().sub(controls.target).normalize();
  // From behind or below, the fence and lawn would hide the pad.
  yard.visible =
    yard.children.length > 0 &&
    !detail &&
    !printing &&
    away.z > 0.5 &&
    away.y > -0.01;
  stage.classList.toggle("scenic", yard.visible);
}
function retainingWall() {
  const front = mode === "cut" ? 0 : 6;
  const beam = 0.3,
    x = half + beam / 2;
  const rows = Math.ceil((0.5 - slope(half)) / beam) + 1;
  // Meet the rising lawn at pad height, bounded by the uphill pad edge.
  const uphill = inches > 12 ? (-12 * half) / inches : -half;
  const sides = mode === "cut" ? [-1] : [-1, 1];
  const near = mode === "cut" ? 0 : 6 + beam;
  const far = -6 - beam;
  for (let i = 0; i < rows; i++) {
    box(
      x,
      0.5 - (i + 0.5) * beam,
      (near + far) / 2,
      beam,
      beam - 0.012,
      near - far,
      i % 2 ? "#ae7547" : "#c58d58",
    );
    box(
      x,
      0.5 - (i + 0.5) * beam,
      near + 0.003,
      beam - 0.03,
      beam - 0.04,
      0.008,
      "#d8ac72",
    );
    // Side timbers butt against the inside face of the downhill wall.
    for (const side of sides) {
      box(
        (half + uphill) / 2,
        0.5 - (i + 0.5) * beam,
        side * (6 + beam / 2),
        half - uphill,
        beam - 0.012,
        beam,
        i % 2 ? "#ae7547" : "#c58d58",
      );
    }
  }
  for (const side of sides) {
    for (let along = half - 1; along > uphill; along -= 2.5) {
      addPin(along, side * (6 + beam / 2));
    }
  }
  // The front section passes through a pin to expose its center.
  for (const z of [-5, -2.5, 0, 2.5, 5]) {
    if (z > front) continue;
    addPin(x, z + 0.014);
  }
  function addPin(px, pz) {
    const length = rows * beam + 0.62;
    const pin = mesh(
      new T.CylinderGeometry(0.049, 0.049, length, 12),
      surface("#384b60"),
    );
    pin.position.set(px, 0.54 - length / 2, pz);
    for (let i = 0; i < length / 0.13; i++) {
      const rib = mesh(
        new T.CylinderGeometry(0.059, 0.059, 0.023, 12),
        surface("#748598"),
      );
      rib.position.set(px, 0.53 - i * 0.13, pz);
    }
  }
}
function box(x, y, z, w, h, d, color, angle = 0) {
  const m = mesh(new T.BoxGeometry(w, h, d), surface(color));
  m.position.set(x, y, z);
  m.rotation.z = angle;
}
function building() {
  const white = "#fff9e9",
    wall = "#6a877d",
    roof = "#38434a",
    wood = "#865736";
  for (const x of [-3, 0, 3]) box(x, 0.68, 0, 0.35, 0.36, 10, wood);
  box(0, 0.99, 0, 10, 0.26, 10, wood);
  box(0, 4.62, 0, 10, 7, 10, wall);
  const gable = new T.Shape();
  gable.moveTo(-5, 8.12);
  gable.lineTo(5, 8.12);
  gable.lineTo(0, 10.205);
  mesh(
    new T.ExtrudeGeometry(gable, { depth: 10, bevelEnabled: false }),
    surface(wall),
  ).position.z = -5;
  for (let i = -4.5; i <= 4.5; i++) {
    const rise = ((5 - Math.abs(i)) * 5) / 12;
    for (const side of [-1, 1]) {
      box(i, 4.62 + rise / 2, side * 5, 0.06, 7 + rise, 0.07, wall);
      box(side * 5, 4.62, i, 0.07, 7, 0.06, wall);
    }
  }
  for (const s of [-1, 1]) {
    const angle = -s * Math.atan(5 / 12);
    box(s * 2.75, 9.12, 0, 6.04, 0.21, 11, roof, angle);
    for (let i = -5; i <= 5; i++)
      box(s * 2.75, 9.24, i, 6, 0.045, 0.055, roof, angle);
    for (const t of [-1, 1]) {
      box(s * 2.75, 8.98, t * 5.49, 6, 0.28, 0.13, white, angle);
      box(s * 4.96, 4.62, t * 4.96, 0.22, 7, 0.22, white);
    }
    box(s * 5.44, 7.85, 0, 0.14, 0.29, 11, white);
    box(s * 1.24, 4.23, 5.08, 2.43, 6.2, 0.14, "#34584f");
    for (const y of [1.4, 4.25, 7.08])
      box(s * 1.24, y, 5.2, 2.44, 0.16, 0.08, white);
    for (const offset of [-1.12, 1.12])
      box(s * 1.24 + offset, 4.25, 5.2, 0.18, 6, 0.09, white);
    box(s * 1.24, 2.8, 5.21, 3.55, 0.14, 0.08, white, s * 0.88);
    box(s * 0.27, 4, 5.31, 0.12, 0.44, 0.12, roof);
    box(s * 5.07, 4.8, 0, 0.14, 3.5, 3, white);
    for (const z of [-0.66, 0.66])
      for (const y of [4.02, 5.58])
        box(s * 5.16, y, z, 0.05, 1.45, 1.21, "#365365");
  }
  box(0, 7.44, 5.13, 5.3, 0.24, 0.2, white);
  for (let i = 0; i < 4; i++)
    box(0, 8.42 + i * 0.16, 5.1, 1.45, 0.09, 0.12, white);
}
function draw() {
  if (!renderer || !half) return;
  showYard();
  renderer.render(scene, camera);
  overlay.replaceChildren();
  if (!detail && !$("#guide").checked) return;
  const project = (x, y, z) => {
    const v = new T.Vector3(x, y, z).project(camera);
    return [
      ((v.x + 1) * stage.clientWidth) / 2,
      ((1 - v.y) * stage.clientHeight) / 2,
    ];
  };
  function line([x, y], [u, v], color, dash = "") {
    overlay.insertAdjacentHTML(
      "beforeend",
      `<line x1="${x}" y1="${y}" x2="${u}" y2="${v}" stroke="${color}" stroke-width="2.5" stroke-dasharray="${dash}"/>`,
    );
  }
  function tag([x, y], text, dy, color) {
    const w = text.length * 7 + 18;
    x = Math.max(w / 2 + 2, Math.min(stage.clientWidth - w / 2 - 2, x));
    y = Math.max(14, Math.min(stage.clientHeight - 14, y + dy));
    overlay.insertAdjacentHTML(
      "beforeend",
      `<g transform="translate(${x} ${y})"><rect x="${-w / 2}" y="-13" width="${w}" height="26" rx="7" fill="${color}"/><text text-anchor="middle" fill="white" font-size="13" font-weight="600" y="5">${text}</text></g>`,
    );
  }
  if (detail) {
    for (const [x, y, dx, dy, label] of [
      [half - 1, 0.15, -35, -62, "Gravel backfill"],
      [half + 0.15, 0.23, 68, -55, "Rebar pin"],
      [half + 0.3, -0.12, 78, 52, "4×4 timbers"],
    ]) {
      const a = project(x, y, 0.07),
        b = [a[0] + dx, a[1] + dy];
      line(a, b, "#173e32");
      tag(b, label, 0, "#173e32");
    }
    return;
  }
  const z = mode === "cut" ? 0 : 7,
    h = half,
    y = slope(-h);
  const a = project(-h, y, z),
    b = project(h, y, z),
    c = project(h, -y, z);
  const green = "#163e33",
    blue = "#105e97";
  line(a, b, green);
  line(a, c, "#ffdf8a", "7 4");
  line(b, c, blue);
  for (const [u, v] of [b, c]) line([u - 6, v], [u + 6, v], blue);
  tag(project(0, y, z), h * 2 + " ft level line", -18, green);
  tag(project(h, 0, z), inches + "″ drop", 26, blue);
}
function resize() {
  const w = stage.clientWidth,
    h = stage.clientHeight;
  const span = detail
    ? Math.max(6, (4.5 * w) / h)
    : Math.max(half * 2 + 12, ((showShed ? 24 : 17) * w) / h);
  camera.right = span / 2;
  camera.left = -camera.right;
  camera.top = (span * h) / w / 2;
  camera.bottom = -camera.top;
  camera.updateProjectionMatrix();
  renderer?.setSize(w, h, false);
  draw();
}
function view(side = false) {
  if (detail) {
    controls.target.set(half, -0.25, 0);
    camera.position.set(half + 12, 6, 32);
    camera.zoom = 1;
    controls.update();
    return;
  }
  const y = showShed ? 3.3 : -0.5;
  controls.target.set(0, y, 0);
  camera.position.set(
    side ? 0 : 14,
    y + (side ? 0 : mode === "cut" ? 10 : 18),
    40,
  );
  camera.zoom = 1;
  camera.updateProjectionMatrix();
  controls.update();
  draw();
}
function rebuild(reset = false) {
  half = parseInt($("#run").value) / 2;
  inches = Number($("#drop").value);
  wall = $("#wall").checked;
  document.querySelector("#reference").hidden = !wall || mode === "yard";
  $("#wallNote").hidden = $("#detail").hidden = !wall;
  $("#detail").textContent = detail
    ? "Back to full cutaway"
    : "Inspect wall cutaway";
  $("#guide").disabled = detail;
  showShed = mode === "done" && $("#shed").checked;
  $("#shed").disabled = mode !== "done";
  $("#reading").textContent = inches + " inches";
  $("#grade").textContent =
    ((100 * inches) / (24 * half)).toFixed(2) + "% grade";
  $("#notice").classList.toggle("extra", inches > 12);
  $("#notice").textContent =
    inches > 12
      ? "Over 12 inches of drop. An additional site prep charge applies."
      : "An extra slope charge applies only above 12 inches of drop.";
  for (const btn of document.querySelectorAll("button[data-mode]"))
    btn.setAttribute("aria-pressed", btn.dataset.mode === mode);
  for (const btn of document.querySelectorAll("#presets button"))
    btn.setAttribute("aria-pressed", parseInt(btn.textContent) === inches);
  const copy = {
    yard: [
      "Measure from a level line",
      "Start at the high end. At the low end, measure straight down from the level line to the grass. The dashed line follows the original ground.",
    ],
    cut: [
      "A look beneath the stone",
      "The gray layer is crushed stone. " +
        (inches
          ? "In this example, we cut into the high side and build up the low side with fill (light brown). The dashed line shows the original slope."
          : "The original ground is level, so this example needs no cut or fill."),
    ],
    done: [
      "A level base for the shed",
      "The crushed stone pad sits level even when the surrounding yard slopes. Hide the shed to see the entire pad.",
    ],
  };
  if (wall) {
    copy.cut = [
      "Inside the retaining wall",
      "The gravel behind the stacked 4×4 timbers supports the level surface in this example. The cut passes through a steel rebar pin. This illustration omits construction details and is for discussion only.",
    ];
    copy.done = [
      "A level pad with a retaining wall",
      "The timber wall wraps around both downhill corners and follows the sides of the pad back toward higher ground. Select Inspect wall cutaway to see the materials. Wall work is arranged separately.",
    ];
  }
  $("#heading").textContent = copy[mode][0];
  $("#caption").textContent = copy[mode][1];
  for (const m of model.children) m.geometry.dispose();
  model.clear();
  ground();
  if (wall && mode !== "yard") retainingWall();
  if (showShed) building();
  surroundings();
  if (reset || detail) view();
  resize();
}
controls.addEventListener("change", draw);
$("#wall").onchange = () => {
  detail = false;
  if ($("#wall").checked && mode === "yard") mode = "cut";
  rebuild(true);
};
$("#detail").onclick = () => {
  mode = "cut";
  detail = !detail;
  rebuild(true);
};
$("#reset").onclick = () => {
  detail = false;
  rebuild(true);
};
$("#side").onclick = () => {
  detail = false;
  rebuild();
  view(true);
};
$("#shed").onchange = () => rebuild(true);
$("#guide").onchange = draw;
$("#backyard").checked = backdrop.id !== PLAIN;
$("#backyard").onchange = () => {
  backdrop.set({ id: $("#backyard").checked ? "yard" : PLAIN });
  rebuild();
};
const print = (on) => () => {
  printing = on;
  draw();
};
plainWhilePrinting(print(true), print(false));
$("#drop").oninput = $("#run").onchange = () => rebuild();
for (const btn of document.querySelectorAll("[data-mode]"))
  btn.onclick = () => {
    detail = false;
    mode = btn.dataset.mode;
    rebuild(true);
  };
for (const btn of document.querySelectorAll("#presets button"))
  btn.onclick = () => {
    $("#drop").value = parseInt(btn.textContent);
    rebuild();
  };
rebuild(true);
new ResizeObserver(resize).observe(stage);

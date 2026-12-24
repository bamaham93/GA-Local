// Floor-plan symbols use the same feet and outside-facing wall coordinates as the 3D model.
import * as THREE from './vendor/three.module.min.js';
import { openingSpan } from './geometry.js';
import { OPENING_TYPES, wallLength } from './openings.js';

let floorTexture;
function woodFloor() {
  if (floorTexture) return floorTexture;
  const canvas = document.createElement('canvas');
  canvas.width = 512; canvas.height = 256;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#e7c990'; ctx.fillRect(0, 0, 512, 256);
  let seed = 17;
  const random = () => ((seed = seed * 16807 % 2147483647) / 2147483647);
  for (let y = 0; y < 256; y += 32) {
    ctx.fillStyle = `rgba(146, 98, 40, ${0.04 + random() * 0.08})`;
    ctx.fillRect(0, y, 512, 31);
    ctx.fillStyle = '#c5a56d'; ctx.fillRect(0, y, 512, 1);
    for (let j = 0; j < 70; j++) {
      ctx.fillStyle = `rgba(130, 90, 40, ${random() * 0.12})`;
      ctx.fillRect(random() * 512, y + random() * 31, 10 + random() * 100, 0.6);
    }
  }
  floorTexture = new THREE.CanvasTexture(canvas);
  floorTexture.colorSpace = THREE.SRGBColorSpace;
  return floorTexture;
}

export function buildPlan(cfg, showSwings = false) {
  const group = new THREE.Group();
  const L = cfg.length, W = cfg.width;
  group.userData = { L, W, height: 0 };
  const ink = new THREE.MeshBasicMaterial({ color: '#292929' });
  const white = new THREE.MeshBasicMaterial({ color: '#ffffff' });
  const rectangle = (parent, w, d, x, z, material = ink, y = 0.03) => {
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(w, d), material);
    mesh.rotation.x = -Math.PI / 2;
    mesh.position.set(x, y, z);
    parent.add(mesh);
    return mesh;
  };
  const floor = rectangle(group, L, W, 0, 0, new THREE.MeshBasicMaterial({ map: woodFloor() }), 0);
  floor.name = 'plan-floor';
  const frames = {
    front: [[0, 0, W / 2], 0], back: [[0, 0, -W / 2], Math.PI],
    left: [[-L / 2, 0, 0], -Math.PI / 2], right: [[L / 2, 0, 0], Math.PI / 2],
  };
  const lineMaterial = new THREE.LineBasicMaterial({ color: '#292929' });
  const line = (parent, points) => parent.add(new THREE.Line(
    new THREE.BufferGeometry().setFromPoints(points.map(([x, z]) => new THREE.Vector3(x, 0.06, z))), lineMaterial,
  ));
  for (const [wall, [pos, rot]] of Object.entries(frames)) {
    const local = new THREE.Group();
    local.position.set(...pos); local.rotation.y = rot;
    group.add(local);
    const length = wallLength(wall, L, W);
    const openings = (cfg.walls?.[wall] || []).filter((o) => OPENING_TYPES[o.type]).map((o) => ({
      ...o, width: openingSpan(o.type, length),
    })).sort((a, b) => a.x - b.x);
    let start = -length / 2;
    const wallLine = (a, b) => {
      if (b > a) rectangle(local, b - a, 0.065, (a + b) / 2, 0);
    };
    for (const o of openings) {
      const a = o.x - o.width / 2, b = o.x + o.width / 2;
      wallLine(start, a); start = Math.max(start, b);
      if (OPENING_TYPES[o.type].kind === 'window') {
        const symbol = new THREE.Group(); symbol.name = 'plan-window';
        symbol.userData.width = o.width;
        local.add(symbol);
        rectangle(symbol, o.width, 0.32, o.x, 0);
        rectangle(symbol, o.width - 0.055, 0.265, o.x, 0, white, 0.04);
      } else {
        const symbol = new THREE.Group(); symbol.name = 'plan-door';
        symbol.userData.width = o.width;
        local.add(symbol);
        // Jambs straddle the wall; the center stays open.
        rectangle(symbol, 0.035, 0.4, a, 0);
        rectangle(symbol, 0.035, 0.4, b, 0);
        const canvas = document.createElement('canvas'); canvas.width = 256; canvas.height = 96;
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#292929'; ctx.font = '52px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        ctx.fillText(`${o.width}'`, 128, 48);
        const texture = new THREE.CanvasTexture(canvas); texture.colorSpace = THREE.SRGBColorSpace;
        texture.userData.planOwned = true;
        const label = rectangle(symbol, 1.5, 0.5625, o.x, 0.65,
          new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false }), 0.08);
        label.rotation.z = -rot;
        label.name = 'door-width'; label.userData.text = `${o.width}'`;
        if (OPENING_TYPES[o.type].kind === 'door') {
          const swings = new THREE.Group(); swings.name = 'door-swings'; swings.visible = showSwings;
          symbol.add(swings);
          // Schematic outswing: single leaf hinges right when entering; doubles hinge at the outer jambs.
          const leaves = OPENING_TYPES[o.type].leaves || 1, radius = o.width / leaves;
          for (let k = 0; k < leaves; k++) {
            const hinge = leaves === 1 || k === 1 ? b : a, sign = leaves === 1 || k === 1 ? -1 : 1;
            const points = Array.from({ length: 33 }, (_, i) => {
              const angle = i * Math.PI / 64;
              return [hinge + sign * radius * Math.cos(angle), radius * Math.sin(angle)];
            });
            line(swings, points); line(swings, [[hinge, 0], [hinge, radius]]);
          }
        }
      }
    }
    wallLine(start, length / 2);
    local.traverse((mesh) => { mesh.userData.wall = wall; });
  }
  return group;
}

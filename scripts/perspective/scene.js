// Offline Three.js scene for scripts/render_3d_perspective.py (never loaded by results.html).
//
// World: x = metres along the highway (= simulation x_m; traffic moves toward +x),
// z = metres across it (lane 0 at +LANE_W/2, nearer the camera), y = up.
// The Python driver calls initCity(layout) once, then renderFrame(frame) per video frame.
// Three side-by-side viewports (panels A/B/C) share the static city and the camera;
// each panel has its own group of cars and link arcs.

import * as THREE from '../vendor/three/three.module.js';

const W = 1280, H = 656;
const PANEL_W = 424, GAP = 4;
const PANEL_LEFTS = [0, PANEL_W + GAP, 2 * (PANEL_W + GAP)];

const canvas = document.getElementById('gl');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1);
renderer.setSize(W, H, false);
renderer.outputColorSpace = THREE.SRGBColorSpace;

const scene = new THREE.Scene();
let cfg = null;
let camera = null;
const panelGroups = [new THREE.Group(), new THREE.Group(), new THREE.Group()];
panelGroups.forEach((g) => scene.add(g));

// Shared geometries/materials for the per-frame layer.
const carBodyGeo = new THREE.BoxGeometry(1, 1, 1);
const wheelGeo = new THREE.CylinderGeometry(1, 1, 1, 10).rotateX(Math.PI / 2);
const lambert = (color) => new THREE.MeshLambertMaterial({ color, flatShading: true });
const glassMat = lambert('#46505c');
const wheelMat = lambert('#1e1e1e');
const arcMats = {};

function skyTexture(top, horizon) {
  const c = document.createElement('canvas');
  c.width = 4; c.height = 256;
  const g = c.getContext('2d');
  const grad = g.createLinearGradient(0, 0, 0, 256);
  grad.addColorStop(0, top);
  grad.addColorStop(0.55, horizon);
  grad.addColorStop(1, horizon);
  g.fillStyle = grad;
  g.fillRect(0, 0, 4, 256);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

function labelSprite(text) {
  const c = document.createElement('canvas');
  c.width = 256; c.height = 96;
  const g = c.getContext('2d');
  g.fillStyle = 'rgba(255,255,255,0.92)';
  g.beginPath();
  g.roundRect(8, 14, 240, 68, 14);
  g.fill();
  g.fillStyle = '#2d333b';
  g.font = 'bold 44px "DejaVu Sans", sans-serif';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(text, 128, 50);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, fog: false }));
  s.renderOrder = 10;
  return s;
}

function instanced(geo, mat, items, place) {
  const mesh = new THREE.InstancedMesh(geo, mat, Math.max(1, items.length));
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion();
  const col = new THREE.Color();
  items.forEach((it, i) => {
    const { pos, scale, color } = place(it);
    m.compose(new THREE.Vector3(...pos), q, new THREE.Vector3(...scale));
    mesh.setMatrixAt(i, m);
    if (color) mesh.setColorAt(i, col.set(color));
  });
  mesh.count = items.length;
  mesh.instanceMatrix.needsUpdate = true;
  if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  return mesh;
}

// Flat ground layers (ground < avenues < shoulder < asphalt < markings) are stacked a few
// decimetres apart AND given a per-layer depth bias + fixed draw order. Without this the
// layers z-fight at distance and the lane markings / shoulder flicker frame to frame.
const LAYER_Y = [0.0, 0.15, 0.3, 0.45, 0.6];
function layerMaterial(color, layer) {
  return new THREE.MeshLambertMaterial({
    color, polygonOffset: layer > 0, polygonOffsetFactor: -layer, polygonOffsetUnits: -4 * layer,
  });
}

function flatStrip(x0, x1, z0, z1, layer, color) {
  const geo = new THREE.PlaneGeometry(x1 - x0, z1 - z0).rotateX(-Math.PI / 2);
  const mesh = new THREE.Mesh(geo, layerMaterial(color, layer));
  mesh.position.set((x0 + x1) / 2, LAYER_Y[layer], (z0 + z1) / 2);
  mesh.renderOrder = -10 + layer;
  return mesh;
}

window.initCity = function initCity(layout) {
  cfg = layout.config;
  const col = cfg.colors;
  scene.background = skyTexture(col.sky_top, col.horizon);
  scene.fog = new THREE.Fog(col.horizon, cfg.fog_near, cfg.fog_far);
  scene.add(new THREE.HemisphereLight('#f4f6f8', '#8f968c', 2.2));
  const sun = new THREE.DirectionalLight('#ffffff', 2.0);
  sun.position.set(-500, 900, 700);
  scene.add(sun);

  // Near plane well in front of the camera (it sits ~250 m above the road) for depth precision.
  camera = new THREE.PerspectiveCamera(cfg.fov, PANEL_W / H, 60, 5000);

  const [xa, xb] = cfg.x_extent;
  scene.add(flatStrip(xa - 3000, xb + 3000, -4000, 2500, 0, col.ground));
  for (const ax of layout.avenues) {
    scene.add(flatStrip(ax - cfg.avenue_w / 2, ax + cfg.avenue_w / 2, -3000, 1500, 1, col.avenue));
  }
  const hw = cfg.highway_half;
  scene.add(flatStrip(xa - 3000, xb + 3000, -hw - 3, hw + 3, 2, col.shoulder));
  scene.add(flatStrip(xa - 3000, xb + 3000, -hw, hw, 3, col.asphalt));
  for (const z of [-hw + 2.2, hw - 2.2]) scene.add(flatStrip(xa - 3000, xb + 3000, z - 0.7, z + 0.7, 4, '#f4f4f4'));
  const dashes = [];
  for (let x = xa - 3000; x < xb + 3000; x += 30) dashes.push(x);
  const dashGeo = new THREE.PlaneGeometry(15, 1.2).rotateX(-Math.PI / 2);
  const dashMesh = instanced(dashGeo, layerMaterial('#f4f4f4', 4), dashes,
    (x) => ({ pos: [x + 7.5, LAYER_Y[4], 0], scale: [1, 1, 1] }));
  dashMesh.renderOrder = -6;
  scene.add(dashMesh);

  // Buildings: unit box with its base at y = 0, scaled per instance; neutral greys, flat-shaded.
  const boxGeo = new THREE.BoxGeometry(1, 1, 1).translate(0, 0.5, 0);
  const bldMat = new THREE.MeshLambertMaterial({ flatShading: true });
  scene.add(instanced(boxGeo, bldMat, layout.buildings,
    ([x, z, w, d, h, c]) => ({ pos: [x, 0, z], scale: [w, h, d], color: col.buildings[c] })));

  // Trees (cone + trunk) and streetlights (pole + lamp), muted.
  const trunkGeo = new THREE.CylinderGeometry(0.8, 1.0, 1, 6).translate(0, 0.5, 0);
  const coneGeo = new THREE.ConeGeometry(1, 1, 7).translate(0, 0.5, 0);
  scene.add(instanced(trunkGeo, lambert('#6e6255'), layout.trees,
    ([x, z, r]) => ({ pos: [x, 0, z], scale: [1, r * 0.8, 1] })));
  scene.add(instanced(coneGeo, lambert(col.tree), layout.trees,
    ([x, z, r]) => ({ pos: [x, r * 0.6, z], scale: [r * 0.75, r * 2.0, r * 0.75] })));
  const poleGeo = new THREE.CylinderGeometry(0.5, 0.6, 1, 6).translate(0, 0.5, 0);
  const lampGeo = new THREE.SphereGeometry(1, 8, 6);
  scene.add(instanced(poleGeo, lambert('#5d636b'), layout.lights, ([x, z]) => ({ pos: [x, 0, z], scale: [1, 16, 1] })));
  scene.add(instanced(lampGeo, new THREE.MeshBasicMaterial({ color: '#fff2c4' }), layout.lights,
    ([x, z]) => ({ pos: [x, 16.5, z], scale: [1.6, 1.6, 1.6] })));

  // 0-3 km posts on the near verge.
  for (const km of layout.km_posts) {
    const post = new THREE.Mesh(new THREE.BoxGeometry(1.2, 10, 1.2).translate(0, 5, 0), lambert('#4b5159'));
    post.position.set(km, 0, hw + 9);
    scene.add(post);
    const s = labelSprite(`${km / 1000} km`);
    s.position.set(km, 18, hw + 9);
    s.scale.set(32, 12, 1);
    scene.add(s);
  }
  window.sceneInitDone = true;
};

function arcMaterial(color, opacity, halo) {
  const key = `${color}|${opacity}|${halo}`;
  if (!arcMats[key]) {
    arcMats[key] = new THREE.MeshBasicMaterial({
      color, transparent: true, opacity, depthWrite: !halo, fog: true,
    });
  }
  return arcMats[key];
}

function clearGroup(g) {
  for (const child of [...g.children]) {
    g.remove(child);
    if (child.isInstancedMesh) child.dispose();
    else if (child.geometry && child.geometry !== carBodyGeo && child.geometry !== wheelGeo) child.geometry.dispose();
  }
}

function buildPanel(g, panel) {
  clearGroup(g);
  const cars = panel.cars;
  const laneZ = (lane) => cfg.lane_w / 2 - cfg.lane_w * lane;
  const L = cfg.car_len, Wc = cfg.car_w;
  g.add(instanced(carBodyGeo, new THREE.MeshLambertMaterial({ flatShading: true }), cars,
    ([x, lane]) => ({ pos: [x, 5.0, laneZ(lane)], scale: [L, 6, Wc], color: cfg.colors.cars[lane % 2] })));
  g.add(instanced(carBodyGeo, glassMat, cars,
    ([x, lane]) => ({ pos: [x - 2, 10.2, laneZ(lane)], scale: [L * 0.46, 4.4, Wc * 0.84] })));
  const wheels = [];
  for (const [x, lane] of cars) {
    for (const dx of [-L * 0.32, L * 0.32]) for (const dz of [-Wc / 2, Wc / 2]) wheels.push([x + dx, laneZ(lane) + dz]);
  }
  g.add(instanced(wheelGeo, wheelMat, wheels, ([x, z]) => ({ pos: [x, 2.4, z], scale: [2.4, 2.4, 1.4] })));

  // Link arcs: soft halo tube + crisp core tube; orange drawn last.
  const ordered = [...panel.links].sort((a, b) => (a[4] === 'orange') - (b[4] === 'orange'));
  for (const [xa, la, xb, lb, c, fade] of ordered) {
    const color = c === 'orange' ? cfg.colors.orange : cfg.colors.blue;
    const span = Math.abs(xb - xa);
    const apex = Math.min(cfg.arc_max, cfg.arc_base + cfg.arc_per_m * span);
    const za = laneZ(la), zb = laneZ(lb);
    const pts = [];
    for (let i = 0; i <= 20; i++) {
      const t = i / 20;
      pts.push(new THREE.Vector3(xa + (xb - xa) * t, cfg.roof_y + apex * Math.sin(Math.PI * t), za + (zb - za) * t));
    }
    const curve = new THREE.CatmullRomCurve3(pts);
    const k = fade ? 0.4 : 1.0;
    const halo = new THREE.Mesh(new THREE.TubeGeometry(curve, 40, cfg.halo_r, 6, false), arcMaterial(color, 0.16 * k, true));
    halo.renderOrder = 2;
    const core = new THREE.Mesh(new THREE.TubeGeometry(curve, 40, cfg.core_r, 5, false), arcMaterial(color, 0.95 * k, false));
    core.renderOrder = 3;
    g.add(halo, core);
  }
}

window.renderFrame = function renderFrame(frame) {
  frame.panels.forEach((p, i) => {
    buildPanel(panelGroups[i], p);
    document.getElementById(`hud${i}`).innerHTML = p.hud;
  });
  const xc = frame.xc;
  camera.position.set(xc + cfg.cam_offset[0], cfg.cam_offset[1], cfg.cam_offset[2]);
  camera.lookAt(xc + cfg.look_offset[0], cfg.look_offset[1], cfg.look_offset[2]);

  renderer.setScissorTest(true);
  renderer.setScissor(0, 0, W, H);
  renderer.setClearColor('#ffffff', 1);
  renderer.clear();
  PANEL_LEFTS.forEach((left, i) => {
    panelGroups.forEach((g, j) => { g.visible = j === i; });
    renderer.setViewport(left, 0, PANEL_W, H);
    renderer.setScissor(left, 0, PANEL_W, H);
    renderer.render(scene, camera);
  });
  return true;
};

window.sceneReady = true;

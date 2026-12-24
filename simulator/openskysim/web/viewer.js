// The 3D view. It shows either a recorded run or a live simulation; both supply the same snapshots.
// Simulation frame: x east, y north, z up. Three.js frame: x east, y up, z south.
import * as THREE from "three";
import { OrbitControls } from "./vendor/OrbitControls.js";

const $ = (id) => document.getElementById(id);
const get = async (url) => {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url} did not load (${r.status})`);
  return r.json();
};
const V = (x, y, z = 0) => new THREE.Vector3(x, z, -y);
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const COL = { x: 0, y: 1, z: 2, hdg: 3, phase: 4, soc: 5, v: 6, kw: 7, port: 8 };
const DOING = {
  PARKED: "Parked at", TAXI_OUT: "Taxiing out for", TAKEOFF: "Taking off for", ENROUTE: "Flying to", HOLD: "Holding near",
  APPROACH: "Approaching", LANDING: "Landing at", TAXI_IN: "Taxiing in at", CRASHED: "Crashed on the way to",
};

/* ---------- scene ---------- */
const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.shadowMap.autoUpdate = false; // only buildings cast shadows, and they stay put
$("view").append(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(42, 1, 2, 24000);
const controls = new OrbitControls(camera, renderer.domElement);
Object.assign(controls, { enableDamping: true, dampingFactor: 0.1, maxPolarAngle: 1.52, minDistance: 40, maxDistance: 9000, screenSpacePanning: false });
// As on a map: drag moves over the ground, right-drag (or Ctrl, Shift or Cmd with drag) turns and tilts.
// While following an aircraft there is nowhere to move to, so a plain drag turns around it instead.
function dragMode(orbit) {
  controls.mouseButtons = { LEFT: orbit ? THREE.MOUSE.ROTATE : THREE.MOUSE.PAN, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE };
  controls.touches = { ONE: orbit ? THREE.TOUCH.ROTATE : THREE.TOUCH.PAN, TWO: THREE.TOUCH.DOLLY_ROTATE };
  controls.zoomToCursor = !orbit;
}
dragMode(false);
const hemi = new THREE.HemisphereLight(0xeaf5ff, 0xa9a595, 1.45);
const sun = new THREE.DirectionalLight(0xfff3e0, 3);
sun.position.set(-3500, 4000, 3500);
sun.castShadow = true;
sun.shadow.mapSize.set(4096, 4096);
Object.assign(sun.shadow.camera, { left: -4600, right: 4600, top: 3800, bottom: -3800, near: 100, far: 12000 });
sun.shadow.bias = -0.0006;
sun.shadow.normalBias = 1.5;
sun.target.position.set(200, 0, -300);
scene.add(hemi, sun, sun.target);
const sky = { clear: new THREE.Color("#c9dfe6"), storm: new THREE.Color("#8b9aa2") };
scene.background = sky.clear.clone();
scene.fog = new THREE.Fog(scene.background, 3000, 14000);

function resize() {
  const w = innerWidth, h = innerHeight;
  camera.aspect = w / h;
  // Aim at the open part of the screen, beside the panel.
  if (w > 760) camera.setViewOffset(w, h, 140, 0, w, h); else camera.setViewOffset(w, h, 0, -40, w, h);
  camera.updateProjectionMatrix();
  renderer.setSize(w, h);
}
addEventListener("resize", resize);
resize();

function overview(jump) {
  chase("");
  const far = innerWidth > 760 ? 1 : 1.45;
  view = { pos: new THREE.Vector3(-1500 * far, 1250 * far, 2300 * far), at: new THREE.Vector3(150, 0, -250) };
  if (jump) { camera.position.copy(view.pos); controls.target.copy(view.at); view = null; }
}

/* ---------- city ---------- */
function flat(ringsList, color, y, order) {
  const pos = [];
  for (const rings of ringsList) {
    const pts = rings.map((r) => r.map(([a, b]) => new THREE.Vector2(a, b)));
    const all = pts.flat();
    for (const tri of THREE.ShapeUtils.triangulateShape(pts[0], pts.slice(1))) for (const i of tri) pos.push(all[i].x, y, -all[i].y);
  }
  return surface(pos, color, order);
}
function surface(pos, color, order) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(pos.map((_, i) => (i % 3 === 1 ? 1 : 0)), 3));
  // Depth offsets keep stacked map layers from flickering when seen from far away.
  const m = new THREE.Mesh(g, new THREE.MeshLambertMaterial({ color, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -order, polygonOffsetUnits: -order * 4 }));
  m.renderOrder = order;
  m.receiveShadow = true;
  scene.add(m);
  return m;
}
function ribbon(lines, color, y, order, extra = 0) {
  const pos = [];
  for (const { w, p } of lines) {
    for (let i = 1; i < p.length; i++) {
      const [ax, ay] = p[i - 1], [bx, by] = p[i], l = Math.hypot(bx - ax, by - ay);
      if (l < 0.1) continue;
      const k = (w + extra) / 2 / l, nx = -(by - ay) * k, ny = (bx - ax) * k, ex = (bx - ax) * k * 0.6, ey = (by - ay) * k * 0.6;
      const q = [[ax - ex + nx, ay - ey + ny], [ax - ex - nx, ay - ey - ny], [bx + ex - nx, by + ey - ny], [bx + ex + nx, by + ey + ny]];
      for (const j of [0, 1, 2, 0, 2, 3]) pos.push(q[j][0], y, -q[j][1]);
    }
  }
  return surface(pos, color, order);
}
// Plaster colours of central Helsinki. Picked by position so they never change between visits.
const PLASTER = ["#f2e3bd", "#ecd9b4", "#f4ecdc", "#e8cdb0", "#dfe0d6", "#e9dcc6", "#f0e6cf", "#d9d3c6"].map((c) => new THREE.Color(c));
const SOURCE = { "measured roof": "#1d7a68", "tagged height": "#3f73b5", "from floor count": "#3f73b5", assumed: "#d99a5b" };
let paint, area = [-3000, -3000, 3000, 3000];
function city(world) {
  const pos = [], nor = [], real = [], bySource = [];
  const put = (p, n, c, s, shade) => {
    pos.push(...p); nor.push(...n);
    real.push(c.r * shade, c.g * shade, c.b * shade); bySource.push(s.r * shade, s.g * shade, s.b * shade);
  };
  for (const b of world.buildings) {
    const [x0, y0] = b.rings[0][0];
    const c = PLASTER[Math.abs(Math.round(x0 * 7 + y0 * 13)) % PLASTER.length], s = new THREE.Color(SOURCE[b.src]);
    b.rings.forEach((ring, hole) => {
      let area = 0;
      ring.forEach(([x, y], i) => { const [u, v] = ring[(i + 1) % ring.length]; area += x * v - u * y; });
      const out = (area > 0) === (hole === 0) ? 1 : -1;
      ring.forEach(([x, y], i) => {
        const [u, v] = ring[(i + 1) % ring.length], l = Math.hypot(u - x, v - y) || 1;
        const n = [(out * (v - y)) / l, 0, (out * (u - x)) / l];
        const q = [[x, 0, -y, 0.72], [u, 0, -v, 0.72], [u, b.h, -v, 1], [x, b.h, -y, 1]];
        for (const j of out > 0 ? [0, 1, 2, 0, 2, 3] : [0, 2, 1, 0, 3, 2]) put(q[j].slice(0, 3), n, c, s, q[j][3] * 0.94);
      });
    });
    const pts = b.rings.map((r) => r.map(([x, y]) => new THREE.Vector2(x, y))), all = pts.flat();
    const roof = c.clone().lerp(new THREE.Color("#8f8a84"), 0.45);
    for (const tri of THREE.ShapeUtils.triangulateShape(pts[0], pts.slice(1))) for (const i of tri) put([all[i].x, b.h, -all[i].y], [0, 1, 0], roof, s, 1);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(real, 3));
  const mesh = new THREE.Mesh(g, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide }));
  mesh.castShadow = mesh.receiveShadow = true;
  scene.add(mesh);
  paint = (source) => { g.setAttribute("color", new THREE.Float32BufferAttribute(source ? bySource : real, 3)); };

  const ground = new THREE.Mesh(new THREE.CircleGeometry(16000, 64), new THREE.MeshLambertMaterial({ color: "#cfd8d3" }));
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = -1.2;
  scene.add(ground);
  const grid = new THREE.GridHelper(20000, 80, "#b3c0bb", "#b9c5c0"); // 250 m squares, for a sense of speed
  grid.position.y = -0.9;
  scene.add(grid);
  area = world.tiles[0];
  // The mapped area sits as a sheet on blank ground, so it is plain where the map data ends.
  flat(world.tiles.map(([a, b, c, d]) => [[[a, b], [c, b], [c, d], [a, d]]]), "#e9e6da", 0, 1).receiveShadow = true;
  flat(world.green, "#a9c98f", 0.05, 2);
  flat(world.water, "#4fa3b8", 0.1, 3);
  ribbon(world.roads, "#ffffff", 0.15, 4);
  ribbon(world.rails, "#8d8a86", 0.2, 5);
  $("credit").textContent = world.attribution.join(" · ") + " · Research simulation, not for navigation";
}

/* ---------- vertiports and routes ---------- */
const tags = [];
function tag(text, at, cls = "") {
  const el = document.createElement("div");
  el.className = `tag ${cls}`;
  el.textContent = text;
  $("tags").append(el);
  const t = { el, at, on: true };
  tags.push(t);
  return t;
}
let runGroup;
const routeGroup = new THREE.Group();
scene.add(routeGroup);
function ports(run) {
  runGroup?.removeFromParent();
  runGroup = new THREE.Group();
  scene.add(runGroup);
  routeGroup.clear();
  tags.splice(0).forEach((t) => t.el.remove());
  const disc = (r, color, x, y, h) => {
    const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, 0.6, 40), new THREE.MeshLambertMaterial({ color }));
    m.position.copy(V(x, y, h));
    runGroup.add(m);
  };
  for (const v of run.vertiports) {
    const deck = new THREE.Mesh(new THREE.BoxGeometry(Math.max(v.stands.length * 17, 70) + 8, 1, 68), new THREE.MeshLambertMaterial({ color: "#5d6e75" }));
    deck.position.copy(V(v.x, v.y, 0.4));
    deck.rotation.y = THREE.MathUtils.degToRad(v.heading);
    runGroup.add(deck);
    for (const [x, y] of v.pads) { disc(13, "#ffffff", x, y, 0.8); disc(11.4, "#0f6d80", x, y, 1); disc(4, "#ffffff", x, y, 1.2); }
    for (const [x, y] of v.stands) disc(6.5, "#83949a", x, y, 0.8);
    tag(v.name, V(v.x, v.y, 60));
  }
  const line = (pts, color, opacity) => {
    const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineDashedMaterial({ color, transparent: true, opacity, dashSize: 26, gapSize: 18 }));
    l.computeLineDistances();
    routeGroup.add(l);
  };
  for (const r of run.routes) line(r.map(([x, y]) => V(x, y, 160)), "#0f6d80", 0.75);
  for (const z of run.zones) {
    const m = new THREE.Mesh(new THREE.CylinderGeometry(z.radius, z.radius, 230, 64, 1, true), new THREE.MeshBasicMaterial({ color: "#7b4fa3", transparent: true, opacity: 0.13, side: THREE.DoubleSide, depthWrite: false }));
    m.position.copy(V(z.x, z.y, 115));
    routeGroup.add(m);
    const t = tag(z.name, V(z.x, z.y, 235));
    t.el.style.background = "#6a4390";
    t.zone = true;
  }
}

/* ---------- aircraft ---------- */
const mat = {
  body: new THREE.MeshLambertMaterial({ color: "#ffffff" }), trim: new THREE.MeshLambertMaterial({ color: "#e4401b" }),
  glass: new THREE.MeshLambertMaterial({ color: "#173b45" }), rotor: new THREE.MeshBasicMaterial({ color: "#29434a", transparent: true, opacity: 0.3, side: THREE.DoubleSide, depthWrite: false }),
};
function model() {
  const g = new THREE.Group(); // nose along +x
  const add = (geo, m, x, y, z, rot) => { const p = new THREE.Mesh(geo, m); p.position.set(x, y, z); if (rot) p.rotation.set(...rot); g.add(p); return p; };
  add(new THREE.CapsuleGeometry(1.05, 5, 6, 14), mat.body, 0, 1.6, 0, [0, 0, Math.PI / 2]);
  add(new THREE.SphereGeometry(0.98, 16, 12), mat.glass, 2.35, 1.95, 0).scale.set(1.25, 0.8, 0.9);
  add(new THREE.BoxGeometry(1.5, 0.22, 10.7), mat.body, 0.3, 2.65, 0);
  add(new THREE.BoxGeometry(0.4, 0.26, 10.8), mat.trim, -0.4, 2.65, 0);
  add(new THREE.BoxGeometry(1.1, 1.9, 0.2), mat.trim, -3.3, 2.9, 0.9, [0.55, 0, 0]);
  add(new THREE.BoxGeometry(1.1, 1.9, 0.2), mat.trim, -3.3, 2.9, -0.9, [-0.55, 0, 0]);
  g.rotors = [];
  for (const [x, z] of [[1.6, 2.4], [1.6, -2.4], [1.6, 5.3], [1.6, -5.3], [-3.6, 2.2], [-3.6, -2.2]]) {
    const hub = new THREE.Group();
    hub.position.set(x, 2.9, z);
    const discM = new THREE.Mesh(new THREE.CircleGeometry(1.45, 24), mat.rotor);
    discM.rotation.x = -Math.PI / 2;
    const blade = new THREE.Mesh(new THREE.BoxGeometry(2.8, 0.05, 0.2), mat.glass);
    hub.add(discM, blade);
    g.add(hub);
    g.rotors.push(hub);
  }
  return g;
}
const TRAIL = 90;
let craft = [];
function fleet(run) {
  if (follow) chase("");
  craft.forEach((c) => { c.g.removeFromParent(); c.trail.removeFromParent(); c.stem.removeFromParent(); });
  craft = run.aircraft.map((id, i) => {
    const g = model();
    const trail = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ vertexColors: true, transparent: true }));
    trail.geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(TRAIL * 3), 3));
    trail.geometry.setAttribute("color", new THREE.BufferAttribute(new Float32Array(TRAIL * 4), 4));
    trail.frustumCulled = false;
    const stem = new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(0, 0, 0), V(0, 0, 1)]), new THREE.LineBasicMaterial({ color: "#e4401b", transparent: true, opacity: 0.45 }));
    scene.add(g, trail, stem);
    const hit = new THREE.Mesh(new THREE.SphereGeometry(10, 8, 6), new THREE.MeshBasicMaterial({ visible: false }));
    hit.position.y = 2;
    hit.userData.i = i;
    g.add(hit);
    return { id, g, trail, stem, hit, turn: 0, pitch: 0, tag: tag(id, new THREE.Vector3(), "ac") };
  });
  selected = -1;
}

/* ---------- wind and rain ---------- */
const STREAKS = 420, streak = new Float32Array(STREAKS * 6), seedPos = [];
for (let i = 0; i < STREAKS; i++) seedPos.push([Math.random(), Math.random(), Math.random() ** 1.5]);
const wind = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: "#ffffff", transparent: true, opacity: 0.55 }));
wind.geometry.setAttribute("position", new THREE.BufferAttribute(streak, 3));
wind.frustumCulled = false;
scene.add(wind);
function blow(w, dt) {
  const a = THREE.MathUtils.degToRad(w[1]), dx = -Math.sin(a), dy = -Math.cos(a), size = 3600;
  seedPos.forEach((s, i) => {
    const z = 25 + s[2] * 330, v = (w[0] * Math.log(z / 0.5)) / Math.log(20); // the simulator's wind profile
    s[0] = (s[0] + (dx * v * dt) / size + 1) % 1;
    s[1] = (s[1] + (dy * v * dt) / size + 1) % 1;
    const x = controls.target.x + (s[0] - 0.5) * size, y = -controls.target.z + (s[1] - 0.5) * size, l = 4 + v * 2.6;
    streak.set([x, z, -y, x - dx * l, z, -(y - dy * l)], i * 6);
  });
  wind.geometry.attributes.position.needsUpdate = true;
}

/* ---------- data source ---------- */
let config, run, frames = [], events = [], t = 0, playing = true, rate = 4, selected = -1, follow = "", view = null, live = false;
let seen = 0, epoch = -1, lastPoll = 0, manualUntil = 0;
const post = (body) => fetch("api/command", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) => r.json());

function begin(description) {
  run = description;
  ports(run);
  fleet(run);
  $("summary").textContent = run.summary;
  $("time").max = run.duration;
  $("ports").replaceChildren(...run.vertiports.map((v) => {
    const li = document.createElement("li"), b = document.createElement("b"), s = document.createElement("span");
    b.textContent = v.name;
    li.append(b, s);
    return li;
  }));
}
async function choose(id) {
  document.querySelectorAll("#runs button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.id === id));
  if (live) { await post({ scenario: id }); return; }
  $("load").hidden = false;
  $("load").textContent = "Loading the flights…";
  const data = await get(config.runs.find((r) => r.id === id).file);
  frames = data.frames;
  let last = [];
  for (const f of frames) last = f.a = f.a.map((row, i) => row || last[i]); // null means unchanged
  events = data.events;
  begin(data.run);
  $("marks").replaceChildren(...events.filter((e) => ["weather", "crash", "conflict", "hold"].includes(e.kind)).map((e) => {
    const i = document.createElement("i");
    i.className = e.kind;
    i.style.left = `${(e.t / run.duration) * 100}%`;
    return i;
  }));
  t = 150;
  $("load").hidden = true;
}
async function poll() {
  try {
    const s = await get(`api/state?${seen}`);
    if (s.epoch !== epoch) {
      const r = await get("api/run");
      epoch = r.epoch; seen = 0; frames = []; events = []; t = 0;
      begin(r.run);
      document.querySelectorAll("#runs button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.id === r.id));
    } else {
      events.push(...s.events);
      seen += s.events.length;
      if (!frames.length || s.snap.t > frames.at(-1).t) frames.push(s.snap);
      if (frames.length > 1500) frames.splice(0, 500);
      if (events.length > 500) events.splice(0, 250);
      if (!frames[1]) t = s.snap.t;
      if (performance.now() > manualUntil) sliders(s.snap.w);
    }
    $("load").hidden = true;
  } catch {
    $("load").hidden = false;
    $("load").textContent = "The simulator is not answering. Is it still running?";
  }
  setTimeout(poll, 150);
}
function at(time) { // the two snapshots around a time, and how far between them it is
  let lo = 0, hi = frames.length - 1;
  while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (frames[mid].t <= time) lo = mid; else hi = mid; }
  const a = frames[lo], b = frames[hi];
  return [a, b, b.t > a.t ? THREE.MathUtils.clamp((time - a.t) / (b.t - a.t), 0, 1) : 0, lo];
}
const mix = (a, b, k) => a + (b - a) * k;

/* ---------- panels ---------- */
const POINTS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];
function text(id, value) { const el = $(id); if (el.textContent !== value) el.textContent = value; }
function panels(f, rows) {
  const [w, from, gust, temp, vis] = f.w;
  text("wind", `${w.toFixed(1)} m/s, gusts ${Math.round(gust)}`);
  text("sky", `from the ${POINTS[Math.round(from / 45) % 8]}, ${Math.round(temp)}\u00a0°C, sees ${vis >= 10000 ? "10+" : (vis / 1000).toFixed(1)} km`);
  $("needle").setAttribute("transform", `rotate(${from + 180})`);
  $("stop").hidden = !f.stop;
  const home = run.vertiports.map(() => 0);
  rows.forEach((r) => { if (run.phases[r[COL.phase]] === "PARKED") home[r[COL.port]]++; });
  [...$("ports").children].forEach((li, i) => {
    const s = `${home[i]} idle, ${f.q[i]} waiting`;
    if (li.lastChild.textContent !== s) li.lastChild.textContent = s;
  });
  const [landed, close, crashed] = f.n;
  text("score", `${landed} ${landed === 1 ? "trip" : "trips"} completed, ${close} separation ${close === 1 ? "loss" : "losses"}, ${crashed} crashed`);
  const mm = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  text("clock", live ? mm(t) : `${mm(t)} / ${mm(run.duration)}`);
  if (document.activeElement !== $("time") || playing) $("time").value = t;
  let news = "";
  for (const e of events) { if (e.t > t) break; news = `${mm(e.t)}  ${e.text}`; }
  text("news", news);
  $("detail").hidden = selected < 0;
  if (selected >= 0) {
    const r = rows[selected];
    text("acName", run.aircraft[selected]);
    text("acDoing", `${DOING[run.phases[r[COL.phase]]]} ${run.vertiports[r[COL.port]].name}`);
    text("acZ", `${Math.round(r[2])} m`);
    text("acV", `${Math.round(r[COL.v] * 3.6)} km/h`);
    text("acP", r[COL.kw] < 0 ? `charging, ${-r[COL.kw]} kW` : `${r[COL.kw]} kW`);
    text("acS", `${Math.round(r[COL.soc])}%`);
    $("acBar").style.width = `${r[COL.soc]}%`;
    $("follow").setAttribute("aria-pressed", follow === "chase");
    $("cockpit").setAttribute("aria-pressed", follow === "cockpit");
  }
}
function sliders(w) {
  $("sWind").value = w[0]; $("sDir").value = w[1]; $("sVis").value = w[4];
  readout();
}
function readout() {
  text("oWind", `${(+$("sWind").value).toFixed(1)} m/s`);
  text("oDir", POINTS[Math.round($("sDir").value / 45) % 8]);
  text("oVis", `${($("sVis").value / 1000).toFixed(1)} km`);
}

/* ---------- each frame ---------- */
const tmp = new THREE.Vector3(), hot = new THREE.Color("#e4401b");
let clock = performance.now(), uiAt = 0;
function draw(now) {
  const dt = Math.min((now - clock) / 1000, 0.1);
  clock = now;
  if (run && frames.length) {
    if (live) {
      // Stay a little behind the newest snapshot so there is always one to move towards.
      const goal = frames.at(-1).t - 0.35 * rate;
      if (playing) t = Math.max(t, mix(t + dt * rate, goal, 0.08));
      t = Math.min(t, frames.at(-1).t);
    } else if (playing) {
      t += dt * rate;
      if (t >= run.duration) t = 0;
    }
    const [a, b, k, lo] = at(t);
    if (a.a.length === craft.length) paintCraft(a, b, k, lo, dt);
    const w = b.w.map((v, i) => (i === 1 ? v : mix(a.w[i], v, k)));
    const dark = THREE.MathUtils.clamp((6000 - w[4]) / 5000, 0, 1);
    scene.background.lerpColors(sky.clear, sky.storm, dark);
    scene.fog.color.copy(scene.background);
    const reach = Math.max(w[4], 2600); // never hide the whole city, even below the flight limit
    scene.fog.near = mix(3500, 900, dark);
    scene.fog.far = THREE.MathUtils.clamp(reach * 1.5, 3900, 15000);
    sun.intensity = mix(3, 0.9, dark);
    if (wind.visible && !calm) blow(w, playing ? dt * Math.min(rate, 4) : 0);
    if (now - uiAt > 120) { uiAt = now; panels({ ...a, w }, a.a); }
  }
  steer(dt);
  if (view) {
    const s = 1 - Math.exp(-dt * 4);
    camera.position.lerp(view.pos, s);
    controls.target.lerp(view.at, s);
    if (camera.position.distanceTo(view.pos) < 5) view = null;
  }
  if (follow !== "cockpit") {
    controls.update();
    keepInside();
  }
  place();
  renderer.render(scene, camera);
}
function paintCraft(a, b, k, lo, dt) {
  const big = $("lBig").checked;
  craft.forEach((c, i) => {
    const p = a.a[i], q = b.a[i], phase = run.phases[p[COL.phase]], up = p[2] > 1 || q[2] > 1;
    const old = tmp.copy(c.g.position).clone();
    c.g.position.set(mix(p[0], q[0], k), mix(p[2], q[2], k) + 1.2, -mix(p[1], q[1], k));
    let d = ((q[3] - p[3] + 540) % 360) - 180;
    c.g.rotation.set(0, THREE.MathUtils.degToRad(p[3] + d * k), 0);
    if (phase === "CRASHED") c.g.rotation.z = 0.5;
    const size = big ? THREE.MathUtils.clamp(camera.position.distanceTo(c.g.position) / 330, 1, up ? 7 : 2.2) : 1;
    c.g.scale.setScalar(size);
    if (up) { c.turn += dt * 30; c.g.rotors.forEach((r, j) => { r.rotation.y = j % 2 ? c.turn : -c.turn; }); }
    c.stem.visible = up;
    c.stem.position.set(c.g.position.x, 0, c.g.position.z);
    c.stem.scale.y = Math.max(c.g.position.y, 0.1);
    c.tag.at.copy(c.g.position).y += 9 * size;
    c.tag.on = up || i === selected;
    c.tag.el.classList.toggle("on", i === selected);
    // trail: the last snapshots, fading out
    c.trail.visible = up;
    if (up) {
      const P = c.trail.geometry.attributes.position, C = c.trail.geometry.attributes.color;
      const span = 50, stepT = span / (TRAIL - 1);
      let f = lo;
      for (let j = 0; j < TRAIL; j++) {
        const time = Math.max(t - j * stepT, frames[0].t);
        while (f > 0 && frames[f].t > time) f--;
        const g = frames[f], h = frames[Math.min(f + 1, frames.length - 1)], m = h.t > g.t ? Math.min((time - g.t) / (h.t - g.t), 1) : 0;
        P.setXYZ(j, mix(g.a[i][0], h.a[i][0], m), mix(g.a[i][2], h.a[i][2], m) + 1.5, -mix(g.a[i][1], h.a[i][1], m));
        C.setXYZW(j, hot.r, hot.g, hot.b, 0.9 * (1 - j / TRAIL));
      }
      P.needsUpdate = C.needsUpdate = true;
    }
    c.g.visible = !(i === selected && follow === "cockpit");
    if (i === selected && follow === "cockpit") {
      const yaw = c.g.rotation.y + look.yaw, cos = Math.cos(look.pitch);
      camera.position.copy(c.g.position).add(new THREE.Vector3(Math.cos(c.g.rotation.y) * 4, 2, -Math.sin(c.g.rotation.y) * 4));
      controls.target.copy(camera.position).add(new THREE.Vector3(Math.cos(yaw) * cos, Math.sin(look.pitch), -Math.sin(yaw) * cos).multiplyScalar(100));
      camera.lookAt(controls.target);
    } else if (i === selected && follow) {
      const move = c.g.position.clone().sub(old);
      if (move.length() < 400) camera.position.add(move);
      controls.target.copy(c.g.position);
    }
  });
}
function place() {
  const w = innerWidth, h = innerHeight;
  camera.updateMatrixWorld();
  const to = tmp.copy(controls.target).sub(camera.position);
  $("rose").setAttribute("transform", `rotate(${(-Math.atan2(to.x, -to.z) * 180) / Math.PI})`);
  for (const g of tags) {
    tmp.copy(g.at).project(camera);
    const show = g.on && tmp.z < 1 && Math.abs(tmp.x) < 1.1 && Math.abs(tmp.y) < 1.1 && (!g.zone || routeGroup.visible);
    g.el.style.visibility = show ? "visible" : "hidden";
    if (show) g.el.style.transform = `translate(${((tmp.x + 1) / 2) * w}px,${((1 - tmp.y) / 2) * h}px) translate(-50%,-100%)`;
  }
}

/* ---------- controls ---------- */
const look = { yaw: 0, pitch: -0.18 };
// "" is the free camera, "chase" stays behind the selected aircraft, "cockpit" sits in it.
function chase(mode) {
  const c = craft[selected]?.g, was = follow;
  follow = c ? mode : "";
  controls.enabled = follow !== "cockpit";
  dragMode(follow === "chase");
  camera.fov = follow === "cockpit" ? 62 : 42;
  resize();
  if (follow) view = null;
  if (follow === "cockpit") Object.assign(look, { yaw: 0, pitch: -0.18 });
  if (!c || (was !== "cockpit" && follow !== "chase")) return;
  // Step back behind the aircraft, also when leaving the cockpit.
  const yaw = c.rotation.y;
  camera.position.copy(c.position).add(new THREE.Vector3(-Math.cos(yaw) * 130, 55, Math.sin(yaw) * 130));
  controls.target.copy(c.position);
}
function select(i, mode = "") {
  if (follow) chase("");
  selected = i;
  if (mode) chase(mode);
}

/* Moving the view: keys and the on-screen buttons do the same things, for as long as they are held. */
const KEYS = {
  KeyW: "forward", ArrowUp: "forward", KeyS: "back", ArrowDown: "back", KeyA: "left", ArrowLeft: "left", KeyD: "right", ArrowRight: "right",
  KeyQ: "turnLeft", KeyE: "turnRight", KeyR: "tiltUp", KeyF: "tiltDown", Equal: "zoomIn", NumpadAdd: "zoomIn", Minus: "zoomOut", NumpadSubtract: "zoomOut",
};
const held = new Map(); // what holds an action down (a key or a button) -> the action
const typing = (el) => el.matches?.("input, select, textarea");
addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return;
  if (e.code === "Escape") { if (follow) chase(""); return; }
  if (!KEYS[e.code]) return;
  held.set(e.code, KEYS[e.code]);
  e.preventDefault();
});
addEventListener("keyup", (e) => held.delete(e.code));
addEventListener("blur", () => held.clear());
document.querySelectorAll("#nav button").forEach((b) => {
  const go = b.dataset.go;
  if (!go) return;
  b.onpointerdown = (e) => { held.set(b, go); b.setPointerCapture(e.pointerId); };
  b.onpointerup = b.onpointercancel = b.onlostpointercapture = () => held.delete(b);
  b.oncontextmenu = (e) => e.preventDefault();
  b.onclick = (e) => { if (e.detail === 0) { held.set(b, go); steer(0.25); held.delete(b); } }; // Enter or Space
});
const UP = new THREE.Vector3(0, 1, 0), ball = new THREE.Spherical();
function steer(dt) {
  if (!held.size) return;
  const on = new Set(held.values()), axis = (a, b) => on.has(a) - on.has(b);
  view = null;
  $("hint").hidden = true;
  if (follow === "cockpit") {
    look.yaw += (axis("turnLeft", "turnRight") + axis("left", "right")) * dt * 1.2;
    look.pitch = THREE.MathUtils.clamp(look.pitch + (axis("tiltUp", "tiltDown") + axis("forward", "back")) * dt, -1.3, 0.9);
    return;
  }
  const along = axis("forward", "back"), side = axis("right", "left");
  if ((along || side) && follow) chase("");
  const arm = camera.position.clone().sub(controls.target);
  if (along || side) {
    const ahead = new THREE.Vector3(-arm.x, 0, -arm.z).normalize(), right = ahead.clone().cross(UP);
    const step = ahead.multiplyScalar(along).add(right.multiplyScalar(side)).normalize().multiplyScalar(Math.max(arm.length(), 150) * 0.8 * dt);
    camera.position.add(step);
    controls.target.add(step);
  }
  ball.setFromVector3(arm);
  ball.theta += axis("turnRight", "turnLeft") * dt * 1.2;
  ball.phi = THREE.MathUtils.clamp(ball.phi + axis("tiltUp", "tiltDown") * dt * 0.8, 0.02, controls.maxPolarAngle);
  ball.radius = THREE.MathUtils.clamp(ball.radius * Math.exp(axis("zoomOut", "zoomIn") * dt * 1.6), controls.minDistance, controls.maxDistance);
  camera.position.setFromSpherical(ball).add(controls.target);
}
function keepInside() { // do not drift away from the map
  const [x0, y0, x1, y1] = area, p = controls.target;
  const dx = THREE.MathUtils.clamp(p.x, x0, x1) - p.x, dz = THREE.MathUtils.clamp(p.z, -y1, -y0) - p.z;
  if (!dx && !dz) return;
  p.x += dx; p.z += dz;
  camera.position.x += dx; camera.position.z += dz;
}

let down;
const ray = new THREE.Raycaster();
const aim = (e) => ray.setFromCamera(new THREE.Vector2((e.clientX / innerWidth) * 2 - 1, 1 - (e.clientY / innerHeight) * 2), camera);
const canvas = renderer.domElement;
canvas.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; view = null; $("hint").hidden = true; });
canvas.addEventListener("wheel", () => { view = null; $("hint").hidden = true; }, { passive: true });
canvas.addEventListener("pointermove", (e) => {
  if (follow !== "cockpit" || !e.buttons) return;
  look.yaw += e.movementX * 0.004;
  look.pitch = THREE.MathUtils.clamp(look.pitch + e.movementY * 0.004, -1.3, 0.9);
});
canvas.addEventListener("pointerup", (e) => {
  if (!down || e.button !== 0 || follow === "cockpit" || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
  aim(e);
  const hit = ray.intersectObjects(craft.map((c) => c.hit))[0];
  if (hit) select(hit.object.userData.i);
});
canvas.addEventListener("dblclick", (e) => { // fly closer to the spot
  if (follow) return;
  aim(e);
  const spot = ray.ray.intersectPlane(new THREE.Plane(UP, 0), new THREE.Vector3());
  if (!spot || Math.hypot(spot.x, spot.z) > 9000) return;
  const arm = camera.position.clone().sub(controls.target);
  view = { at: spot, pos: spot.clone().add(arm.setLength(Math.max(arm.length() * 0.45, 250))) };
});
$("close").onclick = () => select(-1);
$("follow").onclick = () => chase(follow === "chase" ? "" : "chase");
$("cockpit").onclick = () => chase(follow === "cockpit" ? "" : "cockpit");
$("home").onclick = () => overview(false);
$("north").onclick = () => {
  if (follow) return;
  const arm = camera.position.clone().sub(controls.target);
  view = { at: controls.target.clone(), pos: controls.target.clone().add(new THREE.Vector3(0, arm.y, Math.hypot(arm.x, arm.z))) };
};
$("play").onclick = () => {
  playing = !playing;
  $("play").textContent = playing ? "❚❚" : "▶";
  $("play").setAttribute("aria-label", playing ? "Pause" : "Play");
  if (live) post({ speed: playing ? rate : 0 });
};
$("time").oninput = () => { t = +$("time").value; };
$("rate").append(...[1, 4, 10].map((r) => {
  const b = document.createElement("button");
  b.textContent = `${r}×`;
  b.setAttribute("aria-pressed", r === rate);
  b.onclick = () => {
    rate = r;
    [...$("rate").children].forEach((o) => o.setAttribute("aria-pressed", o === b));
    if (live && playing) post({ speed: r });
  };
  return b;
}));
$("lRoutes").onchange = (e) => { routeGroup.visible = e.target.checked; };
$("lWind").onchange = (e) => { wind.visible = e.target.checked; };
$("lSrc").onchange = (e) => { paint(e.target.checked); $("key").hidden = !e.target.checked; };
for (const id of ["sWind", "sDir", "sVis"]) {
  $(id).oninput = () => { manualUntil = performance.now() + 1500; readout(); };
  $(id).onchange = () => {
    const w = +$("sWind").value;
    post({ weather: { wind: w, gust: w * 1.5, from_deg: +$("sDir").value, visibility: +$("sVis").value } });
  };
}
$("auto").onclick = () => post({ weather_auto: true });
$("send").onclick = async () => {
  const r = await post({ flight: [$("from").value, $("to").value] });
  $("reply").textContent = r.ok ? "Requested. It leaves when an aircraft and a pad are free." : r.error;
};

/* ---------- start ---------- */
try {
  const [c, world] = await Promise.all([get("data/config.json"), get("data/world.json")]);
  config = c;
  live = c.mode === "live";
  document.body.classList.toggle("live", live);
  $("live").hidden = !live;
  city(world);
  renderer.shadowMap.needsUpdate = true;
  overview(true);
  $("runs").append(...c.runs.map((r) => {
    const b = document.createElement("button");
    b.textContent = r.title;
    b.dataset.id = r.id;
    b.onclick = () => choose(r.id);
    return b;
  }));
  if (live) {
    await poll();
    for (const id of ["from", "to"]) $(id).append(...run.vertiports.map((v) => new Option(v.name, v.id)));
    $("to").selectedIndex = 1;
  } else await choose(c.runs[0].id);
  // ?still stops the loop so that a test can draw single frames.
  if (new URLSearchParams(location.search).has("still")) {
    window.drawAt = (time, i, mode) => {
      playing = false;
      t = time;
      if (i !== undefined) select(i, mode);
      clock = performance.now();
      uiAt = 0;
      draw(clock + 16);
    };
    window.viewState = () => ({ position: camera.position.toArray(), target: controls.target.toArray() });
  } else renderer.setAnimationLoop(draw);
} catch (error) {
  $("load").hidden = false;
  $("load").textContent = `The view could not start: ${error.message}`;
}

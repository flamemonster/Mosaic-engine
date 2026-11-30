/*
 * web3d — browser front-end (classic script; works from file://).
 *
 * Renders the Python engine's per-frame snapshot with three.js, feeds input
 * back into Pyodide, and exposes the `enginebridge` module that Python uses
 * for storage / audio / networking.
 *
 * Both three.js and Pyodide are pulled in with dynamic import() at runtime
 * (no <script type="module"> / importmap), because ES module tags are blocked
 * over the file:// protocol in Chrome.
 */

"use strict";

const THREE_URL   = "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js";
const PYODIDE_MJS = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/pyodide.mjs";
const PYODIDE_DIR = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/";

// Minimal starting world — replaces game.py when you hit "Starter: empty world".
const STARTER_WORLD = `
# Minimal starting world. Replace this file with your own build(eng) + scripts.

PLAYER_SCRIPT = """
def on_start():
    self.collidable = True
    world.add_physics(self)
    prop("speed", 6.0, "float", "Move speed")
    prop("jump", 8.5, "float", "Jump strength")
    ui_set("hint", "WASD / arrows move - space jump - mouse look")

def on_update(dt):
    yaw = math.radians(world.camera.ry)
    fx, fz = -math.sin(yaw), -math.cos(yaw)
    rx, rz =  math.cos(yaw), -math.sin(yaw)
    mx = fx * input.action_axis("move_back", "move_forward")
    mz = fz * input.action_axis("move_back", "move_forward")
    mx += rx * input.action_axis("move_left", "move_right")
    mz += rz * input.action_axis("move_left", "move_right")
    mag = math.sqrt(mx * mx + mz * mz)
    body = self.get_component("PhysicsBody")
    if mag > 1e-6:
        body.velocity.x = mx / mag * self.props["speed"]
        body.velocity.z = mz / mag * self.props["speed"]
        self.ry = math.degrees(math.atan2(mx, mz))
    if input.pressed(" ") and abs(body.velocity.y) < 0.01:
        body.velocity.y = self.props["jump"]
"""

CAM_SCRIPT = """
DIST = 7.0

def on_start():
    self.ry = 0.0
    self.pitch = -12.0

def on_update(dt):
    self.ry += input.mouse_dx * 0.18
    self.pitch -= input.mouse_dy * 0.15
    p = world.find("Player")
    if p:
        yaw = math.radians(self.ry)
        self.x = p.x + math.sin(yaw) * DIST
        self.y = p.y + 2.4
        self.z = p.z + math.cos(yaw) * DIST
"""

def build(eng):
    w = eng.world
    w.add_box("Ground", 0, -0.5, 0, size=(60, 1, 60), color=(90, 140, 100))
    w.add_box("Crate", 3, 0.7, 3, size=(1.4, 1.4, 1.4), color=(160, 120, 90))

    def _player():
        o = GameObject3D("Player", "capsule", 0, 0, 0)
        o.radius, o.height = 0.45, 1.1
        o.color = (70, 160, 235); o.collidable = True
        o.script = PLAYER_SCRIPT
        return o
    w.define_template("Player", _player)
    w.spawn("Player", 0, 2, 0)

    w.camera.script = CAM_SCRIPT
    w.gravity = 18.0
`;

// ── boot plumbing ────────────────────────────────────────────────────────────

const srcBlocks = [...document.querySelectorAll("script[data-src]")];
const pythonSource = srcBlocks.map(b => b.textContent).join("\n");
const bootStatus = document.getElementById("boot-status");

function status(msg, isError = false) {
  if (bootStatus) {
    bootStatus.textContent = msg;
    bootStatus.classList.toggle("error", isError);
  }
}

const buildMeta = document.querySelector('meta[name="web3d-build"]');
const BUILD = buildMeta ? buildMeta.content : "dev";
status(`build ${BUILD} — loading…`);

// Persistent on-screen error log (kept visible so quick failures stay readable)
const errlogEl = document.createElement("pre");
errlogEl.id = "errlog";
const bannerEl = document.getElementById("banner");
if (bannerEl) bannerEl.querySelector(".banner-box").appendChild(errlogEl);

function logError(msg) {
  if (errlogEl) {
    errlogEl.textContent += (errlogEl.textContent ? "\n" : "") + String(msg);
    errlogEl.scrollTop = errlogEl.scrollHeight;
  }
}

function fail(heading, err) {
  const detail = (err && (err.stack || err.message)) || String(err);
  status(`${heading}: ${detail}`, true);
  logError(detail);
  if (bannerEl) bannerEl.classList.remove("gone");
  begun = false;
  if (console && console.error) console.error(err);
}

// ── enginebridge module (surfaces JS to Python) ──────────────────────────────

const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
const activeOscs = new Set();
const netChan = "BroadcastChannel" in window
  ? new BroadcastChannel("web3d-net") : null;
const netQueue = [];

if (netChan) {
  netChan.onmessage = (e) => { netQueue.push(e.data); };
}

const bridge = {
  console_log(msg) {
    console.log("[py]", msg);
    if (bootStatus) bootStatus.textContent = msg;
    logError(msg);
  },

  // audio ---------------------------------------------------------------
  audio_tone(freq, dur, volume, waveform) {
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = waveform || "square";
    osc.frequency.value = freq;
    gain.gain.value = 0.0001;
    const t0 = audioCtx.currentTime;
    gain.gain.setValueAtTime(volume || 0.4, t0);
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + (dur || 0.15));
    osc.connect(gain).connect(audioCtx.destination);
    osc.start();
    osc.stop(t0 + (dur || 0.15) + 0.02);
    activeOscs.add(osc);
    osc.onended = () => activeOscs.delete(osc);
    if (audioCtx.state === "suspended") audioCtx.resume();
  },
  audio_play(path, volume, loop) {
    console.warn("[web3d] audio_play is a stub (no asset pipeline yet):", path);
    this.audio_tone(180, 0.2, volume, "sawtooth");
  },
  audio_stop_all() {
    for (const o of activeOscs) { try { o.stop(); } catch (_) {} }
    activeOscs.clear();
  },

  // storage (localStorage) ------------------------------------------------
  load(slot) {
    try {
      const raw = localStorage.getItem(`web3d:${slot}`);
      return raw ? JSON.parse(raw) : {};
    } catch (_) { return {}; }
  },
  save(slot, data) {
    try { localStorage.setItem(`web3d:${slot}`, JSON.stringify(data)); }
    catch (_) { /* quota / privacy mode */ }
  },

  // networking (multi-tab demo bus) ----------------------------------------
  net_broadcast(event, args) {
    if (netChan) netChan.postMessage({ event, args, t: Date.now() });
  },
  net_poll() {
    return netQueue.splice(0).map(m => [m.event, ...m.args]);
  },
};

// ── renderer (created after three.js is imported) ────────────────────────────

let THREE = null;
let renderer = null;
let scene = null;
let camera = null;
const meshes = new Map();      // id -> { group, mesh, dims }

function createRenderer() {
  const canvas = document.getElementById("gl");
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x87b9e8);
  scene.fog = new THREE.Fog(0x87b9e8, 60, 120);

  camera = new THREE.PerspectiveCamera(60, 1, 0.1, 300);
  camera.rotation.order = "YXZ";

  const ambient = new THREE.AmbientLight(0xffffff, 0.65);
  scene.add(ambient);
  const sun = new THREE.DirectionalLight(0xffffff, 1.4);
  sun.position.set(25, 40, 18);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  scene.add(sun);

  resize();
}

function geometryFor(m) {
  switch (m.mesh) {
    case "box":      return new THREE.BoxGeometry(m.size_x, m.size_y, m.size_z);
    case "sphere":   return new THREE.SphereGeometry(m.radius, 24, 18);
    case "cylinder": return new THREE.CylinderGeometry(m.radius, m.radius, m.height, 24);
    case "cone":     return new THREE.ConeGeometry(m.radius, m.height, 24);
    case "capsule":  return new THREE.CapsuleGeometry(m.radius, m.height, 8, 16);
    case "plane":    return new THREE.PlaneGeometry(m.size_x, m.size_z, 1, 1);
    default:         return new THREE.BoxGeometry(1, 1, 1);
  }
}

function colorOf(rgb) {
  const c = new THREE.Color();
  if (Array.isArray(rgb) && rgb.length >= 3) {
    c.setRGB(rgb[0] / 255, rgb[1] / 255, rgb[2] / 255);
  } else {
    c.setRGB(0.5, 0.5, 0.5);
  }
  return c;
}

function ensureMesh(m) {
  let ent = meshes.get(m.id);
  if (!ent) {
    const mesh = new THREE.Mesh(
      geometryFor(m),
      new THREE.MeshStandardMaterial({
        color: colorOf(m.color), roughness: 0.6, metalness: 0.05,
        transparent: true,
      }));
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.userData.id = m.id;
    const group = new THREE.Group();
    group.add(mesh);
    scene.add(group);
    ent = { group, mesh, dims: null };
    meshes.set(m.id, ent);
  }
  return ent;
}

function applyMesh(m) {
  const { group, mesh } = ensureMesh(m);
  group.position.set(m.x, m.y, m.z);
  group.rotation.set(THREE.MathUtils.degToRad(m.rx || 0),
                     THREE.MathUtils.degToRad(m.ry || 0),
                     THREE.MathUtils.degToRad(m.rz || 0));
  group.scale.set(m.sx ?? 1, m.sy ?? 1, m.sz ?? 1);

  const dimsKey = [m.mesh, m.size_x, m.size_y, m.size_z, m.radius, m.height]
    .join("|");
  const ent = meshes.get(m.id);
  if (ent.dims !== dimsKey) {          // geometry-affecting change: rebuild
    mesh.geometry.dispose();
    mesh.geometry = geometryFor(m);
    ent.dims = dimsKey;
  }
  const mat = mesh.material;
  mat.color.copy(colorOf(m.color));
  mat.opacity = (m.alpha ?? 1.0);
  group.visible = m.visible !== false;
}

function removeMesh(id) {
  const ent = meshes.get(id);
  if (ent) {
    scene.remove(ent.group);
    ent.mesh.geometry.dispose();
    ent.mesh.material.dispose();
    meshes.delete(id);
  }
}

// ── input collection ────────────────────────────────────────────────────────

const keys = new Set();            // held keys
let mouseDown = 0;                 // bitmask of buttons
let mouseDX = 0, mouseDY = 0;      // accumulated movement since last frame
let scrollY = 0;
let clickId = null;                // object id ray-hit this frame
let mouseUV = [0.5, 0.5];

window.addEventListener("keydown", (e) => keys.add(e.key.toLowerCase()));
window.addEventListener("keyup", (e) => keys.delete(e.key.toLowerCase()));
window.addEventListener("mousedown", (e) => { mouseDown |= 1 << e.button; });
window.addEventListener("mouseup", (e) => { mouseDown &= ~(1 << e.button); });
window.addEventListener("wheel", (e) => { scrollY += Math.sign(e.deltaY); },
                        { passive: true });
window.addEventListener("mousemove", (e) => {
  const locked = document.pointerLockElement === canvas;
  if (!locked && !(mouseDown & 1)) return;   // look with pointer lock, or drag
  mouseDX += e.movementX; mouseDY += e.movementY;
});
document.addEventListener("mousemove", (e) => {
  const r = document.getElementById("gl").getBoundingClientRect();
  mouseUV = [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height];
});

const canvas = document.getElementById("gl");
canvas.addEventListener("click", () => {
  if (!document.pointerLockElement) canvas.requestPointerLock();
});
canvas.addEventListener("mousedown", rayPick);

function rayPick(e) {
  if (!camera) return;
  const r = canvas.getBoundingClientRect();
  const ndc = new THREE.Vector2(
    ((e.clientX - r.left) / r.width) * 2 - 1,
    -((e.clientY - r.top) / r.height) * 2 + 1);
  const rc = new THREE.Raycaster();
  rc.setFromCamera(ndc, camera);
  const hits = rc.intersectObjects([...meshes.values()].map(ent => ent.mesh), false);
  if (hits.length) clickId = hits[0].object.userData.id ?? null;
}

function gamepadState() {
  const pads = navigator.getGamepads ? navigator.getGamepads() : [];
  const gp = pads.find(p => p && p.connected);
  if (!gp) return null;
  const out = {};
  const names = ["a", "b", "x", "y", "lb", "rb", "back", "start",
                 "ls", "rs", "up", "down", "left", "right"];
  gp.buttons.forEach((b, i) => { out[names[i] || `b${i}`] = b.pressed; });
  return out;
}

function takeInputMap(dt) {
  const im = {
    dt: dt,
    keys: [...keys],
    mouse_down: mouseDown,
    mdx: mouseDX, mdy: mouseDY,
    scroll: scrollY,
    click_id: clickId,
    uv: mouseUV,
  };
  const gp = gamepadState();
  if (gp) im.gamepad = gp;
  mouseDX = 0; mouseDY = 0; scrollY = 0; clickId = null;
  return im;
}

// ── HUD ─────────────────────────────────────────────────────────────────────

const hudRoot = document.getElementById("hud-inner");
const hudEls = new Map();

function applyHud(items) {
  const seen = new Set();
  for (const it of items || []) {
    seen.add(it.id);
    let el = hudEls.get(it.id);
    if (!el) {
      el = document.createElement("div");
      el.className = "hud-item";
      el.innerHTML = '<div class="hud-label"></div><div class="hud-text"></div>';
      hudRoot.appendChild(el);
      hudEls.set(it.id, el);
    }
    el.querySelector(".hud-label").textContent = it.label || "";
    el.querySelector(".hud-text").textContent = it.text ?? "";
  }
  for (const [id, el] of hudEls) {
    if (!seen.has(id)) { el.remove(); hudEls.delete(id); }
  }
}

// ── main loop / resize ───────────────────────────────────────────────────────

let begun = false;

function resize() {
  if (!renderer || !camera) return;
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
}
window.addEventListener("resize", resize);

let last = performance.now();

async function loop(now) {
  requestAnimationFrame(loop);
  if (!begun || !pyodide) return;
  const dt = Math.min(0.05, (now - last) / 1000);
  last = now;

  let snap;
  try {
    const frameFn = pyodide.globals.get("engine_frame_json");
    const json = frameFn(JSON.stringify(takeInputMap(dt)));
    snap = JSON.parse(json);
  } catch (err) {
    fail("Engine error", err);
    return;
  }

  const seen = new Set();
  for (const m of snap.objects) { seen.add(m.id); applyMesh(m); }
  for (const id of meshes.keys()) { if (!seen.has(id)) removeMesh(id); }

  const c = snap.camera || {};
  camera.position.set(c.x ?? 0, c.y ?? 2, c.z ?? 8);
  camera.rotation.y = THREE.MathUtils.degToRad(c.yaw ?? 0);
  camera.rotation.x = THREE.MathUtils.degToRad(c.pitch ?? 0);
  camera.fov = c.fov ?? 60;
  camera.updateProjectionMatrix();

  applyHud(snap.hud);
  renderer.render(scene, camera);
}

// ── boot ─────────────────────────────────────────────────────────────────────

let pyodide = null;

async function init() {
  try {
    status("Loading renderer (three.js)…");
    THREE = await import(THREE_URL);
    createRenderer();

    status("Loading Pyodide (first run downloads ~30 MB)…");
    const py = await import(PYODIDE_MJS);
    const loadPyodide = py.loadPyodide;
    pyodide = await loadPyodide({ indexURL: PYODIDE_DIR });
    pyodide.registerJsModule("enginebridge", bridge);
    // BRIDGE must exist in the namespace the Python source is exec'd into.
    pyodide.globals.set("BRIDGE", bridge);

    status("Compiling engine + demo…");
    await pyodide.runPythonAsync(pythonSource);

    status("Starting…");
    const boot = pyodide.globals.get("engine_boot");
    boot();

    const banner = document.getElementById("banner");
    if (banner) banner.classList.add("gone");

    begun = true;
    last = performance.now();
    requestAnimationFrame(loop);
  } catch (err) {
    fail("Failed to start", err);
  }
}

// ── in-browser authoring panel ──────────────────────────────────────────────
// Edit any embedded Python block, apply it, and the engine rebuilt in place.
// Edits persist to localStorage under "web3d:edits"; Ctrl+Enter = apply.

const defaultSources = srcBlocks.map(
  b => b.textContent.replace(/^# [^\n]*\n/, ""));
let editedBlocks = {};
try { editedBlocks = JSON.parse(localStorage.getItem("web3d:edits") || "{}") || {}; }
catch (_) {}

function neutralise(s) {
  return s.replace(/<\/script/gi, "<\\/script").replace(/<!--/g, "<\\!--");
}

function blockBody(i) {
  const name = srcBlocks[i].dataset.src;
  return (editedBlocks[name] != null) ? editedBlocks[name] : defaultSources[i];
}

function buildSourceFromEdits() {
  return srcBlocks.map((el, i) =>
    `# ${el.dataset.src}\n` + neutralise(blockBody(i))).join("\n\n");
}

function persistEdits() {
  try { localStorage.setItem("web3d:edits", JSON.stringify(editedBlocks)); }
  catch (_) {}
}

function buildEditorUI() {
  const wrap = document.createElement("div");
  wrap.id = "editor";
  wrap.innerHTML = `
    <div class="ed-row">
      <select id="ed-file"></select>
      <button id="ed-apply">Apply &amp; Play</button>
    </div>
    <textarea id="ed-text" spellcheck="false"></textarea>
    <div class="ed-row ed-row2">
      <button id="ed-starter">Starter: empty world</button>
      <button id="ed-reset">Reset this block</button>
      <div class="ed-hint">Ctrl+Enter = apply · edits persist</div>
    </div>`;
  document.body.appendChild(wrap);

  const sel = wrap.querySelector("#ed-file");
  srcBlocks.forEach((el, i) => {
    const o = document.createElement("option");
    o.value = i;
    o.textContent = ((el.dataset.src + " ").includes("game.py")) ? "game.py (your world)" : el.dataset.src;
    sel.appendChild(o);
  });
  const text = wrap.querySelector("#ed-text");
  let cur = 0;

  function load(i) {
    cur = i;
    sel.value = i;
    text.value = blockBody(i);
  }
  sel.onchange = () => load(+sel.value);
  text.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      applyEdits();
    }
  });
  wrap.querySelector("#ed-apply").onclick = applyEdits;
  wrap.querySelector("#ed-reset").onclick = () => {
    delete editedBlocks[srcBlocks[cur].dataset.src];
    persistEdits();
    load(cur);
  };
  wrap.querySelector("#ed-starter").onclick = () => {
    const gi = srcBlocks.findIndex(b => b.dataset.src === "game.py");
    if (gi < 0) return;
    editedBlocks["game.py"] = STARTER_WORLD;
    persistEdits();
    load(gi);
  };
  wrap.id = "editor";
  return wrap;
}

const editorEl = buildEditorUI();
const edBtn = document.createElement("button");
edBtn.id = "ed-floating";
edBtn.textContent = "Edit";
edBtn.onclick = () => editorEl.classList.toggle("open");
document.body.appendChild(edBtn);

const hidden = null;
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "e") {
    e.preventDefault();
    editorEl.classList.toggle("open");
  }
});

async function applyEdits() {
  if (!pyodide) return;
  editorEl.classList.remove("open");
  const src = buildSourceFromEdits();
  persistEdits();
  try {
    status("Compiling edited sources…");
    await pyodide.runPythonAsync(src);
    status("Starting…");
    pyodide.globals.get("engine_boot")();
    for (const id of [...meshes.keys()]) removeMesh(id);
    for (const [key, el] of [...hudEls]) { el.remove(); hudEls.delete(key); }
    if (bannerEl) bannerEl.classList.add("gone");
    begun = true;
    last = performance.now();
    status("Running — Ctrl+E to edit again");
  } catch (err) {
    fail("Apply failed", err);
  }
}

if (document.readyState === "loading") {
  window.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
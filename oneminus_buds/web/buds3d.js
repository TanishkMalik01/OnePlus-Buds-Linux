import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

const COLORWAYS = {
  starry_black: {
    label: 'Starry Black',
    shell: 0x1e2330,
    lidInner: 0x10131b,
    cradle: 0x0b0e14,
    budBody: 0x242a3a,
    budTip: 0x13161f,
    logoColor: 'rgba(235, 232, 224, 0.85)',
    roughness: 0.36,
    metalness: 0.16,
    clearcoat: 0.38
  },
  soft_jade: {
    label: 'Soft Jade',
    shell: 0x8ea89c,
    lidInner: 0x4f635a,
    cradle: 0x45564e,
    budBody: 0x9bb5a8,
    budTip: 0xdbe5df,
    logoColor: 'rgba(24, 34, 30, 0.78)',
    roughness: 0.30,
    metalness: 0.12,
    clearcoat: 0.50
  },
  moonlight: {
    label: 'Moonlight Pearl',
    shell: 0xe7e3d8,
    lidInner: 0xc9c3b5,
    cradle: 0xb7b0a0,
    budBody: 0xf4f1e8,
    budTip: 0xdcd6c8,
    logoColor: 'rgba(34, 31, 26, 0.72)',
    roughness: 0.26,
    metalness: 0.08,
    clearcoat: 0.62
  }
};

function spow(v, e) {
  return Math.sign(v) * Math.pow(Math.abs(v), e);
}

function makeSpring(val = 0) {
  return { pos: val, vel: 0, target: val };
}

function stepSpring(s, k, d, dt) {
  const steps = Math.max(2, Math.min(32, Math.ceil(dt / 0.008)));
  const h = dt / steps;
  for (let i = 0; i < steps; i++) {
    const f = (s.target - s.pos) * k;
    s.vel = (s.vel + f * h) * Math.exp(-d * h);
    s.pos += s.vel * h;
  }
  return s.pos;
}

function createSuperellipsoidBand(rx, ry, rz, p, phiStart, phiEnd, uSegs = 64, vSegs = 32, flipNormals = false) {
  const e = 2.0 / p;
  const positions = [];
  const uvs = [];
  const indices = [];

  for (let iv = 0; iv <= vSegs; iv++) {
    const vFrac = iv / vSegs;
    const phi = phiStart + (phiEnd - phiStart) * vFrac;
    const sinP = Math.sin(phi);
    const cosP = Math.cos(phi);
    for (let iu = 0; iu <= uSegs; iu++) {
      const uFrac = iu / uSegs;
      const theta = uFrac * Math.PI * 2;
      const x = rx * spow(cosP * Math.cos(theta), e);
      const y = ry * spow(sinP, e);
      const z = rz * spow(cosP * Math.sin(theta), e);
      positions.push(x, y, z);
      uvs.push(uFrac, vFrac);
    }
  }

  for (let iv = 0; iv < vSegs; iv++) {
    for (let iu = 0; iu < uSegs; iu++) {
      const a = iv * (uSegs + 1) + iu;
      const b = a + 1;
      const c = (iv + 1) * (uSegs + 1) + iu;
      const d = c + 1;
      if (!flipNormals) indices.push(a, c, d, a, d, b);
      else indices.push(a, d, c, a, b, d);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

function createRimRing(rxOut, rzOut, rxIn, rzIn, yLevel, p, phi, uSegs = 64, flip = false) {
  const e = 2.0 / p;
  const cosP = Math.cos(phi);
  const positions = [];
  const indices = [];

  for (let iu = 0; iu <= uSegs; iu++) {
    const theta = (iu / uSegs) * Math.PI * 2;
    const cx = spow(cosP * Math.cos(theta), e);
    const cz = spow(cosP * Math.sin(theta), e);
    positions.push(rxOut * cx, yLevel, rzOut * cz);
    positions.push(rxIn * cx, yLevel, rzIn * cz);
  }

  for (let iu = 0; iu < uSegs; iu++) {
    const a = iu * 2;
    const b = a + 1;
    const c = a + 2;
    const d = a + 3;
    if (!flip) indices.push(a, b, d, a, d, c);
    else indices.push(a, d, b, a, c, d);
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

function createCradleDeck(rx, rz, p, phiSplit, uSegs = 64, rSegs = 14) {
  const e = 2.0 / p;
  const cosP = Math.cos(phiSplit);
  const yBase = 1.0 * spow(Math.sin(phiSplit), e);
  const positions = [];
  const indices = [];

  for (let ir = 0; ir <= rSegs; ir++) {
    const frac = ir / rSegs;
    for (let iu = 0; iu <= uSegs; iu++) {
      const theta = (iu / uSegs) * Math.PI * 2;
      const x = rx * frac * spow(cosP * Math.cos(theta), e);
      const z = rz * frac * spow(cosP * Math.sin(theta), e);

      const dL = Math.hypot((x + 0.46) / 0.34, (z - 0.02) / 0.25);
      const dR = Math.hypot((x - 0.46) / 0.34, (z - 0.02) / 0.25);
      const dipL = dL < 1 ? 0.32 * Math.pow(1 - dL * dL, 1.4) : 0;
      const dipR = dR < 1 ? 0.32 * Math.pow(1 - dR * dR, 1.4) : 0;
      const rimDip = (1 - Math.pow(frac, 4)) * 0.04;
      const y = yBase - rimDip - Math.max(dipL, dipR);
      positions.push(x, y, z);
    }
  }

  for (let ir = 0; ir < rSegs; ir++) {
    for (let iu = 0; iu < uSegs; iu++) {
      const a = ir * (uSegs + 1) + iu;
      const b = a + 1;
      const c = (ir + 1) * (uSegs + 1) + iu;
      const d = c + 1;
      indices.push(a, b, d, a, d, c);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

function createContactShadowTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createRadialGradient(128, 128, 16, 128, 128, 120);
  grad.addColorStop(0, 'rgba(28, 25, 20, 0.36)');
  grad.addColorStop(0.55, 'rgba(28, 25, 20, 0.12)');
  grad.addColorStop(1, 'rgba(28, 25, 20, 0.0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 256, 256);
  return new THREE.CanvasTexture(canvas);
}

function createTurntableScaleTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, 512, 512);
  ctx.strokeStyle = 'rgba(92, 82, 66, 0.34)';
  ctx.lineWidth = 1.8;
  ctx.beginPath();
  ctx.arc(256, 256, 214, 0, Math.PI * 2);
  ctx.stroke();

  ctx.beginPath();
  ctx.arc(256, 256, 174, 0, Math.PI * 2);
  ctx.strokeStyle = 'rgba(92, 82, 66, 0.16)';
  ctx.lineWidth = 1.2;
  ctx.stroke();

  for (let i = 0; i < 48; i++) {
    const a = (i / 48) * Math.PI * 2;
    const cardinal = i % 12 === 0;
    const major = i % 4 === 0;
    const r1 = cardinal ? 190 : (major ? 198 : 206);
    const r2 = 214;
    ctx.strokeStyle = cardinal
      ? 'rgba(196, 56, 30, 0.55)'
      : (major ? 'rgba(92, 82, 66, 0.48)' : 'rgba(92, 82, 66, 0.24)');
    ctx.lineWidth = cardinal ? 2.4 : (major ? 1.8 : 1.1);
    ctx.beginPath();
    ctx.moveTo(256 + Math.cos(a) * r1, 256 + Math.sin(a) * r1);
    ctx.lineTo(256 + Math.cos(a) * r2, 256 + Math.sin(a) * r2);
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.anisotropy = 4;
  return tex;
}

function createLogoTexture(textColor) {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 128;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = textColor;
  ctx.font = '600 40px "Google Sans Flex", "Adwaita Sans", sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  const chars = 'ONEPLUS'.split('');
  const spacing = 42;
  const startX = canvas.width / 2 - ((chars.length - 1) * spacing) / 2;
  chars.forEach((ch, idx) => ctx.fillText(ch, startX + idx * spacing, canvas.height / 2));
  const tex = new THREE.CanvasTexture(canvas);
  tex.anisotropy = 8;
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function buildEarbudGroup(side, mats) {
  const group = new THREE.Group();

  const headGeo = new THREE.SphereGeometry(0.24, 36, 28);
  headGeo.scale(1.06, 0.96, 1.18);
  const head = new THREE.Mesh(headGeo, mats.budBody);
  head.position.set(0, 0.28, 0.02);
  group.add(head);

  const stemGeo = new THREE.CylinderGeometry(0.088, 0.066, 0.56, 28);
  const stem = new THREE.Mesh(stemGeo, mats.budBody);
  stem.position.set(side * 0.06, -0.04, 0.05);
  stem.rotation.z = side * -0.06;
  stem.rotation.x = 0.08;
  group.add(stem);

  const capGeo = new THREE.SphereGeometry(0.066, 20, 14);
  const cap = new THREE.Mesh(capGeo, mats.metalTrim);
  cap.position.set(side * 0.04, -0.32, 0.07);
  group.add(cap);

  const padGeo = new THREE.CapsuleGeometry(0.036, 0.18, 8, 16);
  const pad = new THREE.Mesh(padGeo, mats.touchPad);
  pad.position.set(side * 0.115, 0.07, 0.07);
  pad.rotation.z = side * -0.06;
  group.add(pad);

  const nozzleGeo = new THREE.CylinderGeometry(0.082, 0.095, 0.16, 24);
  const nozzle = new THREE.Mesh(nozzleGeo, mats.budBody);
  nozzle.position.set(side * -0.17, 0.25, -0.03);
  nozzle.rotation.z = side * 1.12;
  nozzle.rotation.y = side * -0.22;
  group.add(nozzle);

  const tipGeo = new THREE.SphereGeometry(0.135, 28, 20);
  tipGeo.scale(1.0, 0.88, 1.0);
  const tip = new THREE.Mesh(tipGeo, mats.budTip);
  tip.position.set(side * -0.25, 0.23, -0.04);
  tip.rotation.z = side * 1.12;
  group.add(tip);

  return group;
}

export function createBuds3DStage(initialPrefs = {}) {
  const canvas = document.getElementById('buds3dCanvas');
  const viewport = document.getElementById('motionViewport');
  if (!canvas || !viewport) return null;

  const ui = {
    stateBadge: document.getElementById('stageStateBadge')
  };

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.25;
  renderer.shadowMap.enabled = false;

  const scene = new THREE.Scene();

  const pmrem = new THREE.PMREMGenerator(renderer);
  const envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environment = envTex;

  const camera = new THREE.PerspectiveCamera(30, 16 / 10, 0.1, 40);
  camera.position.set(0, 0.65, 5.10);

  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.enablePan = false;
  controls.enableZoom = true;
  controls.minDistance = 3.0;
  controls.maxDistance = 8.2;
  controls.target.set(0, 0.14, 0);

  const keyLight = new THREE.DirectionalLight(0xfff9f0, 2.35);
  keyLight.position.set(2.4, 4.2, 4.2);
  scene.add(keyLight);

  const rimLight = new THREE.DirectionalLight(0xefe9dc, 1.2);
  rimLight.position.set(-3.4, 2.4, -2.8);
  scene.add(rimLight);

  const fillLight = new THREE.DirectionalLight(0xfff4ea, 0.85);
  fillLight.position.set(0, -1.6, 3.2);
  scene.add(fillLight);

  const cavityLight = new THREE.PointLight(0xfffaf0, 0, 3.4, 2);
  cavityLight.position.set(0, 0.88, 0.75);
  scene.add(cavityLight);

  const shadowGeo = new THREE.PlaneGeometry(3.3, 2.0);
  const shadowMat = new THREE.MeshBasicMaterial({ map: createContactShadowTexture(), transparent: true, opacity: 0.75, depthWrite: false });
  const shadowFloor = new THREE.Mesh(shadowGeo, shadowMat);
  shadowFloor.rotation.x = -Math.PI / 2;
  shadowFloor.position.y = -1.12;
  scene.add(shadowFloor);

  const dialFloor = new THREE.Mesh(
    new THREE.PlaneGeometry(3.8, 3.8),
    new THREE.MeshBasicMaterial({ map: createTurntableScaleTexture(), transparent: true, opacity: 0.85, depthWrite: false })
  );
  dialFloor.rotation.x = -Math.PI / 2;
  dialFloor.position.y = -1.125;
  scene.add(dialFloor);

  let colorKey = COLORWAYS[initialPrefs.colorway] ? initialPrefs.colorway : 'starry_black';
  const cw = COLORWAYS[colorKey];

  const mats = {
    shell: new THREE.MeshPhysicalMaterial({
      color: cw.shell,
      roughness: cw.roughness,
      metalness: cw.metalness,
      clearcoat: cw.clearcoat,
      clearcoatRoughness: 0.22,
      envMapIntensity: 1.2
    }),
    lidInner: new THREE.MeshStandardMaterial({
      color: cw.lidInner,
      roughness: 0.52,
      metalness: 0.1,
      envMapIntensity: 0.7
    }),
    cradle: new THREE.MeshStandardMaterial({
      color: cw.cradle,
      roughness: 0.38,
      metalness: 0.15,
      envMapIntensity: 0.9
    }),
    budBody: new THREE.MeshPhysicalMaterial({
      color: cw.budBody,
      roughness: 0.24,
      metalness: 0.16,
      clearcoat: 0.55,
      clearcoatRoughness: 0.16,
      envMapIntensity: 1.3
    }),
    budTip: new THREE.MeshStandardMaterial({
      color: cw.budTip,
      roughness: 0.72,
      metalness: 0.02
    }),
    touchPad: new THREE.MeshPhysicalMaterial({
      color: 0x33394a,
      roughness: 0.16,
      metalness: 0.45,
      clearcoat: 0.75
    }),
    metalTrim: new THREE.MeshStandardMaterial({
      color: 0xc2bcb0,
      roughness: 0.22,
      metalness: 0.88
    }),
    logo: new THREE.MeshBasicMaterial({
      map: createLogoTexture(cw.logoColor),
      transparent: true,
      depthWrite: false,
      polygonOffset: true,
      polygonOffsetFactor: -2
    }),
    led: new THREE.MeshStandardMaterial({
      color: 0xffffff,
      emissive: 0x2d6a4f,
      emissiveIntensity: 1.3,
      roughness: 0.2
    })
  };

  const heroGroup = new THREE.Group();
  scene.add(heroGroup);

  const RX = 1.32, RY = 1.00, RZ = 0.50, P = 2.55, PHI_SPLIT = 0.20;
  const ySplit = RY * spow(Math.sin(PHI_SPLIT), 2.0 / P);

  const caseGroup = new THREE.Group();
  heroGroup.add(caseGroup);

  caseGroup.add(new THREE.Mesh(createSuperellipsoidBand(RX, RY, RZ, P, -Math.PI / 2, PHI_SPLIT, 48, 18, false), mats.shell));
  caseGroup.add(new THREE.Mesh(createRimRing(RX, RZ, RX * 0.91, RZ * 0.88, ySplit, P, PHI_SPLIT, 48, false), mats.lidInner));
  caseGroup.add(new THREE.Mesh(createCradleDeck(RX * 0.91, RZ * 0.88, P, PHI_SPLIT, 48, 12), mats.cradle));

  const hingeMesh = new THREE.Mesh(new THREE.CapsuleGeometry(0.032, 0.62, 6, 12), mats.metalTrim);
  hingeMesh.rotation.z = Math.PI / 2;
  hingeMesh.position.set(0, ySplit, -RZ * 0.93);
  caseGroup.add(hingeMesh);

  const logoGeo = new THREE.PlaneGeometry(0.95, 0.24, 16, 4);
  const lPos = logoGeo.attributes.position;
  for (let i = 0; i < lPos.count; i++) {
    const x = lPos.getX(i);
    const y = lPos.getY(i);
    const nx = Math.min(0.95, Math.abs(x / RX));
    const ny = Math.min(0.95, Math.abs(y / RY));
    const zSurf = RZ * Math.pow(Math.max(0.02, 1 - Math.pow(nx, P) - Math.pow(ny, P)), 1.0 / P);
    lPos.setZ(i, zSurf + 0.012);
  }
  logoGeo.computeVertexNormals();
  const logoMesh = new THREE.Mesh(logoGeo, mats.logo);
  logoMesh.position.set(0, -0.05, 0);
  caseGroup.add(logoMesh);

  const ledMesh = new THREE.Mesh(new THREE.SphereGeometry(0.032, 16, 12), mats.led);
  ledMesh.scale.set(1, 1, 0.55);
  ledMesh.position.set(0, -0.44, RZ * 0.93);
  caseGroup.add(ledMesh);

  const ledGlow = new THREE.PointLight(0x2d6a4f, 0.35, 1.4);
  ledGlow.position.set(0, -0.44, RZ * 1.15);
  caseGroup.add(ledGlow);

  const lidPivot = new THREE.Group();
  lidPivot.position.set(0, ySplit, -RZ * 0.86);
  caseGroup.add(lidPivot);

  const lidOffsetGroup = new THREE.Group();
  lidOffsetGroup.position.set(0, -ySplit, RZ * 0.86);
  lidPivot.add(lidOffsetGroup);

  lidOffsetGroup.add(new THREE.Mesh(createSuperellipsoidBand(RX, RY, RZ, P, PHI_SPLIT, Math.PI / 2, 48, 16, false), mats.shell));
  lidOffsetGroup.add(new THREE.Mesh(createSuperellipsoidBand(RX * 0.91, RY * 0.91, RZ * 0.88, P, PHI_SPLIT, Math.PI / 2, 48, 14, true), mats.lidInner));
  lidOffsetGroup.add(new THREE.Mesh(createRimRing(RX, RZ, RX * 0.91, RZ * 0.88, ySplit, P, PHI_SPLIT, 48, true), mats.lidInner));

  const budL = buildEarbudGroup(-1, mats);
  const budR = buildEarbudGroup(1, mats);
  heroGroup.add(budL);
  heroGroup.add(budR);

  let mode = 'live';
  let liveSnap = null;
  let seqTime = 0;
  let lastDerivedKind = '';
  let simTime = 0;
  let lastTs = performance.now();
  let userDragging = false;
  let prevLidClosed = true;
  let latchBounce = 0;

  controls.addEventListener('start', () => { userDragging = true; });
  controls.addEventListener('end', () => { userDragging = false; });

  canvas.addEventListener('dblclick', () => {
    camera.position.set(0, 0.65, 5.10);
    controls.target.set(0, 0.14, 0);
    controls.update();
  });

  const springs = {
    lid: makeSpring(0),
    extractL: makeSpring(0),
    extractR: makeSpring(0),
    spreadL: makeSpring(0),
    spreadR: makeSpring(0),
    caseYaw: makeSpring(0),
    casePitch: makeSpring(0.14),
    caseScale: makeSpring(1),
    caseY: makeSpring(0)
  };

  function setColorMode(colorMode) {
    const isDark = colorMode === 'dark';
    renderer.toneMappingExposure = isDark ? 1.16 : 1.28;
    keyLight.intensity = isDark ? 2.1 : 2.38;
    shadowMat.opacity = isDark ? 0.85 : 0.65;
  }

  function setColorway(nextColor) {
    if (!COLORWAYS[nextColor]) return;
    colorKey = nextColor;
    const c = COLORWAYS[nextColor];
    mats.shell.color.setHex(c.shell);
    mats.shell.roughness = c.roughness;
    mats.shell.metalness = c.metalness;
    mats.shell.clearcoat = c.clearcoat;
    mats.lidInner.color.setHex(c.lidInner);
    mats.cradle.color.setHex(c.cradle);
    mats.budBody.color.setHex(c.budBody);
    mats.budTip.color.setHex(c.budTip);
    mats.logo.map?.dispose();
    mats.logo.map = createLogoTexture(c.logoColor);
    mats.logo.needsUpdate = true;
  }

  function setMode(nextMode) {
    mode = nextMode || 'live';
    seqTime = 0;
    document.querySelectorAll('[data-stage-mode]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.stageMode === mode);
    });
    updateStateLabel();
  }

  function syncFromSnapshot(snap) {
    liveSnap = snap;
    if (!snap) return;
    const derived = deriveLiveState();
    if (mode === 'live' && derived.kind !== lastDerivedKind) {
      lastDerivedKind = derived.kind;
      seqTime = 0;
    }
    updateStateLabel();
  }

  function isBudOutCode(code) {
    return code === 1 || code === 3 || code === 5 || code === 7;
  }

  function deriveLiveState() {
    if (!liveSnap) return { kind: 'disconnected', lidOpen: false, leftOut: false, rightOut: false };
    if (liveSnap.connecting) return { kind: 'connecting', lidOpen: true, leftOut: false, rightOut: false };
    if (!liveSnap.connected) return { kind: 'disconnected', lidOpen: false, leftOut: false, rightOut: false };
    if (liveSnap.findRingActive) return { kind: 'find', lidOpen: false, leftOut: true, rightOut: true };

    const w = liveSnap.wear || {};
    const leftOut = isBudOutCode(w.left);
    const rightOut = isBudOutCode(w.right);
    const lidOpen = liveSnap.battery?.case != null || (((w.case ?? 0) & 2) !== 0);

    if (!leftOut && !rightOut) {
      return { kind: lidOpen ? 'open_case' : 'close_case', lidOpen, leftOut: false, rightOut: false };
    }
    if (leftOut && !rightOut) return { kind: 'left_out', lidOpen, leftOut: true, rightOut: false };
    if (!leftOut && rightOut) return { kind: 'right_out', lidOpen, leftOut: false, rightOut: true };
    return { kind: 'in_ear', lidOpen, leftOut: true, rightOut: true };
  }

  function setLedColor(hex, intensity) {
    mats.led.emissive.setHex(hex);
    mats.led.emissiveIntensity = intensity;
    ledGlow.color.setHex(hex);
    ledGlow.intensity = intensity * 0.42;
  }

  function updateStateLabel() {
    if (!ui.stateBadge) return;
    const kind = mode === 'live' ? deriveLiveState().kind : mode;
    const labels = {
      connecting: 'CONNECTING',
      disconnected: 'STANDBY',
      find: 'RINGING',
      open_case: 'CASE OPEN',
      left_out: 'LEFT ACTIVE',
      right_out: 'RIGHT ACTIVE',
      close_case: 'DOCKED',
      in_ear: 'BOTH IN EAR'
    };
    ui.stateBadge.textContent = labels[kind] || 'LIVE';
  }

  function computeTargets(kind, t, liveState) {
    switch (kind) {
      case 'open_case':
        springs.lid.target = 1.0;
        springs.extractL.target = 0.0;
        springs.extractR.target = 0.0;
        springs.spreadL.target = 0.0;
        springs.spreadR.target = 0.0;
        springs.caseYaw.target = Math.sin(t * 0.6) * 0.14;
        springs.casePitch.target = 0.24;
        springs.caseScale.target = 1.04;
        springs.caseY.target = 0.04;
        setLedColor(0x2d6a4f, 1.3);
        break;
      case 'left_out': {
        const keepOpen = mode === 'left_out' || !!liveState?.lidOpen;
        const briefOpen = t < 0.72 && springs.extractL.pos < 0.55;
        springs.lid.target = keepOpen ? 0.96 : (briefOpen ? 0.92 : 0.0);
        springs.extractL.target = 1.0;
        springs.spreadL.target = 1.0;
        springs.extractR.target = 0.0;
        springs.spreadR.target = 0.0;
        springs.caseYaw.target = -0.14 + Math.sin(t * 0.5) * 0.08;
        springs.casePitch.target = keepOpen ? 0.22 : 0.14;
        springs.caseScale.target = 0.96;
        springs.caseY.target = -0.16;
        setLedColor(0x2d6a4f, 1.2);
        break;
      }
      case 'right_out': {
        const keepOpen = mode === 'right_out' || !!liveState?.lidOpen;
        const briefOpen = t < 0.72 && springs.extractR.pos < 0.55;
        springs.lid.target = keepOpen ? 0.96 : (briefOpen ? 0.92 : 0.0);
        springs.extractL.target = 0.0;
        springs.spreadL.target = 0.0;
        springs.extractR.target = 1.0;
        springs.spreadR.target = 1.0;
        springs.caseYaw.target = 0.14 + Math.sin(t * 0.5) * 0.08;
        springs.casePitch.target = keepOpen ? 0.22 : 0.14;
        springs.caseScale.target = 0.96;
        springs.caseY.target = -0.16;
        setLedColor(0x2d6a4f, 1.2);
        break;
      }
      case 'close_case': {
        const stillFloating = springs.extractL.pos > 0.16 || springs.extractR.pos > 0.16;
        springs.extractL.target = 0.0;
        springs.extractR.target = 0.0;
        springs.spreadL.target = 0.0;
        springs.spreadR.target = 0.0;
        springs.lid.target = (t < 0.50 && stillFloating) ? 0.95 : 0.0;
        springs.caseYaw.target = -0.16;
        springs.casePitch.target = 0.14;
        springs.caseScale.target = 0.98;
        springs.caseY.target = 0.0;
        setLedColor(0xb07d2b, Math.max(0.2, 1.2 - t * 0.4));
        break;
      }
      case 'connecting':
        springs.lid.target = 0.88;
        springs.extractL.target = 0.0;
        springs.extractR.target = 0.0;
        springs.spreadL.target = 0.0;
        springs.spreadR.target = 0.0;
        springs.caseYaw.target = Math.sin(t * 1.0) * 0.25;
        springs.casePitch.target = 0.22;
        springs.caseScale.target = 1.0;
        springs.caseY.target = 0.04;
        setLedColor(0xb07d2b, 1.3 + Math.sin(t * 6.0) * 0.5);
        break;
      case 'find':
        springs.lid.target = 0.0;
        springs.extractL.target = 1.0;
        springs.extractR.target = 1.0;
        springs.spreadL.target = 1.0;
        springs.spreadR.target = 1.0;
        springs.caseYaw.target = Math.sin(t * 1.4) * 0.22;
        springs.casePitch.target = 0.12;
        springs.caseScale.target = 0.95;
        springs.caseY.target = -0.12;
        setLedColor(0xc83a22, 1.6 + Math.sin(t * 10.0) * 0.8);
        break;
      case 'disconnected':
        springs.lid.target = 0.0;
        springs.extractL.target = 0.0;
        springs.extractR.target = 0.0;
        springs.spreadL.target = 0.0;
        springs.spreadR.target = 0.0;
        springs.caseYaw.target = -0.18;
        springs.casePitch.target = 0.12;
        springs.caseScale.target = 0.96;
        springs.caseY.target = 0.0;
        setLedColor(0x6e6a62, 0.2);
        break;
      default: {
        const stayOpen = mode === 'live' && !!liveState?.lidOpen;
        const extracting = t < 0.75 && (springs.extractL.pos < 0.55 || springs.extractR.pos < 0.55);
        springs.lid.target = stayOpen ? 0.96 : (extracting ? 0.92 : 0.0);
        springs.extractL.target = 1.0;
        springs.extractR.target = 1.0;
        springs.spreadL.target = 1.0;
        springs.spreadR.target = 1.0;
        springs.caseYaw.target = Math.sin(t * 0.5) * 0.12;
        springs.casePitch.target = stayOpen ? 0.20 : 0.14;
        springs.caseScale.target = 0.90;
        springs.caseY.target = -0.28;
        setLedColor(0x2d6a4f, 1.15);
        break;
      }
    }
  }

  function resizeIfNeeded() {
    const w = viewport.clientWidth;
    const h = viewport.clientHeight;
    if (w > 0 && h > 0) {
      const targetW = Math.floor(w);
      const targetH = Math.floor(h);
      if (canvas.width !== Math.floor(targetW * renderer.getPixelRatio()) ||
          canvas.height !== Math.floor(targetH * renderer.getPixelRatio())) {
        renderer.setSize(targetW, targetH, false);
        camera.aspect = targetW / targetH;
        camera.updateProjectionMatrix();
      }
    }
  }

  if (typeof ResizeObserver !== 'undefined') {
    const ro = new ResizeObserver(() => resizeIfNeeded());
    ro.observe(viewport);
  }

  function tick(now) {
    const dt = Math.min(0.25, Math.max(0.001, (now - lastTs) / 1000));
    lastTs = now;
    simTime += dt;
    seqTime += dt;

    resizeIfNeeded();

    const liveState = mode === 'live' ? deriveLiveState() : null;
    const kind = liveState ? liveState.kind : mode;
    computeTargets(kind, seqTime, liveState);

    const k = 155, d = 14;
    const lid = stepSpring(springs.lid, k, d, dt);
    const extractL = stepSpring(springs.extractL, k * 0.88, d, dt);
    const extractR = stepSpring(springs.extractR, k * 0.88, d, dt);
    const spreadL = stepSpring(springs.spreadL, k * 0.85, d, dt);
    const spreadR = stepSpring(springs.spreadR, k * 0.85, d, dt);
    const caseYaw = stepSpring(springs.caseYaw, 95, 15, dt);
    const casePitch = stepSpring(springs.casePitch, 110, 16, dt);
    const caseScale = stepSpring(springs.caseScale, k * 0.75, d, dt);
    const caseY = stepSpring(springs.caseY, 120, 16, dt);

    const isClosedNow = lid < 0.05 && springs.lid.target === 0;
    if (isClosedNow && !prevLidClosed) latchBounce = 0.07;
    prevLidClosed = isClosedNow;
    latchBounce *= Math.exp(-10.0 * dt);

    const floatL = Math.sin(simTime * 1.15 * Math.PI) * 0.045 * extractL;
    const floatR = Math.sin(simTime * 1.15 * Math.PI + 0.9) * 0.045 * extractR;

    heroGroup.position.set(0, caseY - latchBounce, 0);
    if (!userDragging) {
      heroGroup.rotation.y = caseYaw;
      heroGroup.rotation.x = casePitch;
    }
    heroGroup.scale.setScalar(caseScale);

    lidPivot.rotation.x = -Math.max(-0.04, lid * 1.80);
    cavityLight.intensity = Math.max(0, lid) * 2.2;

    const seatedX = 0.46, seatedY = 0.25, seatedZ = 0.02;
    const floatX = 1.05, floatY = 1.18, floatZ = 0.32;

    budL.position.set(
      -THREE.MathUtils.lerp(seatedX, floatX, spreadL),
      THREE.MathUtils.lerp(seatedY, floatY, extractL) + floatL,
      THREE.MathUtils.lerp(seatedZ, floatZ, extractL)
    );
    budR.position.set(
      THREE.MathUtils.lerp(seatedX, floatX, spreadR),
      THREE.MathUtils.lerp(seatedY, floatY, extractR) + floatR,
      THREE.MathUtils.lerp(seatedZ, floatZ, extractR)
    );

    budL.rotation.set(
      THREE.MathUtils.lerp(0.14, 0.08, extractL),
      THREE.MathUtils.lerp(-0.24, 0.40 + Math.sin(simTime * 0.9) * 0.14 * extractL, extractL),
      THREE.MathUtils.lerp(0.16, -0.08, extractL)
    );
    budR.rotation.set(
      THREE.MathUtils.lerp(0.14, 0.08, extractR),
      THREE.MathUtils.lerp(0.24, -0.40 - Math.sin(simTime * 0.9) * 0.14 * extractR, extractR),
      THREE.MathUtils.lerp(-0.16, 0.08, extractR)
    );

    budL.scale.setScalar(THREE.MathUtils.lerp(0.95, 1.38, extractL));
    budR.scale.setScalar(THREE.MathUtils.lerp(0.95, 1.38, extractR));

    if (viewport.clientWidth > 0 && viewport.clientHeight > 0) {
      controls.update();
      renderer.render(scene, camera);
    }
    requestAnimationFrame(tick);
  }

  setColorway(colorKey);
  setColorMode(initialPrefs.colorMode || 'light');
  updateStateLabel();
  renderer.compile(scene, camera);
  requestAnimationFrame(tick);

  return { setColorway, setColorMode, setMode, syncFromSnapshot, resizeIfNeeded };
}

"use strict";

// 3D view of the sampled area, in plain WebGL (no library).
// The terrain is drawn as 4x4-block columns, like a slice of a Minecraft world.
// Camera: ZQSD / WASD (physical keys) or arrows to move, Space to go up, Ctrl (or Shift)
// to go down, right-click + drag to turn, mouse wheel to change speed.
//
// Rendering uses local coordinates (world minus the map's north-west corner) so that
// float32 precision holds even far from the world origin.

const View3D = (() => {
  const SEA = 63;
  const SKY = [0.60, 0.75, 0.93];
  const STONE = [0.49, 0.49, 0.49];
  const DIRT = [0.53, 0.40, 0.29];
  const SAND = [0.80, 0.74, 0.55];
  const GRAVEL = [0.47, 0.45, 0.43];
  const WATER = [0.25, 0.46, 0.89];
  const FACES = [ // di, dj, shade (Minecraft-like face lighting)
    [0, -1, 0.8], [0, 1, 0.8], [-1, 0, 0.6], [1, 0, 0.6],
  ];
  const MOVE_KEYS = {
    KeyW: "f", ArrowUp: "f", KeyS: "b", ArrowDown: "b",
    KeyA: "l", ArrowLeft: "l", KeyD: "r", ArrowRight: "r",
    Space: "u", ControlLeft: "d", ControlRight: "d", ShiftLeft: "d", ShiftRight: "d",
  };
  const DIRS = ["nord", "nord-est", "est", "sud-est", "sud", "sud-ouest", "ouest", "nord-ouest"];

  let root, canvas, gl, prog, loc, labelsBox, hud;
  let meshes = { terrain: null, water: null, flora: null, beacons: null, build: null, buildAlpha: [] };
  let grid = null; // { n, cell, H: Int16Array, base, x0, z0 }
  let lastMap = null;
  let build = null; // the 3D preview: { render, front: [dx, dz] }
  let markers = [];
  let home = null;
  const cam = { x: 0, y: 100, z: 0, yaw: 0, pitch: -0.5, speed: 35 };
  const held = new Set();
  let drag = null;
  let raf = 0, lastT = 0;
  let mvp = new Float32Array(16);

  // ------------------------------------------------------------ math

  function perspective(fovy, aspect, near, far) {
    const f = 1 / Math.tan(fovy / 2), nf = 1 / (near - far);
    return new Float32Array([f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * nf, -1, 0, 0, 2 * far * near * nf, 0]);
  }

  function lookDir(eye, f) {
    // View matrix from an eye position and a unit forward vector, world up = +Y.
    const rl = Math.hypot(f[0], f[2]) || 1;
    const r = [-f[2] / rl, 0, f[0] / rl]; // right = forward × up
    const u = [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0]];
    return new Float32Array([
      r[0], u[0], -f[0], 0,
      r[1], u[1], -f[1], 0,
      r[2], u[2], -f[2], 0,
      -(r[0] * eye[0] + r[1] * eye[1] + r[2] * eye[2]),
      -(u[0] * eye[0] + u[1] * eye[1] + u[2] * eye[2]),
      f[0] * eye[0] + f[1] * eye[1] + f[2] * eye[2], 1,
    ]);
  }

  function mul(a, b) {
    const o = new Float32Array(16);
    for (let c = 0; c < 4; c++)
      for (let r = 0; r < 4; r++)
        o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
    return o;
  }

  function forward() {
    const cp = Math.cos(cam.pitch);
    // yaw 0 looks north (-Z), yaw +90° looks east (+X).
    return [Math.sin(cam.yaw) * cp, Math.sin(cam.pitch), -Math.cos(cam.yaw) * cp];
  }

  // ------------------------------------------------------------ GL setup
  // WebGL2 draws textured blocks (BlockTex); plain WebGL1 falls back to flat colours.

  const VS2 = `#version 300 es
    in vec3 aPos; in vec3 aCol; in vec2 aUV; in float aLayer;
    uniform mat4 uMVP; uniform vec3 uCam;
    out vec3 vCol; out vec2 vUV; out float vLayer; out float vDist;
    void main() {
      gl_Position = uMVP * vec4(aPos, 1.0);
      vCol = aCol; vUV = aUV; vLayer = aLayer; vDist = distance(aPos, uCam);
    }`;
  const FS2 = `#version 300 es
    precision highp float; precision highp sampler2DArray;
    in vec3 vCol; in vec2 vUV; in float vLayer; in float vDist;
    uniform sampler2DArray uTex;
    uniform vec3 uFog; uniform float uFogNear; uniform float uFogFar; uniform float uAlpha; uniform float uCut;
    out vec4 outColor;
    void main() {
      vec3 c = vCol;
      if (vLayer > -0.5) {
        vec4 t = texture(uTex, vec3(vUV, vLayer));
        if (t.a < uCut) discard; // holes of leaves, glass, ladders…
        c *= t.rgb;
      }
      float f = clamp((vDist - uFogNear) / (uFogFar - uFogNear), 0.0, 1.0);
      outColor = vec4(mix(c, uFog, f), uAlpha);
    }`;
  const VS1 = `
    attribute vec3 aPos; attribute vec3 aCol;
    uniform mat4 uMVP; uniform vec3 uCam;
    varying vec3 vCol; varying float vDist;
    void main() { gl_Position = uMVP * vec4(aPos, 1.0); vCol = aCol; vDist = distance(aPos, uCam); }`;
  const FS1 = `
    precision mediump float;
    varying vec3 vCol; varying float vDist;
    uniform vec3 uFog; uniform float uFogNear; uniform float uFogFar; uniform float uAlpha;
    void main() {
      float f = clamp((vDist - uFogNear) / (uFogFar - uFogNear), 0.0, 1.0);
      gl_FragColor = vec4(mix(vCol, uFog, f), uAlpha);
    }`;

  let T = false; // textured (WebGL2)

  function compile(type, src) {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  }

  function setupGL() {
    gl = canvas.getContext("webgl2", { antialias: true });
    T = !!gl;
    if (!gl) gl = canvas.getContext("webgl", { antialias: true });
    if (!gl) return false;
    prog = gl.createProgram();
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, T ? VS2 : VS1));
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, T ? FS2 : FS1));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
    loc = {};
    for (const a of ["aPos", "aCol", "aUV", "aLayer"]) loc[a] = gl.getAttribLocation(prog, a);
    for (const u of ["uMVP", "uCam", "uFog", "uFogNear", "uFogFar", "uAlpha", "uCut", "uTex"]) {
      loc[u] = gl.getUniformLocation(prog, u);
    }
    if (T) BlockTex.init(gl, requestRender);
    return true;
  }

  const STRIDE = 9; // x y z, r g b, u v, texture layer (-1: plain colour)

  function upload(floats) {
    if (!floats.length) return null;
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(floats), gl.STATIC_DRAW);
    return { buf, count: floats.length / STRIDE };
  }

  function free(m) { if (m) gl.deleteBuffer(m.buf); }

  // ------------------------------------------------------------ meshes

  const ZERO4 = [[0, 0], [0, 0], [0, 0], [0, 0]];
  const ONE = [1, 1, 1];
  // Faces of a box: +Y, -Y, -Z (north), +Z (south), -X (west), +X (east); Minecraft-like shading.
  const FACE6 = [[0, 1, 0, 1.0], [0, -1, 0, 0.5], [0, 0, -1, 0.8], [0, 0, 1, 0.8], [-1, 0, 0, 0.6], [1, 0, 0, 0.6]];
  const CORNERS = [[3, 7, 6, 2], [0, 1, 5, 4], [0, 3, 2, 1], [4, 5, 6, 7], [0, 4, 7, 3], [1, 2, 6, 5]];
  const SIDE_FACE = [2, 3, 4, 5]; // FACES (terrain sides) -> FACE6 index

  // ao: optional light of each corner (ambient occlusion, as Minecraft's smooth lighting).
  // The quad is split along the brighter diagonal, so a dark corner stays in its corner.
  const SPLIT = [0, 1, 2, 0, 2, 3], SPLIT_FLIP = [1, 2, 3, 1, 3, 0];
  function quadUV(out, P, col, layer, uv, ao) {
    for (const i of ao && ao[1] + ao[3] > ao[0] + ao[2] ? SPLIT_FLIP : SPLIT) {
      const p = P[i], a = ao ? ao[i] : 1;
      out.push(p[0], p[1], p[2], col[0] * a, col[1] * a, col[2] * a, uv[i][0], uv[i][1], layer);
    }
  }

  // Light of a corner from its two side neighbours and the diagonal one (0 to 3 of them solid).
  const AO_LIGHT = [0.52, 0.68, 0.84, 1];
  const aoLight = (s1, s2, c) => AO_LIGHT[s1 && s2 ? 0 : 3 - s1 - s2 - c];
  const PU = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]];
  // Corner lights of face f of the full block (x, y, z), in CORNERS order; occ(x, y, z) says
  // whether a block is solid.
  function aoFace(f, x, y, z, occ) {
    const N = FACE6[f], ax = N[0] ? [1, 2] : N[1] ? [0, 2] : [0, 1];
    const bx = x + N[0], by = y + N[1], bz = z + N[2];
    return CORNERS[f].map((ci) => {
      const u = PU[ci], a = [0, 0, 0], b = [0, 0, 0];
      a[ax[0]] = u[ax[0]] ? 1 : -1;
      b[ax[1]] = u[ax[1]] ? 1 : -1;
      const s1 = occ(bx + a[0], by + a[1], bz + a[2]) ? 1 : 0;
      const s2 = occ(bx + b[0], by + b[1], bz + b[2]) ? 1 : 0;
      const c = occ(bx + a[0] + b[0], by + a[1] + b[1], bz + a[2] + b[2]) ? 1 : 0;
      return aoLight(s1, s2, c);
    });
  }

  function quad(out, a, b, c, d, col) { quadUV(out, [a, b, c, d], col, -1, ZERO4); }

  // Texture coordinates from world positions, so that textures line up from block to block
  // and a slab or a stair shows the matching part of the texture. A log lying along x or z
  // turns its bark the same way.
  function uvOf(f, p, axis) {
    const [x, y, z] = p;
    switch (f) {
      case 0: case 1: return axis === "x" ? [z, x] : [x, z];
      case 2: return axis === "x" ? [-y, -x] : [-x, -y];
      case 3: return axis === "x" ? [-y, x] : [x, -y];
      case 4: return axis === "z" ? [-y, z] : [z, -y];
      default: return axis === "z" ? [-y, -z] : [-z, -y];
    }
  }

  // Same, but within a pixel rectangle [u0, v0, u1, v1] of the texture (lantern model).
  function rectUV(f, p, b, r) {
    const [x, y, z] = p;
    const fx = (x - b[0]) / (b[3] - b[0]), fy = (b[4] - y) / (b[4] - b[1]), fz = (z - b[2]) / (b[5] - b[2]);
    const st = f < 2 ? [fx, fz] : f === 2 ? [1 - fx, fy] : f === 3 ? [fx, fy] : f === 4 ? [fz, fy] : [1 - fz, fy];
    return [(r[0] + st[0] * (r[2] - r[0])) / 16, (r[1] + st[1] * (r[3] - r[1])) / 16];
  }

  function emitFace(out, f, b, col, layer, axis, rect, ao) {
    const P = [[b[0], b[1], b[2]], [b[3], b[1], b[2]], [b[3], b[4], b[2]], [b[0], b[4], b[2]],
      [b[0], b[1], b[5]], [b[3], b[1], b[5]], [b[3], b[4], b[5]], [b[0], b[4], b[5]]];
    const pts = CORNERS[f].map((i) => P[i]);
    const uv = layer < 0 ? ZERO4 : pts.map((p) => (rect ? rectUV(f, p, b, rect) : uvOf(f, p, axis)));
    quadUV(out, pts, col, layer, uv, ao);
  }

  function side(out, x, z, s, face, yl, yh, col, layer = -1) {
    if (yh <= yl) return;
    const sh = FACES[face][2];
    emitFace(out, SIDE_FACE[face], [x, yl, z, x + s, yh, z + s], col.map((v) => v * sh), layer, "y");
  }

  function hexRgb(h) {
    const v = parseInt(h.slice(1), 16);
    return [((v >> 16) & 255) / 255, ((v >> 8) & 255) / 255, (v & 255) / 255];
  }

  function jitter(i, j) {
    const h = Math.sin(i * 127.1 + j * 311.7) * 43758.5453;
    return 0.95 + 0.1 * (h - Math.floor(h));
  }

  // ------------------------------------------------------------ terrain

  const SOFT_TOP = /desert|beach|badlands|ocean|river|snow|ice|frozen|peaks|stony|gravelly|mushroom/;
  // What the ground is made of: top, side of the top block, the 3 blocks under it, then deeper.
  const SURF = {
    grass: { top: "grass_block_top", side: "@grass_side", under: "dirt", tint: true },
    sand: { top: "sand", side: "sand", under: "sand", deep: "sandstone" },
    red: { top: "red_sand", side: "red_sand", under: "terracotta", deep: "terracotta" },
    snow: { top: "snow", side: "grass_block_snow", under: "dirt" },
    stone: { top: "stone", side: "stone", under: "stone" },
    gravel: { top: "gravel", side: "gravel", under: "gravel" },
    mycelium: { top: "mycelium_top", side: "mycelium_side", under: "dirt" },
    mud: { top: "mud", side: "mud", under: "mud" },
    coarse: { top: "coarse_dirt", side: "coarse_dirt", under: "dirt" },
    podzol: { top: "podzol_top", side: "podzol_side", under: "dirt" },
    andesite: { top: "andesite", side: "andesite", under: "stone" },
    sandstone: { top: "sandstone_top", side: "sandstone", under: "sandstone", deep: "sandstone" },
    badlands: { top: "red_sand", side: "red_sand", under: "terracotta", bands: true },
  };
  const GROUND_COLOR = {
    grass_block_top: "#c4c4c4", "@grass_side": "#866043", dirt: "#866043", stone: "#7d7d7d", sand: "#dbd3a0",
    sandstone: "#d8cb9b", red_sand: "#be6621", terracotta: "#985e43", gravel: "#837f7e", snow: "#f5fbfb",
    grass_block_snow: "#e4eaec", mycelium_top: "#6f6265", mycelium_side: "#7b6a64", mud: "#3c393d",
    water_still: "#cfcfcf", coarse_dirt: "#77553b", podzol_top: "#5b3f1d", podzol_side: "#7a5a3c",
    andesite: "#888889", sandstone_top: "#dfd6aa", orange_terracotta: "#a1531d", yellow_terracotta: "#ba8523",
    brown_terracotta: "#4d3324", white_terracotta: "#d1b2a1", red_terracotta: "#8f3d2e",
    light_gray_terracotta: "#876a61",
  };
  // Grass colour of the biomes (the game tints the grey grass texture with it).
  const GRASS = [[/cherry/, "#b6db61"], [/swamp/, "#6a7039"], [/mangrove/, "#8db127"], [/dark_forest/, "#507a32"],
    [/sparse_jungle/, "#64c73f"], [/jungle|bamboo/, "#59c93c"], [/birch/, "#88bb67"],
    [/snowy|frozen|^grove$|ice_spikes/, "#80b497"], [/old_growth|taiga/, "#86b783"], [/savanna|desert/, "#bfb755"],
    [/badlands/, "#90814d"], [/meadow/, "#83bb6d"], [/cherry/, "#b6db61"], [/mushroom/, "#55c93f"],
    [/windswept|stony|peaks/, "#8ab689"], [/forest|flower/, "#79c05a"], [/./, "#91bd59"]];
  const grassCache = new Map();

  function grassTint(name) {
    if (!grassCache.has(name)) grassCache.set(name, hexRgb(GRASS.find(([re]) => re.test(name))[1]));
    return grassCache.get(name);
  }

  function surfaceOf(name, wet, y) {
    if (wet) return y >= 50 ? SURF.sand : SURF.gravel;
    if (/badlands/.test(name)) return SURF.red;
    if (/desert|beach/.test(name) && !/snowy/.test(name)) return SURF.sand;
    if (/snowy|frozen|ice_spikes|jagged|^grove$/.test(name)) return SURF.snow;
    if (/stony|peaks/.test(name)) return SURF.stone;
    if (/gravelly/.test(name)) return SURF.gravel;
    if (/mushroom/.test(name)) return SURF.mycelium;
    if (/mangrove/.test(name)) return SURF.mud;
    return SURF.grass;
  }

  const tl = (name) => BlockTex.layer(name, GROUND_COLOR[name]);
  const WATER_TINT = [0.25, 0.46, 0.89];

  // Side of a column, layered from its top `top` down: surface, 3 blocks under it, then deeper.
  function layered(out, x, z, s, face, yl, yh, top, sf) {
    if (sf.bands) { // badlands: stripes of coloured terracotta, by height
      if (top - 1 >= yl) side(out, x, z, s, face, top - 1, Math.min(top, yh), ONE, tl(sf.side));
      for (let y = Math.max(yl, top - 1 - 40); y < Math.min(top - 1, yh); y++) {
        side(out, x, z, s, face, y, y + 1, ONE, tl(BANDS[((y % 10) + 10) % 10]));
      }
      if (yl < top - 41) side(out, x, z, s, face, yl, Math.min(yh, top - 41), ONE, tl("terracotta"));
      return;
    }
    for (const [a, b, name] of [[top - 1, top, sf.side], [top - 4, top - 1, sf.under], [-1e9, top - 4, sf.deep || "stone"]]) {
      const lo = Math.max(a, yl), hi = Math.min(b, yh);
      if (hi > lo) side(out, x, z, s, face, lo, hi, ONE, tl(name));
    }
  }

  // Around the point (FINE cells each way) the ground is drawn block by block: heights
  // interpolated between the 4×4 samples, ground patches, ambient occlusion. Further out,
  // one flat 4×4 top per sample, as before.
  const FINE = 28;
  // Grass-like tops that the game turns at random from block to block.
  const TURN = /^(grass_block_top|dirt|coarse_dirt|sand|red_sand|snow|gravel|mycelium_top|mud)$/;
  const BANDS = ["terracotta", "orange_terracotta", "terracotta", "yellow_terracotta", "brown_terracotta",
    "terracotta", "white_terracotta", "red_terracotta", "terracotta", "light_gray_terracotta"];

  // Smooth noise in 0..1 (patches of podzol, gravel…), from the hash rnd() further down.
  function patch(x, z, k, size) {
    const fx = x / size, fz = z / size, i = Math.floor(fx), j = Math.floor(fz), tx = fx - i, tz = fz - j;
    const sx = tx * tx * (3 - 2 * tx), sz = tz * tz * (3 - 2 * tz);
    const a = rnd(i, j, k), b = rnd(i + 1, j, k), c = rnd(i, j + 1, k), d = rnd(i + 1, j + 1, k);
    return (a * (1 - sx) + b * sx) * (1 - sz) + (c * (1 - sx) + d * sx) * sz;
  }

  // Ground of one block: the biome's surface, with patches and bare stone on steep slopes.
  function surfaceAt(name, y, x, z, drop) {
    const wet = y < SEA;
    if (!wet && /river|ocean|beach/.test(name) && y <= SEA + 1) return /frozen|snowy/.test(name) ? SURF.snow : SURF.sand;
    const sf = surfaceOf(name, wet, y);
    if (wet) return sf.top === "sand" && patch(x, z, 31, 5) > 0.72 ? SURF.gravel : sf;
    if ((sf === SURF.grass || sf === SURF.snow) && (drop >= 4 || (drop === 3 && rnd(x, z, 32) < 0.5))) {
      return /peaks|stony|windswept|jagged|frozen_peaks|meadow|grove/.test(name) || drop >= 5 ? SURF.stone : SURF.coarse;
    }
    const p = patch(x, z, 33, 6);
    if (sf === SURF.grass) {
      if (/old_growth/.test(name) && p > 0.45) return p > 0.8 ? SURF.coarse : SURF.podzol;
      if (/taiga/.test(name) && p > 0.66) return p > 0.84 ? SURF.coarse : SURF.podzol;
      if (/savanna|windswept/.test(name) && p > 0.72) return SURF.coarse;
      if (/swamp|mangrove/.test(name) && p > 0.75) return SURF.mud;
      if (/dark_forest|jungle/.test(name) && p > 0.8) return SURF.podzol;
    }
    if (sf === SURF.stone) return p > 0.7 ? SURF.andesite : p < 0.18 ? SURF.gravel : sf;
    if (sf === SURF.sand && /desert/.test(name) && p > 0.85) return SURF.sandstone;
    if (sf === SURF.red) return SURF.badlands;
    return sf;
  }

  function buildTerrain(map) {
    lastMap = map;
    const n = map.size, s = map.cell, N = n * s;
    const H = new Int16Array(n * n);
    let lo = Infinity;
    for (let k = 0; k < n * n; k++) { H[k] = Math.round(map.heights[k]); lo = Math.min(lo, H[k]); }
    // Ground levelled under the build: cells above its floor are cut down to it.
    const level = build?.render.level;
    if (level) for (const k of level.cells) if (H[k] > level.y) H[k] = level.y;
    const base = lo - 12;

    // Cells kept flat as the server saw them: the levelled ground and under the build.
    const keep = new Set(level?.cells || []);
    if (build) {
      const { origin, bounds } = build.render;
      const i0 = Math.floor((origin.x - map.x0 + bounds.x0 - 1) / s), i1 = Math.floor((origin.x - map.x0 + bounds.x1 + 1) / s);
      const j0 = Math.floor((origin.z - map.z0 + bounds.z0 - 1) / s), j1 = Math.floor((origin.z - map.z0 + bounds.z1 + 1) / s);
      for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) if (i >= 0 && j >= 0 && i < n && j < n) keep.add(j * n + i);
    }
    const mid = (n - 1) / 2;
    const fine = (i, j) => T && Math.abs(i - mid) <= FINE && Math.abs(j - mid) <= FINE;

    // Height of every block: the sample of its cell, or interpolated between cell centres.
    const F = new Int16Array(N * N);
    const at = (i, j) => H[Math.min(n - 1, Math.max(0, j)) * n + Math.min(n - 1, Math.max(0, i))];
    for (let z = 0; z < N; z++) {
      for (let x = 0; x < N; x++) {
        const i = Math.floor(x / s), j = Math.floor(z / s), k = j * n + i;
        if (!fine(i, j) || keep.has(k)) { F[z * N + x] = H[k]; continue; }
        const fx = (x + 0.5) / s - 0.5, fz = (z + 0.5) / s - 0.5;
        const i0 = Math.floor(fx), j0 = Math.floor(fz), tx = fx - i0, tz = fz - j0;
        F[z * N + x] = Math.round((at(i0, j0) * (1 - tx) + at(i0 + 1, j0) * tx) * (1 - tz)
          + (at(i0, j0 + 1) * (1 - tx) + at(i0 + 1, j0 + 1) * tx) * tz);
      }
    }
    const G = new Uint8Array(N * N); // 1 where the top is grass (for the vegetation)
    grid = { n, cell: s, H, F, G, N, base, x0: map.x0, z0: map.z0 };
    const fh = (x, z) => (x < 0 || z < 0 || x >= N || z >= N ? null : F[z * N + x]);

    // Solid blocks of the build, so that the ground darkens against its walls.
    const bsolid = new Set();
    if (build && T) {
      const r = build.render, ox = r.origin.x - map.x0, oy = r.origin.y, oz = r.origin.z - map.z0;
      r.materials.forEach((m, i) => {
        if (m.shape !== "cube" || m.alpha < 1 || m.tex?.cutout || m.tex?.translucent) return;
        const v = r.voxels[i];
        for (let k = 0; k < v.length; k += 4) if (!v[k + 3]) bsolid.add(vkey(ox + v[k], oy + v[k + 1], oz + v[k + 2]));
      });
    }
    const h = (i, j) => (i < 0 || j < 0 || i >= n || j >= n ? null : H[j * n + i]);
    const above = (x, z, y) => { const h = fh(x, z); return (h !== null && h > y) || bsolid.has(vkey(x, y, z)); };

    const land = [], water = [];
    const TOP_UV = [[0, 0], [0, 1], [1, 1], [1, 0]];
    const topFace = (x, z, y, col, layer, ao, turn) => {
      const uv = TOP_UV.map(([u, v]) => { for (let r = 0; r < turn; r++) [u, v] = [1 - v, u]; return [u, v]; });
      quadUV(land, [[x, y, z], [x, y, z + 1], [x + 1, y, z + 1], [x + 1, y, z]], col, layer, uv, ao);
    };

    for (let j = 0; j < n; j++) {
      for (let i = 0; i < n; i++) {
        const k = j * n + i, y = H[k], x = i * s, z = j * s;
        const legend = map.legend[map.biomes[k]];
        const wet = y < SEA;
        if (fine(i, j)) {
          // Block by block.
          let anyWet = false;
          for (let dz = 0; dz < s; dz++) {
            for (let dx = 0; dx < s; dx++) {
              const bx = x + dx, bz = z + dz, by = F[bz * N + bx];
              const nbs = FACES.map(([di, dj]) => fh(bx + di, bz + dj));
              const drop = Math.max(0, ...nbs.map((h) => (h === null ? 0 : by - h)));
              const sf = surfaceAt(legend.name, by, map.x0 + bx, map.z0 + bz, drop);
              if (by < SEA) anyWet = true;
              if (sf === SURF.grass) G[bz * N + bx] = 1;
              const tint = sf.tint ? grassTint(legend.name) : ONE;
              const ao = [[-1, -1], [-1, 1], [1, 1], [1, -1]].map(([ax, az]) => {
                const s1 = above(bx + ax, bz, by), s2 = above(bx, bz + az, by), c = above(bx + ax, bz + az, by);
                return aoLight(s1, s2, c);
              });
              const turn = TURN.test(sf.top) ? Math.floor(rnd(map.x0 + bx, map.z0 + bz, 34) * 4) : 0;
              topFace(bx, bz, by, tint, tl(sf.top), ao, turn);
              for (let f = 0; f < 4; f++) {
                const nb = nbs[f];
                if (nb === null) layered(land, bx, bz, 1, f, base, by, by, sf);
                else if (nb < by) layered(land, bx, bz, 1, f, nb, by, by, sf);
              }
            }
          }
          if (anyWet) emitFace(water, 0, [x, SEA - 1.1, z, x + s, SEA - 0.1, z + s], WATER_TINT, tl("water_still"), "y");
          continue;
        }
        if (T) {
          const sf = surfaceOf(legend.name, wet, y);
          if (sf === SURF.grass) for (let b = 0; b < s * s; b++) G[(z + Math.floor(b / s)) * N + x + (b % s)] = 1;
          emitFace(land, 0, [x, y - 1, z, x + s, y, z + s], sf.tint ? grassTint(legend.name) : ONE, tl(sf.top), "y");
          if (wet) emitFace(water, 0, [x, SEA - 1.1, z, x + s, SEA - 0.1, z + s], WATER_TINT, tl("water_still"), "y");
          for (let f = 0; f < 4; f++) {
            const [di, dj] = FACES[f];
            if (fine(i + di, j + dj)) {
              // Next to the block-by-block ground: one side piece per block along the edge.
              for (let t = 0; t < s; t++) {
                const bx = di ? (di > 0 ? x + s - 1 : x) : x + t, bz = dj ? (dj > 0 ? z + s - 1 : z) : z + t;
                const nb = fh(bx + di, bz + dj);
                if (nb !== null && nb < y) layered(land, bx, bz, 1, f, nb, y, y, sf);
              }
              continue;
            }
            const nb = h(i + di, j + dj);
            if (nb === null) {
              layered(land, x, z, s, f, base, y, y, sf);
              if (wet) side(water, x, z, s, f, y, SEA - 0.1, WATER_TINT, tl("water_still"));
            } else if (nb < y) layered(land, x, z, s, f, nb, y, y, sf);
          }
          continue;
        }
        const jt = jitter(i, j);
        const top = (wet ? (y >= 50 ? SAND : GRAVEL) : hexRgb(legend.color)).map((v) => Math.min(1, v * jt));
        const crust = wet || SOFT_TOP.test(legend.name) ? top : DIRT;
        quad(land, [x, y, z], [x + s, y, z], [x + s, y, z + s], [x, y, z + s], top);
        if (wet) {
          quad(water, [x, SEA - 0.1, z], [x + s, SEA - 0.1, z], [x + s, SEA - 0.1, z + s], [x, SEA - 0.1, z + s], WATER);
        }
        for (let f = 0; f < 4; f++) {
          const nb = h(i + FACES[f][0], j + FACES[f][1]);
          if (nb === null) {
            // Map edge: a cross-section down to the base, crust then stone.
            side(land, x, z, s, f, base, Math.max(base, y - 3), STONE);
            side(land, x, z, s, f, Math.max(base, y - 3), y, crust);
            if (wet) side(water, x, z, s, f, y, SEA - 0.1, WATER);
          } else if (nb < y) {
            if (y - nb <= 3) side(land, x, z, s, f, nb, y, top);
            else { side(land, x, z, s, f, nb, y - 1, STONE); side(land, x, z, s, f, y - 1, y, top); }
          }
        }
      }
    }
    free(meshes.terrain); free(meshes.water); free(meshes.flora);
    meshes.terrain = upload(land);
    meshes.water = upload(water);
    meshes.flora = upload(buildFlora(map));
  }

  // ------------------------------------------------------------ vegetation
  // Trees and grass drawn from the biome of each 4×4 cell, at stable spots (a hash of the
  // world coordinates), kept off the build and its levelled ground. Not counted anywhere:
  // it is the world as the game grows it, roughly.

  const WOOD = { // log texture, leaves texture, fallback colours (log, leaves), leaves tinted?
    oak: ["oak_log", "oak_leaves", "#6b5232", "#4c8a2a", true],
    birch: ["birch_log", "birch_leaves", "#d8d4c4", "#80a755", "#80a755"],
    spruce: ["spruce_log", "spruce_leaves", "#3a2a1a", "#619961", "#619961"],
    jungle: ["jungle_log", "jungle_leaves", "#554a1c", "#30bb0b", true],
    acacia: ["acacia_log", "acacia_leaves", "#676157", "#aea42a", true],
    dark_oak: ["dark_oak_log", "dark_oak_leaves", "#3e2912", "#3f6e1f", true],
    cherry: ["cherry_log", "cherry_leaves", "#3b2433", "#efb5d0", false],
    mangrove: ["mangrove_log", "mangrove_leaves", "#54443a", "#8db127", "#8db127"],
  };
  // Foliage colour of the biome, for the grey leaves textures (oak, jungle, acacia, dark oak).
  const FOLIAGE = [[/swamp/, "#6a7039"], [/jungle|bamboo/, "#30bb0b"], [/savanna|badlands/, "#aea42a"],
    [/dark_forest/, "#59ae30"], [/snowy|frozen|grove/, "#60a17b"], [/taiga/, "#68a464"], [/./, "#59ae30"]];
  // Per biome: trees [kind, weight], trees per 4×4 cell, grass per block, flowers per block.
  const FLORA = [
    [/cherry/, { trees: [["cherry", 1]], dens: 0.16, grass: 0.25, flowers: 0.03 }],
    [/dark_forest/, { trees: [["dark_oak", 3], ["oak", 1]], dens: 0.4, grass: 0.08 }],
    [/birch/, { trees: [["birch", 1]], dens: 0.32, grass: 0.2, flowers: 0.02 }],
    [/flower_forest/, { trees: [["oak", 2], ["birch", 1]], dens: 0.16, grass: 0.15, flowers: 0.3 }],
    [/snowy_taiga|taiga|^grove$/, { trees: [["spruce", 1]], dens: 0.32, grass: 0.08, fern: true }],
    [/sparse_jungle/, { trees: [["jungle", 1], ["oak", 1]], dens: 0.12, grass: 0.35, fern: true }],
    [/jungle|bamboo/, { trees: [["jungle", 2], ["oak", 1]], dens: 0.45, grass: 0.3, fern: true }],
    [/savanna/, { trees: [["acacia", 1]], dens: 0.05, grass: 0.35 }],
    [/mangrove/, { trees: [["mangrove", 1]], dens: 0.3, grass: 0.05 }],
    [/swamp/, { trees: [["oak", 1]], dens: 0.08, grass: 0.12 }],
    [/windswept_forest/, { trees: [["spruce", 1], ["oak", 1]], dens: 0.2, grass: 0.12 }],
    [/forest/, { trees: [["oak", 4], ["birch", 1]], dens: 0.32, grass: 0.15, flowers: 0.01 }],
    [/meadow/, { trees: [["oak", 1], ["birch", 1]], dens: 0.008, grass: 0.4, flowers: 0.12 }],
    [/sunflower|plains/, { trees: [["oak", 1]], dens: 0.02, grass: 0.35, flowers: 0.03 }],
    [/snowy_plains/, { trees: [["spruce", 1]], dens: 0.01 }],
    [/windswept/, { trees: [["spruce", 1], ["oak", 1]], dens: 0.03, grass: 0.15 }],
    [/desert/, { cactus: 0.035, dead: 0.01 }],
    [/badlands/, { dead: 0.02 }],
  ];
  const FLOWERS = ["dandelion", "poppy", "cornflower", "azure_bluet", "oxeye_daisy", "allium"];
  const FLOWER_COLOR = ["#f1d33a", "#d3382f", "#4d6fd8", "#d8e2ec", "#e8e8e0", "#b467d8"];
  const TREE_RADIUS = 175, GRASS_RADIUS = 110;

  function rnd(x, z, k) {
    let h = Math.imul(x, 374761393) ^ Math.imul(z, 668265263) ^ Math.imul(k + 1, 1442695041);
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  }

  function buildFlora(map) {
    const out = [], n = map.size, s = map.cell, { H, F, G, N } = grid;
    const kindCache = new Map();
    const floraOf = (name) => {
      if (!kindCache.has(name)) kindCache.set(name, (FLORA.find(([re]) => re.test(name)) || [null, null])[1]);
      return kindCache.get(name);
    };
    // Keep clear of the build and the ground levelled for it.
    const busy = new Set(build?.render.level?.cells || []);
    let bx0 = 1e9, bx1 = -1e9, bz0 = 1e9, bz1 = -1e9;
    if (build) {
      const { origin, bounds } = build.render;
      bx0 = origin.x - map.x0 + bounds.x0 - 3; bx1 = origin.x - map.x0 + bounds.x1 + 3;
      bz0 = origin.z - map.z0 + bounds.z0 - 3; bz1 = origin.z - map.z0 + bounds.z1 + 3;
    }
    const mid = (n * s) / 2;
    const skinOf = (top, sideName, tint, fallback) => {
      const base = T ? tint : hexRgb(fallback);
      const fb = T && tint !== ONE ? "#c4c4c4" : fallback;
      return FACE6.map(([, , , sh], f) => ({
        layer: T ? BlockTex.layer(f < 2 ? top : sideName, fb) : -1, col: base.map((c) => c * sh),
      }));
    };
    const cube = (sk, b, skipBottom) => {
      for (let f = 0; f < 6; f++) if (!(skipBottom && f === 1)) emitFace(out, f, b, sk[f].col, sk[f].layer, "y");
    };
    const skins = new Map();
    const woodSkins = (kind, biome) => {
      const key = kind + "|" + biome;
      if (!skins.has(key)) {
        const [log, leaves, logCol, leafCol, tinted] = WOOD[kind];
        const tint = tinted === true ? hexRgb(FOLIAGE.find(([re]) => re.test(biome))[1]) : tinted ? hexRgb(tinted) : ONE;
        skins.set(key, { log: skinOf(log + "_top", log, ONE, logCol), leaves: skinOf(leaves, leaves, tint, leafCol) });
      }
      return skins.get(key);
    };
    const leaves = (sk, x0, y0, z0, x1, y1, z1, skipBottom) => cube(sk, [x0, y0, z0, x1, y1, z1], skipBottom);

    function tree(kind, x, y, z, r, biome) {
      const { log, leaves: lf } = woodSkins(kind, biome);
      const h = (lo, span) => lo + Math.floor(r * span);
      if (kind === "spruce") {
        const t = h(7, 4);
        cube(log, [x, y, z, x + 1, y + t, z + 1]);
        let w = 2;
        for (let yy = y + 2; yy < y + t; yy += 2) {
          leaves(lf, x - w, yy, z - w, x + 1 + w, yy + 1, z + 1 + w, yy > y + 2);
          w = w === 2 ? 1 : yy < y + t - 3 ? 2 : 1;
        }
        leaves(lf, x, y + t, z, x + 1, y + t + 1, z + 1, true);
      } else if (kind === "jungle") {
        const t = h(9, 6);
        cube(log, [x, y, z, x + 1, y + t, z + 1]);
        leaves(lf, x - 3, y + t - 2, z - 3, x + 4, y + t, z + 4);
        leaves(lf, x - 2, y + t, z - 2, x + 3, y + t + 1, z + 3, true);
      } else if (kind === "acacia") {
        const t = h(4, 2), dx = r < 0.5 ? 1 : -1;
        cube(log, [x, y, z, x + 1, y + t, z + 1]);
        cube(log, [x + dx, y + t, z, x + dx + 1, y + t + 1, z + 1]);
        leaves(lf, x + dx - 3, y + t + 1, z - 3, x + dx + 4, y + t + 2, z + 4);
        leaves(lf, x + dx - 1, y + t + 2, z - 1, x + dx + 2, y + t + 3, z + 2, true);
      } else if (kind === "dark_oak") {
        const t = h(6, 3);
        cube(log, [x, y, z, x + 2, y + t, z + 2]);
        leaves(lf, x - 2, y + t - 1, z - 2, x + 4, y + t + 1, z + 4);
        leaves(lf, x - 1, y + t + 1, z - 1, x + 3, y + t + 2, z + 3, true);
      } else if (kind === "cherry") {
        const t = h(5, 2);
        cube(log, [x, y, z, x + 1, y + t, z + 1]);
        leaves(lf, x - 3, y + t - 1, z - 3, x + 4, y + t + 1, z + 4);
        leaves(lf, x - 2, y + t + 1, z - 2, x + 3, y + t + 2, z + 3, true);
      } else { // oak, birch, mangrove
        const t = kind === "birch" ? h(5, 3) : h(4, 3);
        cube(log, [x, y, z, x + 1, y + t, z + 1]);
        leaves(lf, x - 2, y + t - 2, z - 2, x + 3, y + t, z + 3);
        leaves(lf, x - 1, y + t, z - 1, x + 2, y + t + 1, z + 2, true);
      }
    }

    function plant(name, x, y, z, col, fallback) {
      const layer = T ? BlockTex.layer(name, T && col !== ONE ? "#c4c4c4" : fallback) : -1;
      const c = T ? col : hexRgb(fallback);
      const uv = [[0, 1], [1, 1], [1, 0], [0, 0]], y1 = y + 0.9;
      quadUV(out, [[x + 0.15, y, z + 0.15], [x + 0.85, y, z + 0.85], [x + 0.85, y1, z + 0.85], [x + 0.15, y1, z + 0.15]], c, layer, uv);
      quadUV(out, [[x + 0.85, y, z + 0.15], [x + 0.15, y, z + 0.85], [x + 0.15, y1, z + 0.85], [x + 0.85, y1, z + 0.15]], c, layer, uv);
    }

    for (let j = 0; j < n; j++) {
      for (let i = 0; i < n; i++) {
        const k = j * n + i, y = H[k];
        if (y < SEA || busy.has(k)) continue;
        const cx = i * s, cz = j * s;
        if (cx + s > bx0 && cx < bx1 && cz + s > bz0 && cz < bz1) continue;
        const d = Math.hypot(cx + s / 2 - mid, cz + s / 2 - mid);
        if (d > TREE_RADIUS) continue;
        const name = map.legend[map.biomes[k]].name;
        const fl = floraOf(name);
        if (!fl) continue;
        const wx = map.x0 + cx, wz = map.z0 + cz;
        if (fl.trees && rnd(wx, wz, 1) < fl.dens) {
          const tot = fl.trees.reduce((a, [, w]) => a + w, 0);
          let pick = rnd(wx, wz, 2) * tot, kind = fl.trees[0][0];
          for (const [kd, w] of fl.trees) { if ((pick -= w) < 0) { kind = kd; break; } }
          const ox = Math.floor(rnd(wx, wz, 3) * (s - (kind === "dark_oak" ? 1 : 0)));
          const oz = Math.floor(rnd(wx, wz, 4) * (s - (kind === "dark_oak" ? 1 : 0)));
          const ty = F[(cz + oz) * N + cx + ox];
          if (ty >= SEA) tree(kind, cx + ox, ty, cz + oz, rnd(wx, wz, 5), name);
          continue; // no grass under a tree's cell: keeps the count of quads down
        }
        if (fl.cactus && rnd(wx, wz, 6) < fl.cactus) {
          const x = cx + Math.floor(rnd(wx, wz, 7) * s), z = cz + Math.floor(rnd(wx, wz, 8) * s);
          const sk = skinOf("cactus_top", "cactus_side", ONE, "#5a8a2a");
          const yc = F[z * N + x];
          cube(sk, [x + 1 / 16, yc, z + 1 / 16, x + 15 / 16, yc + 1 + Math.floor(rnd(wx, wz, 9) * 3), z + 15 / 16]);
        }
        if (d > GRASS_RADIUS || !(fl.grass || fl.flowers || fl.dead)) continue;
        const grass = grassTint(name);
        for (let b = 0; b < s * s; b++) {
          const x = cx + (b % s), z = cz + Math.floor(b / s), r = rnd(wx + (b % s), wz + Math.floor(b / s), 11);
          const y = F[z * N + x];
          if (y < SEA || (!G[z * N + x] && !fl.dead)) continue;
          if (fl.flowers && r < fl.flowers) {
            const f = Math.floor(rnd(x, z, 12) * FLOWERS.length);
            plant(FLOWERS[f], x, y, z, ONE, FLOWER_COLOR[f]);
          } else if (fl.grass && r < (fl.flowers || 0) + fl.grass) {
            const fern = fl.fern && rnd(x, z, 13) < 0.35;
            plant(fern ? "fern" : "short_grass", x, y, z, grass, "#6aa834");
          } else if (fl.dead && r < fl.dead) {
            plant("dead_bush", x, y, z, ONE, "#8a6a3b");
          }
        }
      }
    }
    return out;
  }

  // Top of the ground (blocks below it are solid), without the water.
  function groundTop(lx, lz) {
    if (!grid) return SEA;
    const x = Math.floor(lx), z = Math.floor(lz);
    if (x < 0 || z < 0 || x >= grid.N || z >= grid.N) return grid.base;
    return grid.F[z * grid.N + x];
  }

  function groundAt(lx, lz) { return Math.max(groundTop(lx, lz), SEA); }

  function box(out, cx, cz, y0, y1, w, col) {
    const x = cx - w / 2, z = cz - w / 2;
    for (let f = 0; f < 4; f++) side(out, x, z, w, f, y0, y1, col);
    quad(out, [x, y1, z], [x + w, y1, z], [x + w, y1, z + w], [x, y1, z + w], col);
  }

  // Beacons (vertical light beams) + floating labels for the player's point,
  // the suggested spot, structures and spawn.
  let markerArgs = null;

  function buildMarkers(data, current, icons) {
    markerArgs = [data, current, icons];
    labelsBox.replaceChildren();
    markers = [];
    const out = [];
    // No beam may cross the preview: a marker on or right next to the build keeps only its label.
    const onBuild = (wx, wz) => {
      if (!build) return false;
      const { origin: o, bounds: b } = build.render;
      return wx >= o.x + b.x0 - 12 && wx <= o.x + b.x1 + 12 && wz >= o.z + b.z0 - 12 && wz <= o.z + b.z1 + 12;
    };
    const add = (wx, wz, height, w, color, text, cls, beam = true) => {
      const lx = wx - grid.x0, lz = wz - grid.z0;
      if (lx < 0 || lz < 0 || lx >= grid.n * grid.cell || lz >= grid.n * grid.cell) return;
      const g = groundAt(lx, lz);
      if (beam && !onBuild(wx, wz)) box(out, lx, lz, g, g + height, w, hexRgb(color));
      const el = document.createElement("div");
      el.className = "v3d-label " + (cls || "");
      el.textContent = text;
      labelsBox.append(el);
      markers.push({ x: lx, y: g + height + 3, z: lz, el });
    };
    for (const st of data.analysis.structures) {
      const [letter, color] = icons[st.kind] || ["?", "#999999"];
      add(st.x, st.z, 28, 1.2, color, `${letter} · ${st.label}`, "struct");
    }
    const sp = data.analysis.spawn;
    add(sp.x, sp.z, 34, 1.2, "#ffffff", "★ Spawn", "struct");
    const s = data.suggestions[current];
    if (s && build) {
      // With the preview shown, the label floats above the build instead of a beam through it.
      const b = build.render;
      add(s.site.x, s.site.z, b.origin.y + b.bounds.y1 + 6 - groundAt(s.site.x - grid.x0, s.site.z - grid.z0),
        2, "#f2c14e", `◆ ${s.name}`, "site", false);
    } else if (s) add(s.site.x, s.site.z, 60, 2, "#f2c14e", `◆ ${s.name}`, "site");
    add(data.input.x, data.input.z, 45, 1.6, "#ffffff", "Vous êtes ici", "you");
    free(meshes.beacons);
    meshes.beacons = upload(out);
  }

  // ------------------------------------------------------------ build preview

  const vkey = (x, y, z) => ((x + 1024) * 2048 + (y + 1024)) * 2048 + (z + 1024);
  const EDGE = [(b) => b[4] === 1, (b) => b[1] === 0, (b) => b[2] === 0, (b) => b[5] === 1, (b) => b[0] === 0, (b) => b[3] === 1];
  const HALVES = { 3: [0, 0, 1, 0.5], 12: [0, 0.5, 1, 1], 5: [0, 0, 0.5, 1], 10: [0.5, 0, 1, 1] };
  const QUARTER_BOX = [[1, [0, 0, 0.5, 0.5]], [2, [0.5, 0, 1, 0.5]], [4, [0, 0.5, 0.5, 1]], [8, [0.5, 0.5, 1, 1]]];

  const glowing = (m) => !!m.tex?.glow || m.shape === "lantern";

  // Look of a material: per face, a texture layer and a colour (tint × face shading).
  function skin(m, axis, only) {
    const t = m.tex;
    const glow = !!t?.glow || m.shape === "lantern";
    const base = T && t ? (t.tint ? hexRgb(t.tint) : ONE) : hexRgb(m.color);
    const fallback = t?.tint ? "#c4c4c4" : m.color;
    const ends = axis === "x" ? [4, 5] : axis === "z" ? [2, 3] : [0, 1];
    const sk = FACE6.map(([, , , sh], f) => {
      const name = only || (!t ? null : f === ends[0] ? t.top : f === ends[1] ? t.bottom : t.side);
      const k = glow ? 1.08 : sh;
      const tinted = !t?.tint_top || f === ends[0]; // grass block: only its top takes the biome colour
      const fb = tinted ? fallback : m.color;
      return { layer: T && name ? BlockTex.layer(name, fb) : -1, col: (tinted || !T ? base : ONE).map((c) => c * k) };
    });
    sk.axis = axis;
    return sk;
  }

  // A box given in block units [x0 y0 z0 x1 y1 z1] within the block at (x, y, z); faces on the
  // block's boundary are skipped when hidden(face) says a full neighbour covers them.
  function emitBox(out, sk, lb, x, y, z, hidden, ao) {
    const b = [x + lb[0], y + lb[1], z + lb[2], x + lb[3], y + lb[4], z + lb[5]];
    for (let f = 0; f < 6; f++) {
      if (hidden && EDGE[f](lb) && hidden(f)) continue;
      emitFace(out, f, b, sk[f].col, sk[f].layer, sk.axis, null, ao && ao(f));
    }
  }

  // Full block, slab (1 bottom, 2 top) or stair (32 + 16 if upside down + raised quarters).
  function emitForm(out, sk, x, y, z, form, hidden, ao) {
    if (!form) return emitBox(out, sk, [0, 0, 0, 1, 1, 1], x, y, z, hidden, ao);
    const up = form >= 32 ? form & 16 : form & 2;
    emitBox(out, sk, [0, up ? 0.5 : 0, 0, 1, up ? 1 : 0.5, 1], x, y, z, hidden);
    if (form < 32) return;
    const mask = form & 15, y0 = up ? 0 : 0.5, y1 = up ? 0.5 : 1;
    const parts = HALVES[mask] ? [HALVES[mask]] : QUARTER_BOX.filter(([bit]) => mask & bit).map(([, q]) => q);
    for (const [a, b, c, d] of parts) emitBox(out, sk, [a, y0, b, c, y1, d], x, y, z, hidden);
  }

  // Cut-away view: blocks above this height (from the build's ground) are left out, a floor
  // at a time, to see the rooms and their furniture.
  let cut = Infinity;

  // Heights at which the build can be cut open (none: nothing inside to show).
  function cutLevels() {
    return build ? (build.render.cuts || []).filter((c) => c < build.render.bounds.y1) : [];
  }

  function cutAway() {
    if (!build) return null;
    const cuts = cutLevels();
    if (!cuts.length) return null;
    const i = cut === Infinity ? 0 : cuts.indexOf(cut) + 1;
    cut = i < cuts.length ? cuts[i] : Infinity;
    buildVoxels(build.render);
    focusBuild(cut === Infinity ? 1 : 0.8);
    return cut === Infinity ? null : { floor: i, last: i === cuts.length - 1 };
  }

  function buildVoxels(render) {
    free(meshes.build);
    for (const m of meshes.buildAlpha) free(m.mesh);
    meshes.build = null; meshes.buildAlpha = [];
    if (!render || !grid) return;
    const ox = render.origin.x - grid.x0, oy = render.origin.y, oz = render.origin.z - grid.z0;
    const mats = render.materials;
    const translucent = mats.map((m) => (T ? !!m.tex?.translucent : m.alpha < 1));
    const cutout = mats.map((m) => T && !!m.tex?.cutout);
    const solid = new Set(), owner = new Map(), posts = new Set(), panes = new Set();
    mats.forEach((m, i) => {
      const v = render.voxels[i];
      const opaque = m.shape === "cube" && m.alpha >= 1 && !cutout[i] && !translucent[i];
      for (let k = 0; k < v.length; k += 4) {
        if (v[k + 1] > cut) continue; // cut away to see inside
        const key = vkey(v[k], v[k + 1], v[k + 2]);
        owner.set(key, i);
        if (opaque && !v[k + 3]) solid.add(key);
        if (m.shape === "post") posts.add(key);
        if (m.shape === "pane") panes.add(key);
      }
    });
    const occ = (vx, vy, vz) => solid.has(vkey(vx, vy, vz)) || oy + vy < groundTop(ox + vx + 0.5, oz + vz + 0.5);
    const opaqueOut = [];
    mats.forEach((m, i) => {
      const v = render.voxels[i];
      const out = translucent[i] ? [] : opaqueOut;
      const skins = new Map();
      const sk = (axis = "y", only = null) => {
        const id = axis + (only || "");
        if (!skins.has(id)) skins.set(id, skin(m, axis, only));
        return skins.get(id);
      };
      const leafy = /leaves/.test(m.tex?.side || m.key);
      const joinSame = !leafy && (translucent[i] || cutout[i] || (!T && m.alpha < 1));
      for (let k = 0; k < v.length; k += 4) {
        if (v[k + 1] > cut) continue; // cut away to see inside
        const vx = v[k], vy = v[k + 1], vz = v[k + 2], form = v[k + 3];
        const x = ox + vx, y = oy + vy, z = oz + vz;
        const nb = (dx, dy, dz) => vkey(vx + dx, vy + dy, vz + dz);
        const same = (dx, dy, dz) => owner.get(nb(dx, dy, dz)) === i;
        const hidden = (f) => {
          const n = nb(FACE6[f][0], FACE6[f][1], FACE6[f][2]);
          return solid.has(n) || (joinSame && owner.get(n) === i);
        };
        switch (m.shape) {
          case "post": {
            const s = sk();
            emitBox(out, s, [0.375, 0, 0.375, 0.625, 1, 0.625], x, y, z, hidden);
            for (const [dx, dz] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
              const n = nb(dx, 0, dz);
              if (!posts.has(n) && !solid.has(n)) continue;
              const ax = dx > 0 ? [0.625, 1] : dx < 0 ? [0, 0.375] : [0.4375, 0.5625];
              const az = dz > 0 ? [0.625, 1] : dz < 0 ? [0, 0.375] : [0.4375, 0.5625];
              emitBox(out, s, [ax[0], 0.375, az[0], ax[1], 0.5625, az[1]], x, y, z);
              emitBox(out, s, [ax[0], 0.75, az[0], ax[1], 0.9375, az[1]], x, y, z);
            }
            break;
          }
          case "pane": {
            const s = sk(), a = 7 / 16, b = 9 / 16;
            const con = [[0, -1], [0, 1], [-1, 0], [1, 0]].map(([dx, dz]) => solid.has(nb(dx, 0, dz)) || panes.has(nb(dx, 0, dz)));
            if (!con.some(Boolean)) {
              emitBox(out, s, [0, 0, a, 1, 1, b], x, y, z, hidden);
              emitBox(out, s, [a, 0, 0, b, 1, 1], x, y, z, hidden);
              break;
            }
            emitBox(out, s, [a, 0, a, b, 1, b], x, y, z, hidden);
            if (con[0]) emitBox(out, s, [a, 0, 0, b, 1, a], x, y, z, hidden);
            if (con[1]) emitBox(out, s, [a, 0, b, b, 1, 1], x, y, z, hidden);
            if (con[2]) emitBox(out, s, [0, 0, a, a, 1, b], x, y, z, hidden);
            if (con[3]) emitBox(out, s, [b, 0, a, 1, 1, b], x, y, z, hidden);
            break;
          }
          case "door": {
            const upper = same(0, -1, 0);
            const alongX = solid.has(nb(1, 0, 0)) || solid.has(nb(-1, 0, 0)) || !(solid.has(nb(0, 0, 1)) || solid.has(nb(0, 0, -1)));
            const s = sk("y", upper ? m.tex?.top : m.tex?.side);
            emitBox(out, s, alongX ? [0, 0, 6.5 / 16, 1, 1, 9.5 / 16] : [6.5 / 16, 0, 0, 9.5 / 16, 1, 1], x, y, z);
            break;
          }
          case "ladder": {
            const spots = [[0, -1, [0, 0, 0, 1, 1, 1 / 16]], [0, 1, [0, 0, 15 / 16, 1, 1, 1]],
              [-1, 0, [0, 0, 0, 1 / 16, 1, 1]], [1, 0, [15 / 16, 0, 0, 1, 1, 1]]];
            const spot = spots.find(([dx, dz]) => solid.has(nb(dx, 0, dz))) || spots[0];
            emitBox(out, sk(), spot[2], x, y, z);
            break;
          }
          case "flat": emitBox(out, sk(), [0, 0, 0, 1, 1 / 16, 1], x, y, z, hidden); break;
          case "plant": {
            if (m.tex?.bottom) emitBox(out, sk("y", m.tex.bottom), [0, 0, 0, 1, 1 / 16, 1], x, y, z, hidden);
            const names = m.tex?.plants || [m.tex?.side];
            const name = names[Math.abs(vx * 7 + vz * 13) % names.length];
            const layer = T && name ? BlockTex.layer(name, m.color) : -1;
            const col = layer >= 0 ? ONE : hexRgb(m.color);
            const uv = [[0, 1], [1, 1], [1, 0], [0, 0]], y0 = y + 1 / 16, y1 = y + 0.95;
            quadUV(out, [[x + 0.15, y0, z + 0.15], [x + 0.85, y0, z + 0.85], [x + 0.85, y1, z + 0.85], [x + 0.15, y1, z + 0.15]], col, layer, uv);
            quadUV(out, [[x + 0.85, y0, z + 0.15], [x + 0.15, y0, z + 0.85], [x + 0.15, y1, z + 0.85], [x + 0.85, y1, z + 0.15]], col, layer, uv);
            break;
          }
          case "bed": emitBox(out, sk(), [0, 3 / 16, 0, 1, 9 / 16, 1], x, y, z, hidden); break;
          case "table": {
            const s = sk();
            emitBox(out, s, [0, 14 / 16, 0, 1, 1, 1], x, y, z, hidden);
            emitBox(out, s, [6 / 16, 0, 6 / 16, 10 / 16, 14 / 16, 10 / 16], x, y, z);
            break;
          }
          case "chair": {
            if (form) { emitForm(out, sk(), x, y, z, form, hidden); break; } // oak stairs
            // Seat, and a back on the side away from the table (or against a wall).
            const s = sk();
            emitBox(out, s, [1 / 16, 0, 1 / 16, 15 / 16, 8 / 16, 15 / 16], x, y, z, hidden);
            const dirs = [[1, 0], [-1, 0], [0, 1], [0, -1]];
            const t = dirs.find(([dx, dz]) => mats[owner.get(nb(dx, 0, dz))]?.shape === "table")
              || dirs.map(([dx, dz]) => [-dx, -dz]).find(([dx, dz]) => solid.has(nb(-dx, 0, -dz))) || [0, -1];
            const bx = t[0] > 0 ? [1 / 16, 4 / 16] : t[0] < 0 ? [12 / 16, 15 / 16] : [1 / 16, 15 / 16];
            const bz = t[1] > 0 ? [1 / 16, 4 / 16] : t[1] < 0 ? [12 / 16, 15 / 16] : [1 / 16, 15 / 16];
            emitBox(out, s, [bx[0], 8 / 16, bz[0], bx[1], 1, bz[1]], x, y, z);
            break;
          }
          case "lantern": {
            const s = sk();
            const col = s[0].col, layer = s[0].layer;
            const parts = [[[5, 0, 5, 11, 7, 11], [0, 9, 6, 15], [0, 2, 6, 9]], [[6, 7, 6, 10, 9, 10], [1, 10, 5, 14], [1, 0, 5, 2]]];
            // Hanging from a ceiling: up against it.
            const hang = solid.has(nb(0, 1, 0)) && !owner.has(nb(0, -1, 0)) ? 7 / 16 : 0;
            for (const [bx, top, sideUV] of parts) {
              const b = [x + bx[0] / 16, y + hang + bx[1] / 16, z + bx[2] / 16, x + bx[3] / 16, y + hang + bx[4] / 16, z + bx[5] / 16];
              for (let f = 0; f < 6; f++) emitFace(out, f, b, col, layer, "y", f < 2 ? top : sideUV);
            }
            break;
          }
          case "liquid": emitBox(out, sk(), [0, 0, 0, 1, 0.875, 1], x, y, z, hidden); break;
          default: {
            let axis = "y";
            if (m.tex?.axis && !same(0, 1, 0) && !same(0, -1, 0)) {
              axis = same(1, 0, 0) || same(-1, 0, 0) ? "x" : same(0, 0, 1) || same(0, 0, -1) ? "z" : "y";
            }
            const shade = T && !translucent[i] && !glowing(m) ? (f) => aoFace(f, vx, vy, vz, occ) : null;
            emitForm(out, sk(axis), x, y, z, form, hidden, shade);
          }
        }
      }
      if (translucent[i] && out.length) meshes.buildAlpha.push({ mesh: upload(out), alpha: m.alpha });
    });
    meshes.build = upload(opaqueOut);
  }

  // rot 0..3 = the front faces south, west, north, east.
  const FRONT = [[0, 1], [-1, 0], [0, -1], [1, 0]];

  function setBuild(render, rot) {
    if (!gl) return;
    cut = Infinity;
    build = render ? { render, front: FRONT[(rot || 0) % 4] } : null;
    if (lastMap) buildTerrain(lastMap);
    buildVoxels(render);
    if (markerArgs) buildMarkers(...markerArgs);
    requestRender();
  }

  // Is the straight line from a to b above the terrain all the way?
  function clearView(a, b) {
    for (let t = 0.05; t < 0.95; t += 0.05) {
      const x = a[0] + (b[0] - a[0]) * t, y = a[1] + (b[1] - a[1]) * t, z = a[2] + (b[2] - a[2]) * t;
      if (groundAt(x, z) > y - 0.5) return false;
    }
    return true;
  }

  function focusBuild(scale = 1) {
    if (!build || !grid) return;
    const { origin, bounds } = build.render;
    const cx = origin.x - grid.x0 + (bounds.x0 + bounds.x1 + 1) / 2;
    const cz = origin.z - grid.z0 + (bounds.z0 + bounds.z1 + 1) / 2;
    const inside = cut !== Infinity; // cut away: look down into the rooms
    const cy = origin.y + (inside ? cut - 2 : (Math.max(0, bounds.y0) + bounds.y1) / 3); // foundations aside
    const r = Math.max(bounds.x1 - bounds.x0, bounds.z1 - bounds.z0, bounds.y1 - bounds.y0) / 2 + 4;
    const [fx, fz] = build.front;
    const dist = (r * 1.7 + 10) * scale * (inside ? 0.4 : 1);
    const target = [cx, cy, cz];
    // Three-quarter view from the front first; else from the sides or the back, higher if need be,
    // so that no hill stands between the camera and the build.
    const front = Math.atan2(fx, fz);
    let pick = null;
    for (const lift of [0, 12, 30, 60]) {
      for (const turn of [0.53, -0.53, 0, 1.3, -1.3, 2.2, -2.2, Math.PI]) {
        const a = front + turn;
        const p = [cx + Math.sin(a) * dist, 0, cz + Math.cos(a) * dist];
        p[1] = Math.max(cy + (inside ? dist * 1.6 : (r * 0.9 + 6) * scale) + lift, groundAt(p[0], p[2]) + 4);
        if (clearView(p, target)) { pick = p; break; }
        pick = pick || p;
      }
      if (pick && clearView(pick, target)) break;
    }
    [cam.x, cam.y, cam.z] = pick;
    const dx = cx - cam.x, dz = cz - cam.z;
    cam.yaw = Math.atan2(dx, -dz);
    cam.pitch = -Math.atan2(cam.y - cy, Math.hypot(dx, dz));
    requestRender();
    root.focus({ preventScroll: true });
  }

  // ------------------------------------------------------------ camera

  function resetCamera() {
    if (!home) return;
    cam.x = home.x; cam.z = home.z + 110;
    cam.y = Math.max(home.y, SEA) + 70;
    cam.yaw = 0;
    cam.pitch = -Math.atan2(cam.y - home.y, 110);
    requestRender();
  }

  function step(dt) {
    const v = { f: 0, r: 0, u: 0 };
    for (const k of held) {
      if (k === "f") v.f += 1; else if (k === "b") v.f -= 1;
      else if (k === "r") v.r += 1; else if (k === "l") v.r -= 1;
      else if (k === "u") v.u += 1; else if (k === "d") v.u -= 1;
    }
    const len = Math.hypot(v.f, v.r) || 1;
    const d = cam.speed * dt;
    // Horizontal moves follow the yaw only, like flying in creative mode.
    const fx = Math.sin(cam.yaw), fz = -Math.cos(cam.yaw);
    const rx = Math.cos(cam.yaw), rz = Math.sin(cam.yaw);
    cam.x += ((fx * v.f + rx * v.r) / len) * d;
    cam.z += ((fz * v.f + rz * v.r) / len) * d;
    cam.y += v.u * d;
    if (grid) {
      const size = grid.n * grid.cell;
      cam.x = Math.max(-200, Math.min(size + 200, cam.x));
      cam.z = Math.max(-200, Math.min(size + 200, cam.z));
      cam.y = Math.max(groundAt(cam.x, cam.z) + 2, Math.min(450, cam.y));
    }
  }

  function requestRender() {
    if (!raf) raf = requestAnimationFrame(frame);
  }

  // Movement is integrated over real time (not per frame), so the distance covered
  // only depends on how long a key is held, even when the browser throttles frames.
  function advance(now) {
    if (held.size && lastT) step(Math.min(1, (now - lastT) / 1000));
    lastT = held.size ? now : 0;
  }

  function frame() {
    raf = 0;
    advance(performance.now());
    draw();
    if (held.size) requestRender();
  }

  // ------------------------------------------------------------ drawing

  function draw() {
    if (!gl || !meshes.terrain) return;
    const w = canvas.width, h = canvas.height;
    gl.viewport(0, 0, w, h);
    gl.clearColor(SKY[0], SKY[1], SKY[2], 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    gl.useProgram(prog);

    const eye = [cam.x, cam.y, cam.z];
    mvp = mul(perspective((70 * Math.PI) / 180, w / Math.max(1, h), 0.5, 2000), lookDir(eye, forward()));
    gl.uniformMatrix4fv(loc.uMVP, false, mvp);
    gl.uniform3fv(loc.uCam, eye);
    gl.uniform3fv(loc.uFog, SKY);
    gl.uniform1f(loc.uFogNear, 260);
    gl.uniform1f(loc.uFogFar, 720);

    if (T) { BlockTex.bind(); gl.uniform1i(loc.uTex, 0); }

    const drawMesh = (m, alpha, cut) => {
      if (!m) return;
      gl.bindBuffer(gl.ARRAY_BUFFER, m.buf);
      const attr = (name, size, offset) => {
        if (loc[name] < 0) return;
        gl.enableVertexAttribArray(loc[name]);
        gl.vertexAttribPointer(loc[name], size, gl.FLOAT, false, STRIDE * 4, offset * 4);
      };
      attr("aPos", 3, 0); attr("aCol", 3, 3); attr("aUV", 2, 6); attr("aLayer", 1, 8);
      gl.uniform1f(loc.uAlpha, alpha);
      if (T) gl.uniform1f(loc.uCut, cut);
      gl.drawArrays(gl.TRIANGLES, 0, m.count);
    };
    gl.disable(gl.BLEND);
    drawMesh(meshes.terrain, 1, 0.5);
    drawMesh(meshes.flora, 1, 0.5);
    drawMesh(meshes.build, 1, 0.5);
    drawMesh(meshes.beacons, 1, 0.5);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.depthMask(false);
    drawMesh(meshes.water, 0.62, 0.02);
    for (const m of meshes.buildAlpha) drawMesh(m.mesh, m.alpha, 0.02);
    gl.depthMask(true);

    placeLabels();
    updateHud();
  }

  function placeLabels() {
    const cw = canvas.clientWidth, ch = canvas.clientHeight;
    for (const m of markers) {
      const x = mvp[0] * m.x + mvp[4] * m.y + mvp[8] * m.z + mvp[12];
      const y = mvp[1] * m.x + mvp[5] * m.y + mvp[9] * m.z + mvp[13];
      const wv = mvp[3] * m.x + mvp[7] * m.y + mvp[11] * m.z + mvp[15];
      const dist = Math.hypot(m.x - cam.x, m.y - cam.y, m.z - cam.z);
      if (wv <= 0.1 || dist > 700) { m.el.hidden = true; continue; }
      const nx = x / wv, ny = y / wv;
      if (Math.abs(nx) > 1.05 || Math.abs(ny) > 1.05) { m.el.hidden = true; continue; }
      m.el.hidden = false;
      m.el.style.transform = `translate(${(nx * 0.5 + 0.5) * cw}px, ${(0.5 - ny * 0.5) * ch}px) translate(-50%, -100%)`;
      m.el.style.opacity = String(Math.max(0.35, 1 - dist / 800));
    }
  }

  function updateHud() {
    if (!grid) return;
    const deg = ((cam.yaw * 180) / Math.PI % 360 + 360) % 360;
    const facing = DIRS[Math.floor((deg + 22.5) / 45) % 8];
    hud.textContent = `X ${Math.round(cam.x + grid.x0)} · Y ${Math.round(cam.y)} · Z ${Math.round(cam.z + grid.z0)}`
      + ` — regard ${/^[eo]/.test(facing) ? "vers l'" : "vers le "}${facing} — vitesse ${Math.round(cam.speed)} blocs/s`;
  }

  // ------------------------------------------------------------ input

  function onKey(e, down) {
    const k = MOVE_KEYS[e.code];
    if (!k || e.metaKey || e.altKey) return;
    // Ctrl means "go down", so a move key pressed with Ctrl held is still a move: blocking
    // the default also stops Ctrl+S, Ctrl+D… and page scrolling on arrows / space.
    // Shortcuts the browser reserves (Ctrl+W, Ctrl+T…) only stay ours in full screen.
    e.preventDefault();
    const now = performance.now();
    advance(now); // finish the move made with the previous set of keys
    if (down) held.add(k); else held.delete(k);
    lastT = held.size ? now : 0;
    requestRender();
  }

  function setupInput() {
    root.addEventListener("keydown", (e) => onKey(e, true));
    root.addEventListener("keyup", (e) => onKey(e, false));
    root.addEventListener("blur", () => { held.clear(); drag = null; root.classList.remove("turning"); });
    root.addEventListener("contextmenu", (e) => e.preventDefault());
    root.addEventListener("mousedown", (e) => {
      root.focus({ preventScroll: true });
      if (e.button === 2) {
        e.preventDefault();
        drag = { x: e.clientX, y: e.clientY };
        root.classList.add("turning");
      }
    });
    window.addEventListener("mousemove", (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      drag = { x: e.clientX, y: e.clientY };
      cam.yaw += dx * 0.005;
      cam.pitch = Math.max(-1.55, Math.min(1.55, cam.pitch - dy * 0.005));
      requestRender();
    });
    window.addEventListener("mouseup", (e) => {
      if (e.button === 2 && drag) { drag = null; root.classList.remove("turning"); }
    });
    root.addEventListener("wheel", (e) => {
      if (document.activeElement !== root) return; // let the page scroll until the view is focused
      e.preventDefault();
      cam.speed = Math.max(5, Math.min(300, cam.speed * (e.deltaY < 0 ? 1.2 : 1 / 1.2)));
      requestRender();
    }, { passive: false });
    new ResizeObserver(() => {
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      canvas.width = Math.max(1, Math.round(canvas.clientWidth * dpr));
      canvas.height = Math.max(1, Math.round(canvas.clientHeight * dpr));
      requestRender();
    }).observe(canvas);
  }

  // ------------------------------------------------------------ public API

  // Full screen, with the keyboard locked where the browser allows it (Chromium):
  // then even Ctrl+W reaches the view instead of closing the tab. Esc (held) leaves.
  async function toggleFullscreen() {
    if (document.fullscreenElement) return document.exitFullscreen();
    await root.requestFullscreen();
    root.focus({ preventScroll: true });
    try { await navigator.keyboard?.lock?.(); } catch { /* not supported: Esc still works */ }
  }

  function init(container) {
    root = container;
    canvas = root.querySelector("canvas");
    labelsBox = root.querySelector(".v3d-labels");
    hud = root.querySelector(".v3d-hud");
    try {
      if (!setupGL()) throw new Error("WebGL indisponible");
    } catch (err) {
      root.classList.add("no-webgl");
      hud.textContent = "La vue 3D a besoin de WebGL, indisponible dans ce navigateur.";
      console.error(err);
      return false;
    }
    setupInput();
    return true;
  }

  function setData(data, current, icons) {
    if (!gl) return;
    build = null; // the page sends the new preview once it is loaded
    buildVoxels(null);
    const newArea = !grid || grid.x0 !== data.map.x0 || grid.z0 !== data.map.z0 || home?.key !== data.input.seed_value;
    buildTerrain(data.map);
    buildMarkers(data, current, icons);
    const lx = data.input.x - grid.x0, lz = data.input.z - grid.z0;
    const next = { x: lx, z: lz, y: groundAt(lx, lz), key: data.input.seed_value };
    const moved = !home || home.x !== next.x || home.z !== next.z || newArea;
    home = next;
    if (moved) resetCamera(); else requestRender();
  }

  function setSuggestion(data, current, icons) {
    if (!gl || !grid) return;
    buildMarkers(data, current, icons);
    requestRender();
  }

  // The server found the game's own textures (or not): see app/textures.py.
  function useTextures(available) {
    if (T) BlockTex.useReal(available);
  }

  return { init, setData, setSuggestion, resetCamera, toggleFullscreen, setBuild, focusBuild, useTextures, cutAway,
    get canCut() { return cutLevels().length > 0; },
    get textured() { return T; } };
})();

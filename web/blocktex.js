"use strict";

// Block textures of the 3D view: one WebGL2 texture array, one 16×16 layer per texture.
// The real textures come from the server (/tex/<name>.png), read from the player's own copy
// of Minecraft. Until they load, or when there are none, a small generated texture of the
// block's colour stands in (planks, bricks, stone, leaves… drawn from a simple recipe).

const BlockTex = (() => {
  const SIZE = 16, LAYERS = 256, LEVELS = 5;
  let gl = null, tex = null, dirty = false, real = false;
  let onChange = () => {};
  const layers = new Map(); // name -> { index, color }
  const images = new Map(); // name -> Promise<HTMLImageElement | null>
  const cv = document.createElement("canvas");
  cv.width = cv.height = SIZE;
  const ctx = cv.getContext("2d", { willReadFrequently: true });

  // Composite textures, built from several images: [name, tint?] painted in order.
  const COMPOSITE = {
    "@grass_side": [["grass_block_side"], ["grass_block_side_overlay", "#79c05a"]],
  };

  function init(gl2, changed) {
    gl = gl2;
    onChange = changed || onChange;
    tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D_ARRAY, tex);
    gl.texStorage3D(gl.TEXTURE_2D_ARRAY, LEVELS, gl.RGBA8, SIZE, SIZE, LAYERS);
    gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_MIN_FILTER, gl.NEAREST_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_WRAP_S, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_WRAP_T, gl.REPEAT);
    const aniso = gl.getExtension("EXT_texture_filter_anisotropic");
    if (aniso) {
      gl.texParameterf(gl.TEXTURE_2D_ARRAY, aniso.TEXTURE_MAX_ANISOTROPY_EXT,
        Math.min(8, gl.getParameter(aniso.MAX_TEXTURE_MAX_ANISOTROPY_EXT)));
    }
  }

  // The server found the game's textures: load them over the generated ones.
  function useReal(available) {
    if (!gl || real === !!available) return;
    real = !!available;
    if (real) for (const [name, l] of layers) loadReal(name, l.index);
  }

  function layer(name, color) {
    if (!gl || !name) return -1;
    let l = layers.get(name);
    if (l) return l.index;
    if (layers.size >= LAYERS) return -1;
    l = { index: layers.size, color: color || "#9a9a9a" };
    layers.set(name, l);
    put(l.index, generate(name, l.color));
    if (real) loadReal(name, l.index);
    return l.index;
  }

  function put(index, imageData) {
    gl.bindTexture(gl.TEXTURE_2D_ARRAY, tex);
    gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, 0, index, SIZE, SIZE, 1, gl.RGBA, gl.UNSIGNED_BYTE, imageData);
    dirty = true;
  }

  function bind() {
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D_ARRAY, tex);
    if (dirty) { gl.generateMipmap(gl.TEXTURE_2D_ARRAY); dirty = false; }
  }

  function image(name) {
    if (!images.has(name)) {
      images.set(name, new Promise((resolve) => {
        const img = new Image();
        img.onload = () => resolve(img);
        img.onerror = () => resolve(null);
        img.src = `/tex/${name}.png`;
      }));
    }
    return images.get(name);
  }

  // First square frame of the image (animated textures are vertical strips), at 16×16.
  function draw(img, tint) {
    const tmp = document.createElement("canvas");
    tmp.width = tmp.height = SIZE;
    const c = tmp.getContext("2d", { willReadFrequently: true });
    c.imageSmoothingEnabled = false;
    c.drawImage(img, 0, 0, img.width, img.width, 0, 0, SIZE, SIZE);
    if (tint) {
      const d = c.getImageData(0, 0, SIZE, SIZE), [r, g, b] = rgb(tint);
      for (let i = 0; i < d.data.length; i += 4) {
        d.data[i] *= r; d.data[i + 1] *= g; d.data[i + 2] *= b;
      }
      c.putImageData(d, 0, 0);
    }
    return tmp;
  }

  async function loadReal(name, index) {
    const parts = COMPOSITE[name] || [[name]];
    const imgs = await Promise.all(parts.map(([n]) => image(n)));
    if (!imgs[0]) return; // missing from this version of the game: keep the generated one
    ctx.clearRect(0, 0, SIZE, SIZE);
    ctx.imageSmoothingEnabled = false;
    parts.forEach(([, tint], i) => { if (imgs[i]) ctx.drawImage(draw(imgs[i], tint), 0, 0); });
    put(index, ctx.getImageData(0, 0, SIZE, SIZE));
    onChange();
  }

  // ------------------------------------------------------------ generated textures

  function rgb(hex) {
    const v = parseInt(hex.slice(1), 16);
    return [((v >> 16) & 255) / 255, ((v >> 8) & 255) / 255, (v & 255) / 255];
  }

  function hash(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) h = Math.imul(h ^ str.charCodeAt(i), 16777619);
    return h >>> 0;
  }

  function rng(seed) {
    let s = seed || 1;
    return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 4294967296);
  }

  const RECIPES = [
    [/^@grass_side$/, "grassSide"], [/door/, "door"], [/iron_bars/, "bars"], [/ladder/, "ladder"],
    [/(^|_)rail/, "rail"], [/wheat|poppy|dandelion|cornflower|allium|daisy|bluet|short_grass|fern|dead_bush/, "plant"],
    [/glass|^ice$/, "glass"], [/leaves/, "leaves"], [/lantern|glowstone|shroomlight/, "lamp"],
    [/log_top|stem$|mushroom_block_inside/, "rings"], [/log|stem/, "bark"], [/planks|bamboo|barrel|scaffolding/, "planks"],
    [/tiles/, "tiles"], [/bricks/, "bricks"], [/cobble/, "cobble"], [/farmland/, "farmland"],
    [/wool/, "soft"], [/water|portal/, "wave"], [/sand|snow|concrete|terracotta|calcite|smooth|mud|path/, "fine"],
  ];

  function recipe(name) {
    for (const [re, r] of RECIPES) if (re.test(name)) return r;
    return "noise";
  }

  // Each recipe gives, per pixel, a brightness factor and an opacity.
  function generate(name, color) {
    const r = rng(hash(name));
    const kind = recipe(name);
    const base = kind === "grassSide" ? rgb("#866043") : rgb(color);
    const img = new ImageData(SIZE, SIZE);
    const jointAt = Array.from({ length: 4 }, () => Math.floor(r() * 16));
    const cells = Array.from({ length: 7 }, () => [r() * 16, r() * 16, 0.8 + r() * 0.35]);
    const col = Array.from({ length: 16 }, () => 0.85 + r() * 0.2);
    for (let y = 0; y < SIZE; y++) {
      for (let x = 0; x < SIZE; x++) {
        const n = r();
        let b = 0.9 + n * 0.15, a = 1, c = base;
        switch (kind) {
          case "planks":
            b = y % 4 === 3 || x === jointAt[y >> 2] ? 0.72 : 0.88 + 0.12 * col[(x + (y >> 2) * 5) % 16] * (0.9 + n * 0.1);
            break;
          case "door":
            b = x === 0 || x === 15 || y === 0 || y === 15 ? 0.7 : x % 5 === 0 ? 0.8 : 0.95 + n * 0.08;
            break;
          case "bricks": {
            const row = y >> 2, off = row % 2 ? 4 : 0;
            b = y % 4 === 3 || (x + off) % 8 === 7 ? 0.7 : 0.9 + n * 0.15;
            break;
          }
          case "tiles": b = y % 8 === 7 || x % 8 === 7 ? 0.68 : 0.88 + n * 0.12; break;
          case "cobble": {
            let d1 = 99, d2 = 99, shade = 1;
            for (const [cx, cy, s] of cells) {
              const d = Math.hypot(cx - x, cy - y);
              if (d < d1) { d2 = d1; d1 = d; shade = s; } else if (d < d2) d2 = d;
            }
            b = d2 - d1 < 1.1 ? 0.62 : shade * (0.92 + n * 0.1);
            break;
          }
          case "bark": b = col[x] * (0.85 + n * 0.12) * (x % 4 === 1 ? 0.8 : 1); break;
          case "rings": {
            const ring = Math.floor(Math.max(Math.abs(x - 7.5), Math.abs(y - 7.5)));
            b = ring >= 7 ? 0.65 : ring % 2 ? 0.88 : 1.02;
            break;
          }
          case "leaves": a = n < 0.2 ? 0 : 1; b = 0.7 + r() * 0.45; break;
          case "glass": {
            const edge = x === 0 || y === 0 || x === 15 || y === 15;
            const streak = (x + y === 10 || x + y === 11) && x > 2 && x < 9;
            a = edge ? 1 : streak ? 0.7 : 0; b = edge ? 1.15 : 1.3;
            if (name === "ice") { a = 0.75; b = 0.95 + n * 0.1; }
            break;
          }
          case "lamp": b = x % 15 === 0 || y % 15 === 0 ? 0.55 : 1.05 + n * 0.1; break;
          case "farmland": b = y % 4 === 0 ? 0.65 : 0.85 + n * 0.15; break;
          case "soft": b = 0.94 + n * 0.08; break;
          case "fine": b = 0.92 + n * 0.1; break;
          case "wave": b = 0.85 + 0.15 * Math.sin((x + y * 0.5 + n) * 0.9); break;
          case "grassSide": {
            const fringe = y < 3 || (y === 3 && n < 0.5);
            if (fringe) c = rgb("#6c9a3f");
            b = 0.85 + r() * 0.2;
            break;
          }
          case "bars": a = x % 5 === 2 || y === 1 || y === 14 ? 1 : 0; b = 1; break;
          case "ladder": a = x === 2 || x === 13 || (y % 4 === 1 && x > 2 && x < 13) ? 1 : 0; break;
          case "rail":
            a = x === 3 || x === 12 || y % 4 === 1 ? 1 : 0;
            if (x === 3 || x === 12) c = [0.6, 0.6, 0.62];
            break;
          case "plant": {
            const stem = x % 4 === 1 && y > 5, head = x % 4 === 1 && y <= 5 && y > 1 && name !== "wheat_stage7";
            a = stem || head || (name === "wheat_stage7" && x % 3 === 1) ? 1 : 0;
            c = stem ? rgb("#4f8a2b") : base;
            break;
          }
          default: b = 0.86 + n * 0.22;
        }
        const i = (y * SIZE + x) * 4;
        img.data[i] = Math.min(255, c[0] * b * 255);
        img.data[i + 1] = Math.min(255, c[1] * b * 255);
        img.data[i + 2] = Math.min(255, c[2] * b * 255);
        img.data[i + 3] = a * 255;
      }
    }
    return img;
  }

  return { init, useReal, layer, bind, get real() { return real; } };
})();

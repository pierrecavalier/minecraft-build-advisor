# Minecraft Build Advisor

Give it a **Minecraft seed** and **X/Z coordinates**: it reads the terrain (biome, height, relief,
water, nearby structures) and **suggests a build that fits**, with:

- an exact spot;
- a block palette in the style of the biome;
- a **3D preview** placed on the real terrain;
- the **list of blocks to gather**;
- build steps and tips.

You can also describe what you want (« a wizard tower by the water, gothic style ») or hit
**Surprends-moi** (surprise me). The interface is in French.

## Run

```bash
./native/build.sh          # once: downloads cubiomes and compiles native/libadvisor.so
python3 -m app.server      # then open http://127.0.0.1:8000
```

**Requirements:** `gcc`, `git`, Python 3.10+. There are no Python dependencies, except the optional
`anthropic` SDK. Set `HOST` and `PORT` to change the address the server listens on.

## Optional: ideas by Claude

Without anything installed, requests are read by **keywords** and matched to the catalog. With the
`anthropic` SDK, the server sends the request and the analysed terrain to Claude (`claude-opus-5-5`).
Claude answers with a custom build, outside the catalog, and rewrites the 3D model from your comments.
It can use any block of the game (`minecraft:<id>`) and place blocks one by one (statues,
ornaments, stained glass…), on top of the simple parts (room, roof, tower…).

```bash
python3 -m venv .venv && .venv/bin/pip install anthropic
ant auth login   # Anthropic CLI (not Apache Ant), or set ANTHROPIC_API_KEY
.venv/bin/python -m app.server
```

- Requests are billed to that account.
- Identical answers are cached while the server runs.
- If Claude is unavailable, the site falls back to keywords and says so.

## Features

- **61 builds**, from a hut to whole ensembles: fortified town, palace, cathedral, harbour town,
  dragon's lair, floating island, market street, copper clock tower…
  A **Taille** (size) selector limits the suggestions to small, medium or large builds.
- **Placement that fits the site**:
  - the build faces the water, the slope or your spot;
  - the ground is levelled under it, with foundations on land and pilings in water;
  - the bridge looks for the narrowest crossing over water or a ravine.
- **Models built the way you would build them in the game**:
  - stairs and slabs for roofs, sills, steps and corbels;
  - closed rooms come **furnished**: ladders between floors, beds, kitchen, table and chairs, rugs,
    lanterns, pews in churches.
- **3D view** in WebGL2:
  - real terrain, drawn block by block near your spot, with trees and grass by biome;
  - **Voir l'intérieur** (see inside) cuts the build floor by floor.
  - Controls: click in the view, then `WASD`/arrows to move, `Space`/`Ctrl` to go up/down,
    right-drag to turn, wheel for speed.
- **Comments**: « add a tower on the left », « one more floor », « remove the chimney »… update
  the preview and the block list, with undo.

### Minecraft textures

The 3D view uses the **game's real textures** when the server finds a copy of Minecraft Java.
Otherwise it draws simple coloured ones. It looks, in this order, in:

1. `MC_TEXTURES` (a `.jar`, a `.zip` or a folder with `assets/`);
2. `textures/` in the project (resource packs over a client `.jar`);
3. `.cache/`, where `python -m app.textures --download` fetches the official client from Mojang;
4. launcher folders: `~/.minecraft`, Prism, MultiMC, Flatpak…

The textures belong to Mojang. They are read on your machine and **never committed**: `.cache/`
and `textures/` are git-ignored.

## Layout

```
web/             single page (plain HTML/CSS/JS): form, map, build card, 3D view (view3d.js, blocktex.js)
app/server.py    HTTP server (stdlib): /api/suggest, /api/surprise, /api/idea, /api/build, /tex/<name>.png
app/world.py     cubiomes via ctypes: biomes, height, structures
app/analysis.py  terrain around the spot → tags (flat, coast, near_village…) and candidate sites
app/builds.py    the catalog: conditions, weighted preferences, sites, steps
app/suggest.py   scoring, choice of site and style
app/models.py    3D models from simple parts (room, roof, tower…) → blocks on the terrain, block count
app/palettes.py  styles and their blocks
app/edits.py     comments on a build · app/ideas.py free requests · app/claude.py optional Claude calls
app/textures.py  block faces, stair/slab variants, reading the game's textures
native/          small C layer over cubiomes + build script
```

**To add a build:**

1. Add a `Build(...)` entry in `app/builds.py`.
2. Write a `g_<id>()` model in `app/models.py` (see `KINDS`).
3. Add its items in `app/materials.py` and its keywords in `app/ideas.py`.

## Limits

- **Versions:** Java 1.18 to 1.21.4+. Biomes and structures come from
  [cubiomes](https://github.com/Cubitect/cubiomes) (MIT). Bedrock has the same biomes for a given
  seed, but not the same structures.
- **Height** is an estimate: a few blocks off, with no caves or overhangs.
- **Models** are sketches: allow some margin on the block list.
- **Structures:** rare false positives can remain (desert and jungle temples, mansions).

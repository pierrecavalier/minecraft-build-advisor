"""3D models of the builds.

A model is a short list of parts (a room, a roof, a round tower, a fence, a tree…) in
local coordinates: x towards the east, y up, z towards the south, origin on the ground at
the suggested spot, front (door side) towards +z. The voxelizer turns the parts into
blocks; realize() turns the model, set on the terrain, into blocks: rotation so that the
front faces the water / the player, foundations or pilings down to the ground, ground
levelled under the footprint, and a block count for the shopping list.
"""

from __future__ import annotations

import math
import re
import statistics

from . import palettes, textures, world
from .biomes import is_water

ROLES = ("base", "walls", "frame", "roof", "accent", "light", "deco")

# key -> (block id, French name, colour, alpha, shape, blocks per item; 0 = not to gather)
FIXED: dict[str, tuple[str, str, str, float, str, int]] = {
    "glass": ("minecraft:glass", "Verre", "#c0dce4", 0.35, "cube", 1),
    "glass_pane": ("minecraft:glass_pane", "Vitre", "#c0dce4", 0.4, "pane", 1),
    "door": ("", "Porte en bois", "#7a5a32", 1.0, "door", 2),
    "fence": ("", "Barrière en bois", "#8a6a3b", 1.0, "post", 1),
    "iron_bars": ("minecraft:iron_bars", "Barreaux de fer", "#8b8b8b", 1.0, "pane", 1),
    "ladder": ("minecraft:ladder", "Échelle", "#9a7b45", 1.0, "ladder", 1),
    "scaffolding": ("minecraft:scaffolding", "Échafaudage", "#c4a35a", 1.0, "cube", 1),
    "rail": ("minecraft:rail", "Rails", "#8a7a5a", 1.0, "flat", 1),
    "white_wool": ("minecraft:white_wool", "Laine blanche", "#e9ecec", 1.0, "cube", 1),
    "colored_wool": ("", "Laine colorée", "#c74c3c", 1.0, "cube", 1),
    "obsidian": ("minecraft:obsidian", "Obsidienne", "#1b1426", 1.0, "cube", 1),
    "hay_block": ("minecraft:hay_block", "Botte de foin", "#b5970c", 1.0, "cube", 1),
    "copper": ("minecraft:copper_block", "Bloc de cuivre", "#c06a4a", 1.0, "cube", 1),
    "barrel": ("minecraft:barrel", "Tonneau", "#8a6a3b", 1.0, "cube", 1),
    # Furniture (put in the rooms by _furnish).
    "bed": ("minecraft:red_bed", "Lit", "#a12722", 1.0, "bed", 1),
    "bed_head": ("", "Lit (tête)", "#e9ecec", 1.0, "bed", 0),
    "crafting_table": ("minecraft:crafting_table", "Établi", "#9a6a3a", 1.0, "cube", 1),
    "furnace": ("minecraft:furnace", "Fourneau", "#7a7a7a", 1.0, "cube", 1),
    "bookshelf": ("minecraft:bookshelf", "Bibliothèque", "#6b5232", 1.0, "cube", 1),
    "table": ("minecraft:oak_fence", "Table (barrière + plaque de pression)", "#a2824e", 1.0, "table", 1),
    "chair": ("minecraft:oak_stairs", "Chaise (escalier en chêne)", "#a2824e", 1.0, "chair", 1),
    "lantern": ("minecraft:lantern", "Lanterne", "#e0a040", 1.0, "lantern", 1),
    "carpet": ("minecraft:red_carpet", "Tapis rouge", "#a12722", 1.0, "flat", 1),
    "leaves_built": ("minecraft:oak_leaves", "Feuilles (à poser)", "#4c8a2a", 1.0, "cube", 1),
    # Natural or free: shown, not counted.
    "water": ("minecraft:water", "Eau", "#3f76e4", 0.6, "liquid", 0),
    "portal": ("", "Portail du Nether", "#8a3ad8", 0.7, "pane", 0),
    "crops": ("", "Cultures", "#6aa834", 1.0, "plant", 0),
    "flowers": ("", "Fleurs", "#e04c8c", 1.0, "plant", 0),
    "dirt_path": ("minecraft:dirt_path", "Chemin de terre", "#94763e", 1.0, "flat", 0),
    "log": ("", "Tronc d'arbre", "#6b5232", 1.0, "cube", 0),
    "leaves": ("", "Feuillage", "#4c8a2a", 1.0, "cube", 0),
    "leaves_pink": ("", "Feuillage de cerisier", "#efb5d0", 1.0, "cube", 0),
    "stack_log": ("", "Bûches empilées", "#7a5a32", 1.0, "cube", 0),
    "log_spruce": ("", "Tronc d'épicéa", "#3a2a1a", 1.0, "cube", 0),
    "leaves_spruce": ("", "Feuillage d'épicéa", "#3a5e3a", 1.0, "cube", 0),
    "log_jungle": ("", "Tronc d'acajou", "#554a1c", 1.0, "cube", 0),
    "leaves_jungle": ("", "Feuillage d'acajou", "#3b8a1a", 1.0, "cube", 0),
    "log_cherry": ("", "Tronc de cerisier", "#3b2433", 1.0, "cube", 0),
}
MATERIAL_KEYS = ROLES + tuple(FIXED) + ("air",)
# Any block of the game can also be used directly, by its id: "minecraft:polished_blackstone".
RAW = re.compile(r"^minecraft:[a-z0-9_]{1,60}$")


def is_material(key: str) -> bool:
    return key in MATERIAL_KEYS or bool(RAW.match(key))

KINDS = {
    "box": "pavé plein x,y,z (coin) w×h×d ; role « air » pour creuser une ouverture",
    "room": "bâtiment creux : sol en y, murs jusqu'à y+h, cadre aux angles, fenêtres, porte côté +z. "
            "style : glass, glassblock, open (piliers seuls), plain (sans fenêtres), many (plus de fenêtres), "
            "dback/dleft/dright/nodoor (porte ailleurs), hall (une seule grande salle, sans étages), "
            "empty (sans mobilier ; sinon lits, établi, tables, échelle entre étages… sont posés seuls)",
    "roof": "toit posé sur le rectangle x,z,w,d à la hauteur y (= y de la pièce + h + 1). "
            "style : gable, steep, hip, flat, crenel, dome, curved (pagode), tent, cone",
    "tower": "tour ronde centre x,z, rayon r, hauteur h. style : cone, crenel, flat, dome, lantern, none, "
             "+ striped, + hollow (anneau sans planchers : arène, gradins)",
    "pyramid": "pyramide à degrés x,z,w,d, h niveaux. style : smooth, terraces, + bands",
    "stairs": "escalier de largeur w, du point x,y,z qui monte de h marches vers -z (style south : vers +z)",
    "tree": "arbre tronc x,z, hauteur h, feuillage r. style : oak, spruce, palm, big, dead, cherry, + built (compté)",
    "field": "champ cultivé x,z,w,d (rigole d'eau au milieu). style : fence, flowers",
    "pool": "bassin x,z,w,d avec margelle",
    "path": "chemin plat x,z,w,d (role dirt_path ou rail)",
    "fence": "barrière autour du rectangle x,z,w,d, portail côté +z (style closed : sans portail)",
    "enclosure": "muraille crénelée autour de x,z,w,d, hauteur h, porte côté +z",
    "deck": "plateforme x,z,w,d à la hauteur y, garde-corps, poteaux jusqu'au sol. style : norail, noposts",
    "blades": "ailes de moulin centre x,y,z, rayon r, dans le plan vertical face à +z",
    "wheel": "roue à aubes centre x,y,z, rayon r, dans le plan vertical face à +z",
    "lights": "lampadaires autour de x,z,w,d (un seul si w et d valent 1)",
    "portal": "portail du Nether, coin x,y,z, w×h, dans le plan vertical face à +z",
    "ship": "navire flottant, poupe en x, longueur w, largeur d, axe le long de x, centre z",
    "mushroom": "champignon géant centre x,z, pied de hauteur h, chapeau de rayon r",
    "well": "puits x,z de côté w (3 ou 5). style dry : sans eau",
    "flag": "mât et drapeau en x,z, hauteur h",
    "arch": "arche / portique x,z (coin), largeur w, hauteur h, face à +z. style torii",
    "blocks": "blocs posés un par un, pour les détails et les formes libres (statue, ornement, vitrail, "
              "sculpture, mobilier…). style = liste de positions séparées par des espaces, chacune « x,y,z » "
              "relative au point x,y,z de la partie ; une coordonnée peut être une plage « a..b » "
              "(ex. 0..4,0,0 = 5 blocs alignés). Forme facultative après « : » : n, s, e, w (escalier qui "
              "monte vers ce côté), n^ … (escalier à l'envers), slab, top (dalle du haut). "
              "Ex. « 0,0,0 1..3,0,0:n 2,1,0:slab ». Une partie par matériau",
}
MAX_PARTS = 150
FIELDS = ("kind", "tag", "role", "x", "y", "z", "w", "h", "d", "r", "style")
DEFAULT_ROLE = {"roof": "roof", "deck": "accent", "pool": "accent", "path": "dirt_path", "fence": "fence",
                "lights": "light", "box": "walls", "stairs": "accent", "tower": "walls", "pyramid": "walls",
                "arch": "frame", "enclosure": "walls", "ship": "walls", "mushroom": "roof", "well": "accent"}


# Block forms, stored next to the material of a voxel. A stair is a bottom slab (a top slab
# if UPSIDE) with some quarters raised to full height: 1 north-west, 2 north-east, 4 south-west,
# 8 south-east. DECO marks a detail dropped when the block has no such variant, instead of
# becoming a full block (a window sill in terracotta, say).
FULL, SLAB, SLAB_TOP, UPSIDE, STAIR, DECO = 0, 1, 2, 16, 32, 64
QUARTERS = {1: (-1, -1), 2: (1, -1), 4: (-1, 1), 8: (1, 1)}
QBIT = {v: k for k, v in QUARTERS.items()}
HALF = {"n": 3, "s": 12, "w": 5, "e": 10}


def stair(facing: str, top: bool = False, deco: bool = False) -> int:
    """Stairs going up towards `facing` (n, s, e, w); top: upside down (a corbel, a sill)."""
    return STAIR | HALF[facing] | (UPSIDE if top else 0) | (DECO if deco else 0)


def _half(sx: int, sz: int) -> int:
    return HALF["s" if sz > 0 else "n"] if sz else HALF["e" if sx > 0 else "w"]


def _toward(dx: float, dz: float) -> int:
    """Raised quarters of a stair turned towards (-dx, -dz): its back against a centre."""
    sx, sz = (dx < 0) - (dx > 0), (dz < 0) - (dz > 0)
    if abs(dx) > abs(dz):
        return _half(sx, 0)
    if abs(dz) > abs(dx):
        return _half(0, sz)
    return QBIT[(sx or 1, sz or 1)]


def P(kind: str, tag: str, **kw) -> dict:
    return normalize({"kind": kind, "tag": tag, **kw})


def normalize(p: dict) -> dict | None:
    """Clean one part (from a generator, a keyword edit or Claude): known kind, ints, bounds."""
    kind = str(p.get("kind", "")).strip().lower()
    if kind not in KINDS:
        return None
    out = {"kind": kind, "tag": str(p.get("tag") or kind)[:40]}
    role = str(p.get("role") or "").strip().lower()
    if role and ":" not in role and RAW.match("minecraft:" + role) and role not in MATERIAL_KEYS:
        role = "minecraft:" + role
    out["role"] = role if is_material(role) else DEFAULT_ROLE.get(kind, "walls")
    for k in ("x", "y", "z", "w", "h", "d", "r"):
        try:
            v = int(round(float(p.get(k) or 0)))
        except (TypeError, ValueError):
            v = 0
        out[k] = max(-80, min(80, v)) if k in ("x", "y", "z") else max(0, min(81, v))
    out["style"] = str(p.get("style") or "").strip().lower()[:BLOCKS_MAX_TEXT if kind == "blocks" else 60]
    return out


def _tokens(p: dict) -> set[str]:
    return set(p["style"].replace(",", "+").replace(" ", "+").split("+")) - {""}


# ---------------------------------------------------------------- voxelizer

class Vox:
    def __init__(self):
        self.v: dict[tuple[int, int, int], str] = {}
        self.f: dict[tuple[int, int, int], int] = {}  # forms other than full blocks
        self.floating: set[tuple[int, int, int]] = set()
        self.floating_part = False
        self.log: list | None = None
        self.decks: list[tuple[int, int, int, int, int]] = []  # (x0, z0, x1, z1, y) of every deck

    def put(self, x, y, z, key, form=FULL):
        pos = (x, y, z)
        if key == "air":
            self.v.pop(pos, None)
            self.f.pop(pos, None)
            self.floating.discard(pos)
            return
        self.v[pos] = key
        if form:
            self.f[pos] = form
        else:
            self.f.pop(pos, None)
        if self.log is not None:
            self.log.append(pos)
        if self.floating_part:
            self.floating.add(pos)
        else:
            self.floating.discard(pos)

    def deco(self, x, y, z, key, form):
        """A detail (sill, step, corbel…): only where nothing is built yet."""
        if (x, y, z) not in self.v:
            self.put(x, y, z, key, form | DECO)

    def box(self, x, y, z, w, h, d, key, form=FULL):
        for yy in range(y, y + h):
            for zz in range(z, z + d):
                for xx in range(x, x + w):
                    self.put(xx, yy, zz, key, form)

    def start(self):
        prev, self.log = self.log, []
        return prev

    def stop(self, prev) -> set:
        cells = set(self.log)
        self.log = prev
        if prev is not None:
            prev.extend(cells)
        return cells


def _stairify(vx: Vox, occ: set, key: str, cx: float, cz: float, axes: str = "xz"):
    """Stepped shapes (roofs, cones, domes, pyramids) get stairs on their exposed steps, going up
    towards the centre (cx, cz), with corner stairs on the corners. occ = cells of the shape."""
    for (x, y, z) in occ:
        if vx.v.get((x, y, z)) != key or (x, y + 1, z) in occ:
            continue
        sx = ((cx - x >= 0.5) - (cx - x <= -0.5)) if "x" in axes else 0
        sz = ((cz - z >= 0.5) - (cz - z <= -0.5)) if "z" in axes else 0
        ux = bool(sx) and (x + sx, y + 1, z) in occ
        uz = bool(sz) and (x, y + 1, z + sz) in occ
        if ux and uz:
            mask = 15 & ~QBIT[(-sx, -sz)]  # inner corner
        elif ux or uz:
            mask = _half(sx if ux else 0, sz if uz else 0)
        elif sx and sz and (x + sx, y + 1, z + sz) in occ:
            mask = QBIT[(sx, sz)]  # outer corner
        else:
            # top of the shape: its rim slopes up towards the inside
            lx = bool(sx) and (x + sx, y, z) in occ and (x - sx, y, z) not in occ
            lz = bool(sz) and (x, y, z + sz) in occ and (x, y, z - sz) not in occ
            if lx and lz:
                mask = QBIT[(sx, sz)]
            elif lx or lz:
                mask = _half(sx if lx else 0, sz if lz else 0)
            else:
                continue
        vx.f[(x, y, z)] = STAIR | mask


def _ring(x0, z0, x1, z1):
    for x in range(x0, x1 + 1):
        yield x, z0
        if z1 != z0:
            yield x, z1
    for z in range(z0 + 1, z1):
        yield x0, z
        if x1 != x0:
            yield x1, z


def _disc(r: float):
    ri = int(math.ceil(r))
    for dz in range(-ri, ri + 1):
        for dx in range(-ri, ri + 1):
            if dx * dx + dz * dz <= r * r:
                yield dx, dz


def _room(vx: Vox, p):
    x0, y0, z0 = p["x"], p["y"], p["z"]
    w, h, d = max(3, p["w"]), max(2, p["h"]), max(3, p["d"])
    x1, z1 = x0 + w - 1, z0 + d - 1
    st = _tokens(p)
    wall = "glass" if "glassblock" in st else "glass_pane" if "glass" in st else p["role"]
    inner = "frame" if wall.startswith("glass") else "walls"
    glassy = wall.startswith("glass")
    vx.box(x0, y0, z0, w, 1, d, "base" if y0 <= 0 else inner)
    opn = "open" in st
    plinth = y0 <= 0 and not glassy and not opn and h >= 4  # a course of foundation stone
    for yy in range(y0 + 1, y0 + h + 1):
        for i, (x, z) in enumerate(_ring(x0, z0, x1, z1)):
            corner = x in (x0, x1) and z in (z0, z1)
            if corner or (yy == y0 + h and not opn):
                vx.put(x, yy, z, "frame")
            elif opn:
                if (x - x0) % 4 == 0 and z in (z0, z1) or (z - z0) % 4 == 0 and x in (x0, x1):
                    vx.put(x, yy, z, "frame")
            else:
                vx.put(x, yy, z, "base" if plinth and yy == y0 + 1 else wall)
    if opn:
        return
    for fy in ([] if "hall" in st else range(y0 + 4, y0 + h - 1, 4)):  # upper floors, beam around each
        vx.box(x0 + 1, fy, z0 + 1, w - 2, 1, d - 2, inner)
        if not glassy:
            for x, z in _ring(x0, z0, x1, z1):
                vx.put(x, fy, z, "frame")
    side = "back" if "dback" in st else "left" if "dleft" in st else "right" if "dright" in st else \
        None if "nodoor" in st else "front"
    door = {"front": (x0 + w // 2, z1), "back": (x0 + w // 2, z0),
            "left": (x0, z0 + d // 2), "right": (x1, z0 + d // 2)}.get(side)
    if not wall.startswith("glass") and "plain" not in st:
        step = 2 if "many" in st else 3
        for sb in range(y0, y0 + h - 2, 4):
            rows = [sb + 2] + ([sb + 3] if sb + 3 < y0 + h else [])
            spots = [(x, z) for x in range(x0 + 2, x1 - 1, step) for z in (z0, z1)]
            spots += [(x, z) for z in range(z0 + 2, z1 - 1, step) for x in (x0, x1)]
            for x, z in spots:
                if door and sb == y0 and abs(x - door[0]) + abs(z - door[1]) <= 1:
                    continue
                for yy in rows:
                    vx.put(x, yy, z, "glass_pane")
                ox, oz, back = (0, -1, "s") if z == z0 else (0, 1, "n") if z == z1 else \
                    (-1, 0, "e") if x == x0 else (1, 0, "w")
                vx.deco(x + ox, rows[0] - 1, z + oz, "base", stair(back, top=True))  # sill
    floors = [y0] + ([] if "hall" in st else list(range(y0 + 4, y0 + h - 1, 4)))
    if "empty" not in st and not glassy and w >= 5 and d >= 5 and h >= 3:
        inside = None
        if door:
            dx, dz = door
            inside = (dx + (1 if dx == x0 else -1 if dx == x1 else 0), dz + (1 if dz == z0 else -1 if dz == z1 else 0))
        worship = any(wd in p["tag"].lower() for wd in WORSHIP)
        _furnish(vx, x0, z0, x1, z1, floors, y0 + h + 1, inside, "hall" in st, worship and side)
    if door:
        dx, dz = door
        vx.put(dx, y0 + 1, dz, "door")
        vx.put(dx, y0 + 2, dz, "door")
        ox, oz, inward = {"front": (0, 1, "n"), "back": (0, -1, "s"), "left": (-1, 0, "e"), "right": (1, 0, "w")}[side]
        if y0 <= 0:
            vx.deco(dx + ox, y0, dz + oz, "base", stair(inward))  # doorstep
        if h >= 4:
            for t in (-1, 0, 1):  # awning
                vx.deco(dx + (t if oz else ox), y0 + 3, dz + (oz if oz else t), "roof", SLAB)


WORSHIP = ("église", "chapelle", "nef", "cathédrale", "temple", "sanctuaire", "abbatiale")


def _pews(vx: Vox, ix0, iz0, ix1, iz1, y, door_side, free):
    """Rows of benches facing the altar (at the end opposite the door), an aisle in the middle."""
    back = {"front": "s", "back": "n", "left": "w", "right": "e"}[door_side]
    along_z = back in "ns"
    sgn = 1 if back in "se" else -1
    lo, hi = (iz0, iz1) if along_z else (ix0, ix1)
    a0, a1 = (ix0, ix1) if along_z else (iz0, iz1)
    mid = (a0 + a1) / 2
    altar = hi if sgn < 0 else lo
    # altar and candles
    for t in range(int(mid) - 1, int(mid + 0.5) + 2):
        pos = (t, y, altar) if along_z else (altar, y, t)
        if free(*pos):
            vx.put(*pos, "table")
    for t in (int(mid) - 1, int(mid + 0.5) + 1):
        pos = (t, y + 1, altar) if along_z else (altar, y + 1, t)
        if free(*pos):
            vx.put(*pos, "lantern")
    rows = range(altar + sgn * 3, (hi if sgn > 0 else lo) - sgn, sgn * 2)
    for r in rows:
        for t in range(a0, a1 + 1):
            if abs(t - mid) < 1:
                continue  # aisle
            pos = (t, y, r) if along_z else (r, y, t)
            if free(*pos):
                vx.put(*pos, "chair", stair(back))


def _furnish(vx: Vox, x0, z0, x1, z1, floors, roof_y, door_in, hall, worship=None):
    """Furniture of a closed room: a ladder up through the floors, beds, workbench, furnace,
    barrels and bookshelves along the walls, a table with chairs, a rug and lanterns in the
    middle. Only in empty cells: what the other parts built stays."""
    free = lambda x, y, z: (x, y, z) not in vx.v
    ix0, iz0, ix1, iz1 = x0 + 1, z0 + 1, x1 - 1, z1 - 1
    iw, idp = ix1 - ix0 + 1, iz1 - iz0 + 1
    cx, cz = (ix0 + ix1) // 2, (iz0 + iz1) // 2
    ladder = (ix0, iz0) if len(floors) > 1 else None
    if ladder:
        for y in range(floors[0] + 1, floors[-1] + 1):
            vx.put(ladder[0], y, ladder[1], "ladder")
    ring = []  # cells along the walls, clockwise, with the direction of their wall
    for x in range(ix0, ix1 + 1):
        ring.append((x, iz0, 0, -1))
    for z in range(iz0 + 1, iz1 + 1):
        ring.append((ix1, z, 1, 0))
    for x in range(ix1 - 1, ix0 - 1, -1):
        ring.append((x, iz1, 0, 1))
    for z in range(iz1 - 1, iz0, -1):
        ring.append((ix0, z, -1, 0))
    tops = floors[1:] + [roof_y]
    for n, (fl, top) in enumerate(zip(floors, tops)):
        y = fl + 1
        if top - fl < 3:
            continue
        busy = set()
        if ladder:
            busy |= {(ladder[0] + a, ladder[1] + b) for a in (0, 1) for b in (0, 1)}
        if n == 0 and door_in:
            busy |= {(door_in[0] + a, door_in[1] + b) for a in (-1, 0, 1) for b in (-1, 0, 1)}
        ok = lambda x, z: (x, z) not in busy and free(x, y, z)
        if worship and n == 0:
            _pews(vx, ix0, iz0, ix1, iz1, y, worship, lambda x, yy, z: (x, z) not in busy and free(x, yy, z))
            for x, z, nx, nz in ring[::6]:
                if top - fl >= 5 and free(x, top - 1, z) and not free(x, top, z):
                    vx.put(x, top - 1, z, "lantern")
            continue
        banquet = hall and iw * idp >= 60
        if banquet:
            items = ["bookshelf", "barrel"] * 6
        elif len(floors) == 1:
            items = ["bed", "crafting_table", "furnace", "barrel", "bookshelf", "barrel", "bookshelf"]
        elif n == 0:
            items = ["crafting_table", "furnace", "barrel", "bookshelf", "barrel", "bookshelf"]
        else:
            items = ["bed", "bookshelf", "bed", "barrel", "bookshelf"]
        stride = 3 if banquet else 2
        k = 0
        for i in range(0, len(ring), stride):
            if k >= len(items):
                break
            x, z, nx, nz = ring[i]
            item = items[k]
            if not ok(x, z):
                continue
            if item == "bed":
                fx, fz = x - nx, z - nz  # head against the wall, foot towards the room
                if not ok(fx, fz) or (fx, fz) == (cx, cz):
                    k += 1
                    continue
                vx.put(x, y, z, "bed_head")
                vx.put(fx, y, fz, "bed")
                busy |= {(fx, fz)}
            elif item == "bookshelf":
                vx.put(x, y, z, "bookshelf")
                if top - fl >= 4 and vx.v.get((x + nx, y + 1, z + nz)) != "glass_pane" and free(x, y + 1, z):
                    vx.put(x, y + 1, z, "bookshelf")
            else:
                vx.put(x, y, z, item)
            busy.add((x, z))
            k += 1
        # The middle: a table with chairs, a rug around it, a lantern.
        if banquet:
            along_x = iw >= idp
            span = range(ix0 + 2, ix1 - 1) if along_x else range(iz0 + 2, iz1 - 1)
            for t in span:
                tx, tz = (t, cz) if along_x else (cx, t)
                if not ok(tx, tz):
                    continue
                vx.put(tx, y, tz, "table")
                for sx, sz, bk in ((0, 1, "s"), (0, -1, "n")) if along_x else ((1, 0, "e"), (-1, 0, "w")):
                    if ok(tx + sx, tz + sz):
                        vx.put(tx + sx, y, tz + sz, "chair", stair(bk))
                if (t - span.start) % 4 == 1 and free(tx, top - 1, tz) and not free(tx, top, tz) and top - fl >= 4:
                    vx.put(tx, top - 1, tz, "lantern")
            continue
        table = iw >= 5 and idp >= 5 and n == 0 and ok(cx, cz)
        if table:
            vx.put(cx, y, cz, "table")
            for sx, sz, bk in ((1, 0, "e"), (-1, 0, "w"), (0, 1, "s"), (0, -1, "n")):
                if ok(cx + sx, cz + sz):
                    vx.put(cx + sx, y, cz + sz, "chair", stair(bk))
            if free(cx, y + 1, cz):
                vx.put(cx, y + 1, cz, "lantern")
        if iw >= 5 and idp >= 5:
            for x in range(max(ix0 + 1, cx - 2), min(ix1 - 1, cx + 2) + 1):
                for z in range(max(iz0 + 1, cz - 1), min(iz1 - 1, cz + 1) + 1):
                    if ok(x, z):
                        vx.put(x, y, z, "carpet")
        if not table and top - fl >= 4 and free(cx, top - 1, cz) and not free(cx, top, cz):
            vx.put(cx, top - 1, cz, "lantern")


def _cone(vx: Vox, cx, cz, R, yb, H, key):
    H = max(2, H)
    prev = vx.start()
    _cone_layers(vx, cx, cz, R, yb, H, key)
    _stairify(vx, vx.stop(prev), key, cx, cz)


def _cone_layers(vx: Vox, cx, cz, R, yb, H, key):
    for k in range(H):
        rk = R * (1 - k / H)
        if rk < 0.5:
            vx.put(cx, yb + k, cz, key)
            break
        hole = rk - 1.3  # hollow inside, solid near the tip
        for dx, dz in _disc(rk):
            if hole <= 0 or dx * dx + dz * dz > hole * hole:
                vx.put(cx + dx, yb + k, cz + dz, key)
    vx.put(cx, yb + H, cz, key)


def _dome(vx: Vox, x0, z0, w, d, yb, key, ry=None):
    rx, rz = w / 2, d / 2
    ry = ry or max(2.0, min(rx, rz))
    cx, cz = x0 + (w - 1) / 2, z0 + (d - 1) / 2

    def inside(x, y, z):
        return ((x - cx) / (rx + 0.01)) ** 2 + ((y - yb + 0.5) / ry) ** 2 + ((z - cz) / (rz + 0.01)) ** 2 <= 1

    prev = vx.start()
    for y in range(yb, yb + int(math.ceil(ry)) + 1):
        for z in range(z0, z0 + d):
            for x in range(x0, x0 + w):
                if inside(x, y, z) and not all(inside(x + a, y + b, z + c) for a, b, c in
                                               ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))):
                    vx.put(x, y, z, key)
    _stairify(vx, vx.stop(prev), key, cx, cz)


def _roof(vx: Vox, p):
    x0, yb, z0, w, d = p["x"], p["y"], p["z"], max(1, p["w"]), max(1, p["d"])
    st = _tokens(p) or {"gable"}
    key = p["role"]
    if "tent" in st and p["role"] == "roof":
        key = "colored_wool"
    if "flat" in st or "crenel" in st:
        vx.box(x0, yb, z0, w, 1, d, key)
        if "crenel" in st:
            for x, z in _ring(x0, z0, x0 + w - 1, z0 + d - 1):
                if (x + z) % 2 == 0:
                    vx.put(x, yb + 1, z, "walls" if p["role"] == "roof" else key)
        elif w >= 5 and d >= 5:
            for x, z in _ring(x0, z0, x0 + w - 1, z0 + d - 1):  # low parapet
                vx.deco(x, yb + 1, z, key, SLAB)
        return
    if "dome" in st:
        _dome(vx, x0, z0, w, d, yb, key, ry=p["h"] or None)
        return
    if "cone" in st:
        R = max(w, d) / 2 + 0.5
        _cone(vx, x0 + w // 2, z0 + d // 2, R, yb, p["h"] or int(R * 1.6) + 2, key)
        return
    o = 0 if "tent" in st else 2 if "curved" in st else 1
    X0, X1, Z0, Z1 = x0 - o, x0 + w - 1 + o, z0 - o, z0 + d - 1 + o
    if "hip" in st or "curved" in st:
        layers = 3 if "curved" in st else 99
        k = 0
        prev = vx.start()
        while X0 + k <= X1 - k and Z0 + k <= Z1 - k:
            last = k == layers - 1 or X0 + k + 1 > X1 - k - 1 or Z0 + k + 1 > Z1 - k - 1
            if last:
                vx.box(X0 + k, yb + k, Z0 + k, X1 - X0 - 2 * k + 1, 1, Z1 - Z0 - 2 * k + 1, key)
                break
            for x, z in _ring(X0 + k, Z0 + k, X1 - k, Z1 - k):
                vx.put(x, yb + k, z, key)
            k += 1
        occ = vx.stop(prev)
        cx, cz = (X0 + X1) / 2, (Z0 + Z1) / 2
        _stairify(vx, occ, key, cx, cz)
        if "curved" in st:
            for y in range(yb, yb + o):  # a frieze closes the wall up to where the roof meets it
                for x, z in _ring(x0, z0, x0 + w - 1, z0 + d - 1):
                    if (x, y, z) not in vx.v:
                        vx.put(x, y, z, "frame")
            for (x, y, z) in occ:  # flat eaves, then upturned corners
                if y == yb and vx.v.get((x, y, z)) == key:
                    vx.f[(x, y, z)] = SLAB
            for x, z in ((X0, Z0), (X0, Z1), (X1, Z0), (X1, Z1)):
                vx.put(x, yb, z, "accent")
                vx.put(x, yb + 1, z, "accent", STAIR | DECO | QBIT[(1 if x > cx else -1, 1 if z > cz else -1)])
        return
    # gable / steep / tent: ridge along the longer side unless told otherwise
    along_x = "x" in st or ("z" not in st and w >= d)
    s = 2 if "steep" in st else 1
    lo, hi = (Z0, Z1) if along_x else (X0, X1)
    a0, a1 = (X0, X1) if along_x else (Z0, Z1)
    ends = (x0, x0 + w - 1) if along_x else (z0, z0 + d - 1)
    k = 0
    prev = vx.start()
    while lo + k <= hi - k:
        for rep in range(s):
            yy = yb + k * s + rep
            for a in range(a0, a1 + 1):
                for b in (lo + k, hi - k):
                    vx.put(a, yy, b, key) if along_x else vx.put(b, yy, a, key)
            if "tent" not in st:
                for b in range(lo + k + 1, hi - k):
                    for e in ends:
                        vx.put(e, yy, b, "walls") if along_x else vx.put(b, yy, e, "walls")
        k += 1
    occ = vx.stop(prev)
    if "tent" in st:
        return
    mid = (lo + hi) / 2
    _stairify(vx, occ, key, 0 if along_x else mid, mid if along_x else 0, axes="z" if along_x else "x")
    K = (hi - lo) // 2
    if (hi - lo) % 2 == 0:  # odd span: a ridge of slabs
        for a in range(a0, a1 + 1):
            pos = (a, yb + K * s + s - 1, lo + K) if along_x else (lo + K, yb + K * s + s - 1, a)
            if vx.v.get(pos) == key:
                vx.f[pos] = SLAB
    if o:  # corbels under the eaves, along the walls
        for a in range(ends[0], ends[1] + 1):
            for b, back in ((lo, "s" if along_x else "e"), (hi, "n" if along_x else "w")):
                vx.deco(*((a, yb - 1, b) if along_x else (b, yb - 1, a)), key, stair(back, top=True))
    if K >= 3:  # a small window in each gable
        for e in ends:
            pos = (e, yb + s, (lo + hi) // 2) if along_x else ((lo + hi) // 2, yb + s, e)
            if vx.v.get(pos) == "walls":
                vx.put(*pos, "glass_pane")


def _tower(vx: Vox, p):
    cx, cz, y0 = p["x"], p["z"], p["y"]
    r, h = max(2, p["r"] or 3), max(3, p["h"] or 10)
    st = _tokens(p)
    outer, inner = (r + 0.5) ** 2, (r - 0.5) ** 2
    cells = [(dx, dz) for dx, dz in _disc(r + 0.5)]
    hollow = "hollow" in st
    for dx, dz in cells:
        if not hollow or dx * dx + dz * dz > inner:
            vx.put(cx + dx, y0, cz + dz, "base" if y0 <= 0 else "walls")
    for yy in range(y0 + 1, y0 + h + 1):
        key = "accent" if "striped" in st and ((yy - y0) // 3) % 2 == 1 else p["role"]
        for dx, dz in cells:
            if dx * dx + dz * dz > inner:
                vx.put(cx + dx, yy, cz + dz, key)
    for fy in ([] if hollow else range(y0 + 5, y0 + h - 1, 5)):
        for dx, dz in cells:
            if dx * dx + dz * dz <= inner:
                vx.put(cx + dx, fy, cz + dz, "walls")
    if "plain" not in st:
        for sb in range(y0, y0 + h - 2, 5):
            for dx, dz in ((r, 0), (-r, 0), (0, -r), (0, r)):
                if sb == y0 and (dx, dz) == (0, r):
                    continue
                for yy in (sb + 2, sb + 3):
                    vx.put(cx + dx, yy, cz + dz, "glass_pane")
    if "nodoor" not in st:
        vx.put(cx, y0 + 1, cz + r, "door")
        vx.put(cx, y0 + 2, cz + r, "door")
    yt = y0 + h + 1
    if "crenel" in st:
        # walkway overhanging the wall on corbels, battlements around it
        for dx, dz in _disc(r + 1.5):
            d2 = dx * dx + dz * dz
            vx.put(cx + dx, y0 + h, cz + dz, "walls" if d2 <= inner else p["role"])
            if d2 > outer:
                vx.deco(cx + dx, y0 + h - 1, cz + dz, p["role"], STAIR | UPSIDE | _toward(dx, dz))
                if (dx + dz) % 2 == 0:
                    vx.put(cx + dx, yt, cz + dz, p["role"])
    elif "flat" in st:
        for dx, dz in cells:
            vx.put(cx + dx, y0 + h, cz + dz, "walls" if dx * dx + dz * dz <= inner else p["role"])
    elif "dome" in st:
        _dome(vx, cx - r, cz - r, 2 * r + 1, 2 * r + 1, yt, "roof")
    elif "lantern" in st:
        for dx, dz in _disc(r + 1.5):
            vx.put(cx + dx, y0 + h, cz + dz, "accent")
        lr = max(1, r - 1)
        for yy in range(yt, yt + 3):
            for dx, dz in _disc(lr + 0.5):
                if dx * dx + dz * dz > (lr - 0.5) ** 2:
                    vx.put(cx + dx, yy, cz + dz, "glass")
        vx.put(cx, yt, cz, "light")
        _cone(vx, cx, cz, lr + 1.5, yt + 3, lr + 2, "roof")
    elif "none" not in st:
        _cone(vx, cx, cz, r + 1.5, yt, 2 * r + 3, "roof")


def _pyramid(vx: Vox, p):
    x0, y0, z0, w, d = p["x"], p["y"], p["z"], max(3, p["w"]), max(3, p["d"])
    h = max(2, p["h"] or min(w, d) // 2)
    st = _tokens(p)
    terraces = "terraces" in st

    def inset(k):
        return (k // 4) * 3 if terraces else k

    prev = vx.start()
    for k in range(h):
        a, b = inset(k), inset(k + 1)
        X0, X1, Z0, Z1 = x0 + a, x0 + w - 1 - a, z0 + a, z0 + d - 1 - a
        if X0 > X1 or Z0 > Z1:
            break
        nX0, nX1, nZ0, nZ1 = x0 + b, x0 + w - 1 - b, z0 + b, z0 + d - 1 - b
        top = k == h - 1 or nX0 > nX1 or nZ0 > nZ1
        key = "accent" if "bands" in st and k % 6 == 5 else p["role"]
        for z in range(Z0, Z1 + 1):
            for x in range(X0, X1 + 1):
                edge = x in (X0, X1) or z in (Z0, Z1)
                covered = nX0 <= x <= nX1 and nZ0 <= z <= nZ1
                if top or edge or not covered:
                    vx.put(x, y0 + k, z, key)
        if top:
            break
    occ = vx.stop(prev)
    if not terraces:
        _stairify(vx, occ, p["role"], x0 + (w - 1) / 2, z0 + (d - 1) / 2)


def _stairs(vx: Vox, p):
    w = max(1, p["w"])
    south = "south" in _tokens(p)  # climbs towards +z instead of -z
    for k in range(max(1, p["h"])):
        z = p["z"] + k if south else p["z"] - k
        if k:
            vx.box(p["x"], p["y"], z, w, k, 1, p["role"])  # filled underneath
        vx.box(p["x"], p["y"] + k, z, w, 1, 1, p["role"], stair("s" if south else "n"))


def _tree(vx: Vox, p):
    x, y, z = p["x"], p["y"], p["z"]
    h, r = max(3, p["h"] or 6), max(1, p["r"] or 3)
    st = _tokens(p)
    built = "built" in st
    kind = "spruce" if "spruce" in st else "jungle" if "palm" in st else "cherry" if "cherry" in st else ""
    trunk = "frame" if built else {"spruce": "log_spruce", "jungle": "log_jungle", "cherry": "log_cherry"}.get(kind, "log")
    leaves = "leaves_built" if built else {"spruce": "leaves_spruce", "jungle": "leaves_jungle",
                                           "cherry": "leaves_pink"}.get(kind, "leaves")
    big = "big" in st
    t = 2 if big else 1
    if "palm" in st:
        for k in range(h):
            vx.put(x + (1 if k > h * 0.6 else 0), y + k, z, trunk)
        tx = x + 1
        vx.put(tx, y + h, z, leaves)
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for k in range(1, r + 1):
                vx.put(tx + dx * k, y + h - (1 if k == r else 0), z + dz * k, leaves)
        return
    if "spruce" in st:
        for k in range(h):
            vx.put(x, y + k, z, trunk)
        for k in range(2, h + 2):
            rk = r * (h + 1 - k) / (h - 1) + (0.6 if k % 2 else 0)
            for dx, dz in _disc(max(0.6, rk)):
                if (dx, dz) != (0, 0) or k >= h:
                    vx.put(x + dx, y + k, z + dz, leaves)
        return
    for k in range(h):
        for a in range(t):
            for b in range(t):
                vx.put(x + a, y + k, z + b, trunk)
    if "dead" in st:
        vx.put(x + 1, y + h - 2, z, trunk)
        vx.put(x + 2, y + h - 1, z, trunk)
        vx.put(x - 1, y + h - 3, z + 1, trunk)
        return
    cx, cz, cy = x + (t - 1) / 2, z + (t - 1) / 2, y + h
    ri = int(math.ceil(r))
    for yy in range(int(cy - r * 0.7), int(cy + r * 0.8) + 1):
        for zz in range(int(cz) - ri, int(cz) + ri + 2):
            for xx in range(int(cx) - ri, int(cx) + ri + 2):
                if ((xx - cx) ** 2 + ((yy - cy) / 0.8) ** 2 + (zz - cz) ** 2) <= r * r \
                        and vx.v.get((xx, yy, zz)) != trunk:
                    vx.put(xx, yy, zz, leaves)


def _field(vx: Vox, p):
    x0, y, z0, w, d = p["x"], p["y"], p["z"], max(1, p["w"]), max(1, p["d"])
    st = _tokens(p)
    plant = "flowers" if "flowers" in st else "crops"
    for z in range(z0, z0 + d):
        for x in range(x0, x0 + w):
            water = plant == "crops" and d >= 5 and z == z0 + d // 2
            vx.put(x, y, z, "water" if water else plant)
    if "fence" in st:
        _fence(vx, {**p, "x": x0 - 1, "z": z0 - 1, "w": w + 2, "d": d + 2, "role": "fence", "style": ""})


def _pool(vx: Vox, p):
    x0, y, z0, w, d = p["x"], p["y"], p["z"], max(3, p["w"]), max(3, p["d"])
    x1, z1 = x0 + w - 1, z0 + d - 1
    for x, z in _ring(x0, z0, x1, z1):
        vx.put(x, y, z, p["role"], SLAB)  # low rim
    vx.box(x0 + 1, y - 1, z0 + 1, w - 2, 2, d - 2, "water")


def _path(vx: Vox, p):
    vx.box(p["x"], p["y"], p["z"], max(1, p["w"]), 1, max(1, p["d"]), p["role"])


def _fence(vx: Vox, p):
    x0, y, z0, w, d = p["x"], p["y"], p["z"], max(2, p["w"]), max(2, p["d"])
    x1, z1 = x0 + w - 1, z0 + d - 1
    gate = set() if "closed" in _tokens(p) else {x0 + w // 2, x0 + w // 2 - 1}
    for x, z in _ring(x0, z0, x1, z1):
        if z == z1 and x in gate:
            continue
        vx.put(x, y, z, p["role"])


def _enclosure(vx: Vox, p):
    x0, y, z0, w, d = p["x"], p["y"], p["z"], max(5, p["w"]), max(5, p["d"])
    h = max(3, p["h"] or 6)
    x1, z1 = x0 + w - 1, z0 + d - 1
    mid = x0 + w // 2
    for x, z in _ring(x0, z0, x1, z1):
        for yy in range(y, y + h):
            if z == z1 and abs(x - mid) <= 1 and yy < y + min(4, h - 1):
                continue
            vx.put(x, yy, z, p["role"])
        if (x + z) % 2 == 0:
            vx.put(x, y + h, z, p["role"])
    for x in (mid - 2, mid + 2):
        for yy in range(y, y + min(4, h - 1) + 1):
            vx.put(x, yy, z1, "frame")
    top = y + min(4, h - 1) - 1  # rounded corners at the top of the gate
    vx.put(mid - 1, top, z1, p["role"], stair("w", top=True, deco=True))
    vx.put(mid + 1, top, z1, p["role"], stair("e", top=True, deco=True))


def _deck(vx: Vox, p):
    x0, y, z0, w, d = p["x"], p["y"], p["z"], max(1, p["w"]), max(1, p["d"])
    x1, z1 = x0 + w - 1, z0 + d - 1
    st = _tokens(p)
    vx.box(x0, y, z0, w, 1, d, p["role"], SLAB_TOP)  # thin planks
    vx.decks.append((x0, z0, x1, z1, y))
    if "norail" not in st and w >= 3 and d >= 3:
        mid = x0 + w // 2
        for x, z in _ring(x0, z0, x1, z1):
            if z == z0 and abs(x - mid) <= 1:
                continue
            vx.put(x, y + 1, z, "fence")
    if y > 0 and "noposts" not in st:
        for x, z in _ring(x0, z0, x1, z1):
            if (x - x0) % 4 == 0 and z in (z0, z1) or (z - z0) % 4 == 0 and x in (x0, x1) \
                    or (x in (x0, x1) and z in (z0, z1)):
                vx.box(x, 0, z, 1, y, 1, "frame")


def _blades(vx: Vox, p):
    cx, cy, z, r = p["x"], p["y"], p["z"], max(3, p["r"] or 6)
    vx.floating_part = True
    vx.put(cx, cy, z, "frame")
    vx.put(cx, cy, z - 1, "frame")
    for t in range(1, r + 1):
        for dx, dy in ((t, 0), (-t, 0), (0, t), (0, -t)):
            vx.put(cx + dx, cy + dy, z, "frame")
    for t in range(2, r + 1):
        for (dx, dy), (sx, sy) in (((t, 0), (0, 1)), ((-t, 0), (0, -1)), ((0, t), (-1, 0)), ((0, -t), (1, 0))):
            for k in (1, 2):
                vx.put(cx + dx + sx * k, cy + dy + sy * k, z, "white_wool")
    vx.floating_part = False


def _wheel(vx: Vox, p):
    cx, cy, z, r = p["x"], p["y"], p["z"], max(2, p["r"] or 3)
    vx.floating_part = True
    for dy in range(-r - 1, r + 2):
        for dx in range(-r - 1, r + 2):
            dist = math.hypot(dx, dy)
            spoke = (dx == 0 or dy == 0 or abs(dx) == abs(dy)) and dist <= r
            if abs(dist - r) < 0.55 or spoke:
                vx.put(cx + dx, cy + dy, z, "frame")
                vx.put(cx + dx, cy + dy, z + 1, "frame")
    vx.floating_part = False


def _lights(vx: Vox, p):
    x0, y, z0, w, d = p["x"], p["y"], p["z"], max(1, p["w"]), max(1, p["d"])
    spots = [(x0, z0)] if w <= 1 and d <= 1 else \
        [c for i, c in enumerate(_ring(x0, z0, x0 + w - 1, z0 + d - 1)) if i % 6 == 0]
    for x, z in spots:
        vx.put(x, y, z, "fence")
        vx.put(x, y + 1, z, "fence")
        vx.put(x, y + 2, z, p["role"])


def _portal(vx: Vox, p):
    x0, y0, z = p["x"], p["y"], p["z"]
    w, h = max(4, p["w"] or 4), max(5, p["h"] or 5)
    for yy in range(y0, y0 + h):
        for x in range(x0, x0 + w):
            edge = x in (x0, x0 + w - 1) or yy in (y0, y0 + h - 1)
            vx.put(x, yy, z, "obsidian" if edge else "portal")


def _ship(vx: Vox, p):
    x0, y, cz = p["x"], p["y"], p["z"]
    L, B = max(9, p["w"] or 21), max(5, p["d"] or 7) | 1
    hb = B // 2
    vx.floating_part = True
    half = []
    for i in range(L):
        t = i / (L - 1)
        half.append(max(0, round(hb * min(1.0, 3.5 * t + 0.35, 3.0 * (1 - t) + 0.2))))
    for i, hw in enumerate(half):
        x = x0 + i
        for k, yy in enumerate((y - 1, y - 2, y - 3)):
            hk = max(0, hw - k)
            for dz in range(-hk, hk + 1):
                if abs(dz) == hk or yy == y - 3:
                    vx.put(x, yy, cz + dz, p["role"])
        for dz in range(-hw, hw + 1):
            vx.put(x, y, cz + dz, "walls")
            if abs(dz) == hw:
                vx.put(x, y + 1, cz + dz, "fence")
    for mx, mh in ((x0 + L // 2, 13), (x0 + L // 4 * 3, 10)):
        for yy in range(y + 1, y + mh):
            vx.put(mx, yy, cz, "frame")
        for yy in range(y + 4, y + mh - 1):
            for dz in range(-hb + 1, hb):
                vx.put(mx + 1, yy, cz + dz, "white_wool")
    vx.box(x0 + 1, y + 1, cz - max(1, hb - 2), 4, 3, 2 * max(1, hb - 2) + 1, "walls")
    vx.box(x0 + 1, y + 4, cz - max(1, hb - 2), 4, 1, 2 * max(1, hb - 2) + 1, "frame")
    vx.floating_part = False


def _mushroom(vx: Vox, p):
    x, y, z = p["x"], p["y"], p["z"]
    h, r = max(3, p["h"] or 6), max(3, p["r"] or 5)
    rs = 1 if r < 6 else 2
    vx.box(x - rs, y, z - rs, 2 * rs + 1, h, 2 * rs + 1, "walls")
    vx.box(x - rs + 1, y + 1, z - rs + 1, max(1, 2 * rs - 1), h - 2, max(1, 2 * rs - 1), "air") if rs > 1 else None
    _dome(vx, x - r, z - r, 2 * r + 1, 2 * r + 1, y + h - 1, p["role"], ry=max(3.0, r * 0.6))
    for sx in range(x - rs, x + rs + 1):  # the stem goes up until it meets the cap
        for sz in range(z - rs, z + rs + 1):
            for yy in range(y + h, y + h + 8):
                if (sx, yy, sz) in vx.v:
                    break
                vx.put(sx, yy, sz, "walls")
    vx.put(x, y + 1, z + rs, "door")
    vx.put(x, y + 2, z + rs, "door")
    for dx, dz in ((-r + 1, 0), (r - 1, 0), (0, -r + 1), (0, r - 1)):
        vx.put(x + dx, y + h - 2, z + dz, "light")


def _well(vx: Vox, p):
    x0, y, z0 = p["x"], p["y"], p["z"]
    w = max(3, p["w"] or 3)
    for x, z in _ring(x0, z0, x0 + w - 1, z0 + w - 1):
        vx.put(x, y, z, p["role"])
    if "dry" not in _tokens(p):
        vx.box(x0 + 1, y - 1, z0 + 1, w - 2, 2, w - 2, "water")
    for x, z in ((x0, z0), (x0 + w - 1, z0), (x0, z0 + w - 1), (x0 + w - 1, z0 + w - 1)):
        vx.box(x, y + 1, z, 1, 2, 1, "fence")
    lo, hi, j = z0, z0 + w - 1, 0  # a small gable roof
    while lo + j < hi - j:
        vx.box(x0, y + 3 + j, lo + j, w, 1, 1, "roof", stair("s"))
        vx.box(x0, y + 3 + j, hi - j, w, 1, 1, "roof", stair("n"))
        j += 1
    if lo + j == hi - j:
        vx.box(x0, y + 3 + j, lo + j, w, 1, 1, "roof", SLAB)


def _flag(vx: Vox, p):
    x, y, z, h = p["x"], p["y"], p["z"], max(4, p["h"] or 8)
    vx.box(x, y, z, 1, h, 1, "fence")
    vx.box(x + 1, y + h - 3, z, 3, 2, 1, "colored_wool")


def _arch(vx: Vox, p):
    x0, y, z, w, h = p["x"], p["y"], p["z"], max(3, p["w"] or 5), max(3, p["h"] or 5)
    torii = "torii" in _tokens(p)
    key = "accent" if torii else p["role"]
    for x in (x0, x0 + w - 1):
        vx.box(x, y, z, 1, h, 1, key)
    vx.box(x0 - (1 if torii else 0), y + h, z, w + (2 if torii else 0), 1, 1, key)
    if torii:
        vx.box(x0, y + h - 2, z, w, 1, 1, key)
        vx.put(x0 - 1, y + h + 1, z, key, stair("w"))  # upturned ends
        vx.put(x0 + w, y + h + 1, z, key, stair("e"))
    elif w >= 5:
        vx.deco(x0 + 1, y + h - 1, z, key, stair("w", top=True))  # rounded corners
        vx.deco(x0 + w - 2, y + h - 1, z, key, stair("e", top=True))


BLOCKS_MAX_TEXT, BLOCKS_MAX = 4000, 3000
FORM_WORDS = {"slab": SLAB, "top": SLAB_TOP, **{f: stair(f) for f in "nsew"},
              **{f + "^": stair(f, top=True) for f in "nsew"}}


def _span(t: str) -> range:
    a, _, b = t.partition("..")
    lo, hi = int(a), int(b) if b else int(a)
    lo, hi = min(lo, hi), max(lo, hi)
    return range(max(-80, lo), min(80, hi) + 1)


def block_list(style: str):
    """Positions of a "blocks" part: (dx, dy, dz, form), at most BLOCKS_MAX."""
    n = 0
    for item in style.split():
        pos, _, form = item.partition(":")
        try:
            xs, ys, zs = (_span(t) for t in pos.split(","))
        except ValueError:
            continue
        f = FORM_WORDS.get(form, FULL)
        for y in ys:
            for z in zs:
                for x in xs:
                    yield x, y, z, f
                    n += 1
                    if n >= BLOCKS_MAX:
                        return


def _blocks(vx: Vox, p):
    for dx, dy, dz, f in block_list(p["style"]):
        vx.put(p["x"] + dx, p["y"] + dy, p["z"] + dz, p["role"], f)


def _box(vx: Vox, p):
    vx.box(p["x"], p["y"], p["z"], max(1, p["w"]), max(1, p["h"]), max(1, p["d"]), p["role"])


HANDLERS = {"blocks": _blocks, "box": _box, "room": _room, "roof": _roof, "tower": _tower, "pyramid": _pyramid, "stairs": _stairs,
            "tree": _tree, "field": _field, "pool": _pool, "path": _path, "fence": _fence,
            "enclosure": _enclosure, "deck": _deck, "blades": _blades, "wheel": _wheel, "lights": _lights,
            "portal": _portal, "ship": _ship, "mushroom": _mushroom, "well": _well, "flag": _flag, "arch": _arch}


def voxelize(parts: list[dict]) -> Vox:
    vx = Vox()
    for p in parts:
        vx.floating_part = p["kind"] != "blocks" and "float" in _tokens(p)
        HANDLERS[p["kind"]](vx, p)
        vx.floating_part = False
    _open_deck_joins(vx)
    return vx


def _open_deck_joins(vx: Vox):
    """Remove the railing where two decks (platform, walkway, quay…) meet at the same height."""
    if len(vx.decks) < 2:
        return
    for i, (x0, z0, x1, z1, y) in enumerate(vx.decks):
        others = [d for j, d in enumerate(vx.decks) if j != i and d[4] == y]
        if not others:
            continue
        for x, z in _ring(x0, z0, x1, z1):
            if vx.v.get((x, y + 1, z)) != "fence":
                continue
            for nx, nz in ((x - 1, z), (x + 1, z), (x, z - 1), (x, z + 1)):
                if x0 <= nx <= x1 and z0 <= nz <= z1:
                    continue
                if any(a <= nx <= c and b <= nz <= e for a, b, c, e, _ in others):
                    vx.put(x, y + 1, z, "air")
                    break


def part_bounds(p: dict) -> tuple[int, int, int, int]:
    """Rough horizontal extent (x0, z0, x1, z1) of a part, for keyword edits."""
    k = p["kind"]
    if k == "blocks":
        pts = list(block_list(p["style"])) or [(0, 0, 0, 0)]
        return (p["x"] + min(q[0] for q in pts), p["z"] + min(q[2] for q in pts),
                p["x"] + max(q[0] for q in pts), p["z"] + max(q[2] for q in pts))
    if k in ("tower", "mushroom"):
        r = (p["r"] or 3) + 1
        return p["x"] - r, p["z"] - r, p["x"] + r, p["z"] + r
    if k == "tree":
        r = p["r"] or 3
        return p["x"] - r, p["z"] - r, p["x"] + r, p["z"] + r
    if k in ("blades", "wheel"):
        r = p["r"] or 5
        return p["x"] - r, p["z"], p["x"] + r, p["z"] + 1
    if k == "ship":
        hb = (p["d"] or 7) // 2
        return p["x"], p["z"] - hb, p["x"] + (p["w"] or 21) - 1, p["z"] + hb
    if k == "well":
        w = p["w"] or 3
        return p["x"], p["z"], p["x"] + w - 1, p["z"] + w - 1
    if k == "stairs":
        return p["x"], p["z"] - p["h"], p["x"] + max(1, p["w"]) - 1, p["z"]
    if k in ("portal", "arch"):
        return p["x"], p["z"], p["x"] + max(3, p["w"]) - 1, p["z"]
    if k == "flag":
        return p["x"], p["z"], p["x"] + 3, p["z"]
    return p["x"], p["z"], p["x"] + max(1, p["w"]) - 1, p["z"] + max(1, p["d"]) - 1


def part_top(p: dict) -> int:
    k = p["kind"]
    if k == "blocks":
        return p["y"] + max((q[1] for q in block_list(p["style"])), default=0)
    if k == "room":
        return p["y"] + max(2, p["h"])
    if k == "tower":
        return p["y"] + (p["h"] or 10) + 2 * (p["r"] or 3) + 4
    if k == "roof":
        return p["y"] + max(p["w"], p["d"]) // 2 + 1
    if k == "tree":
        return p["y"] + (p["h"] or 6) + (p["r"] or 3)
    return p["y"] + max(1, p["h"])


# ---------------------------------------------------------------- catalogue models

def house(tag, w, d, h, roof="gable", x=None, z=None, y=0, role="walls", style="", rrole="roof", rtag=None):
    x = -(w // 2) if x is None else x
    z = -(d // 2) if z is None else z
    return [P("room", tag, role=role, x=x, y=y, z=z, w=w, h=h, d=d, style=style),
            P("roof", rtag or f"toit ({tag})", role=rrole, x=x, y=y + h + 1, z=z, w=w, d=d, style=roof)]


def lamp(x, z, y=0):
    return P("lights", "lanterne", x=x, y=y, z=z, w=1, d=1)


def g_starter_house():
    return house("maison", 9, 7, 4) + [
        P("box", "cheminée", role="base", x=-5, y=0, z=0, w=1, h=11, d=1),
        P("field", "potager", x=7, z=-3, w=5, d=7, style="fence"),
        P("path", "chemin", x=0, z=4, w=1, d=6), lamp(2, 5)]


def g_farm_windmill():
    return [P("tower", "moulin", x=0, z=0, r=3, h=13, style="cone"),
            P("blades", "ailes du moulin", x=0, y=11, z=4, r=7),
            P("field", "champ", x=-15, z=-6, w=9, d=13), P("field", "champ", x=7, z=-6, w=9, d=13),
            *house("grange", 9, 7, 4, x=-4, z=-16),
            P("fence", "clôture", x=-17, z=-18, w=35, d=27), P("path", "chemin", x=0, z=4, w=1, d=4)]


def g_watermill():
    return house("moulin", 13, 9, 5, style="dleft", x=-6, z=-5) + [
        P("box", "soubassement", role="base", x=-6, y=0, z=-5, w=13, h=1, d=9),
        P("wheel", "roue à aubes", x=0, y=3, z=4, r=4), lamp(-8, 0)]


def g_lighthouse():
    return [P("tower", "phare", x=0, z=0, r=4, h=26, style="lantern+striped"),
            *house("maison du gardien", 7, 5, 3, x=5, z=-2),
            P("deck", "terrasse", x=-6, z=5, w=13, d=3, style="norail"), lamp(-6, 6)]


def g_harbor():
    return [*house("entrepôt", 11, 7, 4, x=-5, z=-10),
            P("deck", "ponton", x=-3, z=1, w=7, d=16), P("deck", "quai", x=-12, z=10, w=10, d=4),
            P("path", "chemin", x=-1, z=-3, w=3, d=4),
            P("lights", "lanternes", x=-3, y=1, z=1, w=7, d=16)]


def g_stilt_house():
    parts = house("maison", 11, 9, 4, y=4, x=-5, z=-4)
    for x, z in ((-5, -4), (5, -4), (-5, 4), (5, 4), (0, -4), (0, 4), (-5, 0), (5, 0)):
        parts.append(P("box", "pilotis", role="frame", x=x, y=0, z=z, w=1, h=4, d=1))
    return parts + [P("deck", "véranda", x=-5, y=4, z=5, w=11, d=3),
                    P("box", "échelle", role="ladder", x=0, y=0, z=8, w=1, h=5, d=1)]


def g_treehouse():
    return [P("tree", "grand arbre", x=0, z=0, h=26, r=7, style="big"),
            P("deck", "plateforme basse", x=-6, y=9, z=-6, w=12, d=12, style="noposts"),
            *house("cabane", 5, 5, 3, y=9, x=-6, z=-6),
            P("deck", "plateforme haute", x=-2, y=15, z=-2, w=10, d=10, style="noposts"),
            *house("cabane haute", 5, 5, 3, y=15, x=3, z=3),
            P("box", "échelle", role="ladder", x=0, y=0, z=2, w=1, h=16, d=1)]


def g_castle():
    parts = [P("enclosure", "muraille", role="accent", x=-20, z=-20, w=41, d=41, h=8)]
    for x, z in ((-20, -20), (20, -20), (-20, 20), (20, 20)):
        parts.append(P("tower", "tour d'angle", role="accent", x=x, z=z, r=4, h=12, style="crenel+plain"))
    parts += [P("tower", "tour de la porte", role="accent", x=-4, z=20, r=2, h=10, style="crenel+nodoor"),
              P("tower", "tour de la porte", role="accent", x=4, z=20, r=2, h=10, style="crenel+nodoor"),
              P("room", "donjon", role="accent", x=-7, z=-13, w=15, d=15, h=20),
              P("roof", "toit (donjon)", role="accent", x=-7, y=21, z=-13, w=15, d=15, style="crenel"),
              *house("caserne", 11, 7, 4, x=-17, z=4, roof="steep"),
              P("well", "puits", x=9, z=6, w=3), P("path", "allée", x=-1, z=2, w=3, d=18),
              P("lights", "lanternes", x=-3, z=6, w=7, d=12), P("flag", "drapeau", x=0, y=22, z=-6, h=7)]
    return parts


def g_eagle_nest():
    return [P("room", "socle", x=-4, z=-4, w=9, d=9, h=10, style="plain"),
            P("deck", "esplanade", x=-9, y=11, z=-9, w=19, d=19),
            *house("grande salle", 11, 9, 5, y=11, x=-5, z=-7, roof="steep"),
            P("tower", "tour de guet", x=6, y=11, z=-6, r=2, h=8),
            P("lights", "lanternes", x=-9, y=12, z=-9, w=19, d=19)]


def g_pagoda():
    parts = [P("box", "socle", role="base", x=-8, y=0, z=-8, w=17, h=1, d=17)]
    y = 1
    for w, h in ((11, 4), (9, 3), (7, 3), (5, 2)):
        x = -(w // 2)
        parts.append(P("room", "pagode", x=x, y=y, z=x, w=w, h=h, d=w, style="" if y == 1 else "nodoor"))
        parts.append(P("roof", "toit (pagode)", x=x, y=y + h + 1, z=x, w=w, d=w,
                       style="curved" if w > 5 else "hip"))
        y += h + 3
    parts += [P("box", "flèche", role="accent", x=0, y=y, z=0, w=1, h=3, d=1),
              P("pool", "bassin", x=10, z=-3, w=5, d=8),
              P("arch", "torii", x=-3, z=13, w=7, h=6, style="torii"),
              P("path", "allée", x=-1, z=9, w=3, d=6),
              P("tree", "cerisier", x=-12, z=9, h=5, r=3, style="cherry"),
              P("tree", "cerisier", x=12, z=-11, h=5, r=3, style="cherry"),
              P("tree", "cerisier", x=-12, z=-10, h=4, r=3, style="cherry")]
    return parts


def g_longhouse():
    return [*house("longère", 25, 11, 4, roof="steep", x=-12, z=-5),
            *house("forge", 7, 7, 3, x=-21, z=7),
            P("fence", "palissade", x=-24, z=-8, w=49, d=25), lamp(-3, 7), lamp(3, 7)]


def g_chalet():
    return [P("room", "rez-de-chaussée", role="base", x=-6, z=-5, w=13, d=11, h=3),
            *house("chalet", 13, 11, 4, y=4, x=-6, z=-5, roof="steep", style="nodoor"),
            P("deck", "balcon", x=-6, y=4, z=6, w=13, d=2), lamp(-8, 7)]


def g_ice_palace():
    parts = [P("room", "palais", x=-10, z=-10, w=21, d=21, h=12),
             P("roof", "dôme", x=-10, y=13, z=-10, w=21, d=21, style="dome")]
    for x, z in ((-10, -10), (10, -10), (-10, 10), (10, 10)):
        parts.append(P("tower", "tour de glace", x=x, z=z, r=3, h=22, style="cone+nodoor"))
    return parts + [P("arch", "porche", x=-3, z=12, w=7, h=7), P("lights", "lanternes", x=-14, z=-14, w=29, d=29)]


def g_polar_base():
    parts = [*house("module", 9, 7, 4, roof="flat", x=-14, z=-3, style="nodoor"),
             P("room", "dôme central", x=-4, z=-4, w=9, d=9, h=3),
             P("roof", "dôme vitré", role="glass", x=-4, y=4, z=-4, w=9, d=9, style="dome"),
             *house("module", 9, 7, 4, roof="flat", x=6, z=-3, style="nodoor"),
             P("room", "couloir", x=-6, z=-1, w=3, d=3, h=3, style="plain+nodoor"),
             P("room", "couloir", x=4, z=-1, w=3, d=3, h=3, style="plain+nodoor"),
             P("box", "passage", role="air", x=-6, y=1, z=0, w=3, h=2, d=1),
             P("box", "passage", role="air", x=4, y=1, z=0, w=3, h=2, d=1),
             P("box", "antenne", role="frame", x=12, y=6, z=1, w=1, h=8, d=1),
             P("lights", "balises", x=-16, z=-6, w=33, d=13)]
    return parts


def g_oasis():
    parts = [P("pool", "oasis", x=-5, z=-4, w=11, d=9)]
    for x, z in ((-8, -6), (8, -7), (-8, 7), (8, 6)):
        parts.append(P("tree", "palmier", x=x, z=z, h=7, r=3, style="palm"))
    parts += house("maison", 7, 7, 3, roof="crenel", x=-16, z=-15) + house("maison", 7, 7, 3, roof="crenel", x=9, z=-15)
    for x in (-14, 9):
        parts += [P("room", "tente du marché", x=x, z=8, w=5, d=5, h=2, style="open"),
                  P("roof", "toile", x=x, y=3, z=8, w=5, d=5, style="tent")]
    return parts + [lamp(0, 7), lamp(-3, -7)]


def g_pyramid():
    return [P("pyramid", "pyramide", x=-22, z=-22, w=45, d=45, h=23, style="bands"),
            P("box", "entrée", role="air", x=-1, y=0, z=19, w=3, h=3, d=4),
            P("arch", "entrée", role="accent", x=-2, z=22, w=5, h=3),
            P("box", "obélisque", role="accent", x=-6, y=0, z=27, w=1, h=8, d=1),
            P("box", "obélisque", role="accent", x=6, y=0, z=27, w=1, h=8, d=1)]


def g_western_town():
    parts = [P("path", "rue", x=-30, z=-2, w=60, d=5)]
    for x0, w, d, h, z0 in ((-28, 9, 9, 5, -12), (-16, 9, 9, 5, -12), (-4, 13, 11, 8, -14), (12, 9, 9, 5, -12)):
        tag = "saloon" if w == 13 else "boutique"
        parts += house(tag, w, d, h, roof="flat", x=x0, z=z0)
        parts.append(P("box", f"façade ({tag})", role="walls", x=x0, y=h + 1, z=z0 + d - 1, w=w, h=3, d=1))
    for x0 in (-24, -12, 6):
        parts += house("maison", 9, 9, 5, roof="flat", x=x0, z=4, style="dback")
        parts.append(P("box", "façade (maison)", role="walls", x=x0, y=6, z=4, w=9, h=3, d=1))
    parts += [P("deck", "balcon du saloon", x=-4, y=5, z=-3, w=13, d=2, style="noposts"),
              P("tower", "château d'eau", x=24, y=6, z=8, r=2, h=5, style="flat+plain+nodoor"),
              P("deck", "socle du château d'eau", role="frame", x=22, y=5, z=6, w=5, d=5, style="norail"),
              P("lights", "lanternes", x=-30, z=-3, w=60, d=7)]
    return parts


def g_mine_entrance():
    parts = [P("arch", "boisage", x=-2, z=z, w=5, h=4) for z in (0, -3, -6, -9)]
    return parts + [P("path", "rails", role="rail", x=0, z=-10, w=1, d=22),
                    *house("cabane", 7, 5, 3, x=4, z=2),
                    P("box", "minerai", role="stack_log", x=-5, y=0, z=4, w=2, h=2, d=3),
                    lamp(-3, 1), lamp(3, 1)]


def g_safari_lodge():
    parts = [*house("lodge", 13, 9, 4, roof="hip", x=-6, z=-4),
             P("deck", "terrasse", x=-6, z=5, w=13, d=4)]
    for x, z in ((-13, 8), (0, 13), (13, 8)):
        parts.append(P("tower", "hutte", x=x, z=z, r=2, h=3, style="cone+plain"))
    return parts + [P("fence", "enclos", x=-15, z=-17, w=31, d=11, style="closed"), lamp(-8, 6), lamp(8, 6)]


def g_maya_temple():
    return [P("pyramid", "temple", x=-17, z=-17, w=35, d=35, h=20, style="terraces"),
            P("stairs", "grand escalier", x=-2, y=0, z=17, w=5, h=20),
            *house("sanctuaire", 7, 7, 4, y=20, x=-3, z=-3, roof="hip"),
            P("tree", "arbre de la jungle", x=-22, z=12, h=12, r=5, style="big"),
            P("tree", "arbre de la jungle", x=21, z=-14, h=12, r=5, style="big")]


def g_elven_city():
    parts = []
    trees = ((-13, -10, 24, 8), (12, -8, 20, 7), (0, 14, 22, 8))
    for x, z, h, r in trees:
        parts += [P("tree", "arbre-cité", x=x, z=z, h=h, r=r, style="big+built"),
                  P("deck", "plateforme", x=x - 5, y=10, z=z - 5, w=12, d=12, style="noposts"),
                  # lodge on the north side: its door (south) opens onto the open platform, not the railing
                  P("tower", "logis", x=x - 3, y=10, z=z - 2, r=2, h=4, style="dome"),
                  P("lights", "lanternes", x=x - 5, y=11, z=z - 5, w=12, d=12)]
    # Walkways joining the three platforms (west-east, then south to the third one).
    parts += [P("deck", "passerelle", x=-6, y=10, z=-10, w=13, d=3, style="noposts"),
              P("deck", "passerelle", x=-2, y=10, z=-7, w=3, d=16, style="noposts"),
              P("field", "jardin", x=-6, z=-1, w=6, d=6, style="flowers"),
              P("pool", "bassin", x=4, z=0, w=6, d=5)]
    return parts


def g_haunted_manor():
    return [*house("manoir", 23, 15, 12, roof="steep", x=-11, z=-8),
            P("tower", "tourelle", x=-11, z=6, r=3, h=17, style="cone+nodoor"),
            P("tower", "tourelle", x=11, z=6, r=3, h=17, style="cone+nodoor"),
            P("fence", "grille", role="iron_bars", x=-16, z=-12, w=33, d=28),
            P("tree", "arbre mort", x=-9, z=11, h=6, style="dead"),
            P("tree", "arbre mort", x=9, z=12, h=7, style="dead"),
            P("path", "allée", x=-1, z=7, w=3, d=8), lamp(-3, 9), lamp(3, 9)]


def g_wizard_tower():
    return [P("tower", "tour du mage", x=0, z=0, r=5, h=30, style="cone"),
            P("deck", "balcon", x=-7, y=20, z=-7, w=15, d=15, style="noposts"),
            *house("annexe", 7, 5, 3, x=6, z=-2),
            P("field", "jardin d'herbes", x=-12, z=-3, w=5, d=7, style="flowers+fence"), lamp(-3, 8)]


def g_underwater_base():
    parts = [P("room", "dôme principal", x=-5, z=-5, w=11, d=11, h=5, style="glassblock+nodoor"),
             P("roof", "dôme", role="glass", x=-5, y=6, z=-5, w=11, d=11, style="dome")]
    for x in (-15, 9):
        parts += [P("room", "module", x=x, z=-3, w=7, d=7, h=4, style="glassblock+nodoor"),
                  P("roof", "dôme", role="glass", x=x, y=5, z=-3, w=7, d=7, style="dome")]
    parts += [P("room", "tunnel", x=-9, z=-1, w=5, d=3, h=3, style="glassblock+nodoor"),
              P("room", "tunnel", x=5, z=-1, w=5, d=3, h=3, style="glassblock+nodoor"),
              P("box", "passage", role="air", x=-9, y=1, z=0, w=5, h=2, d=1),
              P("box", "passage", role="air", x=5, y=1, z=0, w=5, h=2, d=1),
              P("box", "conduit", role="light", x=0, y=1, z=0, w=1, h=1, d=1)]
    return parts


def g_pirate_cove():
    return [P("ship", "navire", x=-10, z=16, w=21, d=7, style="float"),
            P("deck", "ponton", x=-2, z=1, w=4, d=12),
            *house("taverne", 11, 9, 4, x=-5, z=-12),
            P("path", "chemin", x=-1, z=-3, w=3, d=4),
            P("tree", "palmier", x=-11, z=-4, h=7, r=3, style="palm"),
            P("tree", "palmier", x=10, z=-7, h=6, r=3, style="palm"),
            P("lights", "lanternes", x=-2, y=1, z=1, w=4, d=12)]


def g_bridge(site=None):
    """Runs along z across the gap the site found (see analysis._crossing)."""
    gap = max(12, min(56, getattr(site, "span", 0) or 32))
    D = 8                                   # deck level, above the banks: arches 6 high
    half = gap // 2 + D + 7                 # on each bank: abutment with a tower, then the ramp
    end = half - D - 1                      # last deck block before the ramp
    parts = []
    # piers every 10 blocks across the gap (their columns are founded down to the riverbed)
    n = max(1, round(gap / 10))
    step = gap / (n + 1)
    piers = [round(-gap / 2 + step * (k + 1)) for k in range(n)]
    ends = [-gap // 2 - 1] + piers + [gap // 2 + 1]
    for zp in piers:
        parts += [P("box", "pile", role="base", x=-4, y=0, z=zp - 1, w=9, h=D, d=3),
                  P("box", "bec", role="base", x=-5, y=0, z=zp - 1, w=11, h=D - 2, d=3),
                  P("box", "bec", role="base", x=-6, y=0, z=zp, w=13, h=D - 2, d=1),
                  # belvedere over each pier
                  P("box", "belvédère", role="base", x=-6, y=D, z=zp - 1, w=13, h=1, d=3),
                  P("path", "garde-corps", role="walls", x=-6, y=D + 1, z=zp - 1, w=1, d=3),
                  P("path", "garde-corps", role="walls", x=6, y=D + 1, z=zp - 1, w=1, d=3)]
    # arches between piers / banks: the underside rises to the keystone, spandrels above
    for a, b in zip(ends, ends[1:]):
        lo, hi = a + 2 if a in piers else a, b - 2 if b in piers else b
        L = hi - lo + 1
        for t in range(L):
            z = lo + t
            rise = round((D - 2) * math.sin(math.pi * (t + 0.5) / L))
            parts.append(P("box", "arche", role="accent", x=-4, y=rise, z=z, w=9, h=1, d=1))
            if rise + 1 < D:
                parts.append(P("box", "tympan", role="base", x=-4, y=rise + 1, z=z, w=9, h=D - rise - 1, d=1))
    # deck, parapets, abutments on both banks
    parts += [P("box", "tablier", role="base", x=-4, y=D, z=-end, w=9, h=1, d=2 * end + 1),
              P("path", "parapet", role="walls", x=-4, y=D + 1, z=-end, w=1, d=2 * end + 1),
              P("path", "parapet", role="walls", x=4, y=D + 1, z=-end, w=1, d=2 * end + 1),
              P("box", "culée", role="base", x=-4, y=0, z=-end, w=9, h=D, d=end - gap // 2),
              P("box", "culée", role="base", x=-4, y=0, z=gap // 2 + 1, w=9, h=D, d=end - gap // 2),
              P("stairs", "rampe", role="base", x=-3, y=0, z=half, w=7, h=D + 1),
              P("stairs", "rampe", role="base", x=-3, y=0, z=-half, w=7, h=D + 1, style="south")]
    # gate towers at each bridgehead, an arch over the deck between them
    for zt, tag in ((-end + 3, "tour de garde nord"), (end - 3, "tour de garde sud")):
        parts += [P("tower", tag, x=-6, y=D, z=zt, r=2, h=8, style="crenel+nodoor"),
                  P("tower", tag, x=6, y=D, z=zt, r=2, h=8, style="crenel+nodoor"),
                  P("box", "tour (socle)", role="base", x=-8, y=0, z=zt - 2, w=5, h=D, d=5),
                  P("box", "tour (socle)", role="base", x=4, y=0, z=zt - 2, w=5, h=D, d=5),
                  P("box", "porche", role="accent", x=-3, y=D + 5, z=zt, w=7, h=2, d=1),
                  P("flag", "bannière", x=0, y=D + 7, z=zt, h=4)]
    return parts + [P("lights", "lampadaires", x=-4, y=D + 1, z=-end + 6, w=9, d=2 * end - 11)]


def g_mushroom_village():
    parts = []
    for x, z, r, h in ((0, 0, 6, 8), (-12, -6, 4, 6), (11, -7, 5, 7), (-10, 10, 4, 5), (10, 10, 3, 4)):
        parts.append(P("mushroom", "champignon", x=x, z=z, r=r, h=h))
    return parts + [P("path", "chemin", x=-1, z=2, w=3, d=13), P("path", "chemin", x=-10, z=14, w=21, d=2),
                    lamp(-4, 7), lamp(4, 7)]


def g_village_walls():
    parts = [P("enclosure", "rempart", role="base", x=-30, z=-30, w=61, d=61, h=6)]
    for x, z in ((-30, -30), (30, -30), (-30, 30), (30, 30)):
        parts.append(P("tower", "tour", role="base", x=x, z=z, r=3, h=9, style="crenel+plain"))
    return parts + [P("tower", "tour de la porte", role="base", x=-4, z=30, r=2, h=8, style="crenel+nodoor"),
                    P("tower", "tour de la porte", role="base", x=4, z=30, r=2, h=8, style="crenel+nodoor"),
                    P("lights", "lanternes", x=-28, z=-28, w=57, d=57)]


def g_portal_shrine():
    parts = [P("box", "parvis", role="base", x=-7, y=0, z=-7, w=15, h=1, d=15),
             P("box", "estrade", role="accent", x=-3, y=1, z=-2, w=7, h=1, d=3),
             P("portal", "portail", x=-2, y=2, z=-1, w=4, h=5)]
    for x, z in ((-6, -6), (6, -6), (-6, 6), (6, 6)):
        parts += [P("box", "pilier", role="frame", x=x, y=1, z=z, w=1, h=6, d=1),
                  P("box", "brasero", role="light", x=x, y=7, z=z, w=1, h=1, d=1)]
    return parts + [P("stairs", "marches", x=-1, y=0, z=9, w=3, h=1)]


def g_watchtower():
    parts = [P("room", "tour", x=-3, z=-3, w=7, d=7, h=18),
             P("deck", "plateforme", x=-5, y=19, z=-5, w=11, d=11, style="noposts")]
    for x, z in ((-4, -4), (4, -4), (-4, 4), (4, 4)):
        parts.append(P("box", "poteau", role="frame", x=x, y=20, z=z, w=1, h=3, d=1))
    return parts + [P("roof", "toit", x=-4, y=23, z=-4, w=9, d=9, style="hip"),
                    P("box", "lanterne", role="light", x=0, y=20, z=0, w=1, h=1, d=1)]


def g_dig_site():
    parts = [P("fence", "clôture", x=-10, z=-10, w=21, d=21)]
    for x in (-8, 3):
        parts += [P("room", "tente", x=x, z=-8, w=5, d=4, h=2, style="open"),
                  P("roof", "toile", role="white_wool", x=x, y=3, z=-8, w=5, d=4, style="tent")]
    return parts + [P("box", "échafaudage", role="scaffolding", x=-4, y=0, z=2, w=1, h=5, d=1),
                    P("box", "échafaudage", role="scaffolding", x=4, y=0, z=2, w=1, h=5, d=1),
                    P("box", "caisses", role="barrel", x=6, y=0, z=5, w=2, h=1, d=2),
                    P("path", "zone de fouille", x=-3, z=0, w=7, d=6), lamp(0, 9)]


def g_ranch():
    return [*house("grange", 13, 9, 6, roof="steep", x=-16, z=-15),
            *house("maison", 9, 7, 4, x=6, z=-13),
            P("fence", "enclos", x=-17, z=-3, w=35, d=16),
            P("box", "foin", role="hay_block", x=-12, y=0, z=-4, w=3, h=2, d=1),
            P("path", "chemin", x=10, z=-5, w=1, d=3), lamp(0, -4)]


def g_observatory():
    return [P("room", "observatoire", x=-7, z=-7, w=15, d=15, h=6),
            P("roof", "coupole", x=-7, y=7, z=-7, w=15, d=15, style="dome"),
            P("box", "fente de la coupole", role="air", x=0, y=9, z=-8, w=1, h=6, d=8),
            P("tower", "tourelle", x=10, z=10, r=2, h=8, style="flat"), lamp(-3, 9)]


def g_greenhouse():
    return [P("room", "serre", x=-12, z=-7, w=25, d=15, h=5, style="glass"),
            P("roof", "verrière", role="glass", x=-12, y=6, z=-7, w=25, d=15, style="gable"),
            P("field", "potager", x=-10, z=-5, w=9, d=11), P("field", "massifs", x=2, z=-5, w=9, d=11, style="flowers"),
            P("path", "allée", x=-1, z=-6, w=3, d=13), lamp(-3, 9), lamp(3, 9)]


def g_train_station():
    return [*house("gare", 15, 7, 5, roof="hip", x=-7, z=-10),
            P("room", "quai couvert", x=-15, z=-3, w=31, d=5, h=3, style="open"),
            P("roof", "auvent", x=-15, y=4, z=-3, w=31, d=5, style="flat"),
            P("path", "voie ferrée", role="rail", x=-22, z=3, w=45, d=1),
            P("room", "tour de l'horloge", x=9, z=-10, w=5, d=5, h=11, style="nodoor"),
            P("roof", "toit (horloge)", x=9, y=12, z=-10, w=5, d=5, style="hip")]


def g_dam():
    return [P("box", "barrage", role="base", x=-20, y=0, z=-2, w=41, h=14, d=5),
            P("box", "couronnement", role="accent", x=-20, y=14, z=-2, w=41, h=1, d=5),
            P("box", "déversoir", role="air", x=-2, y=10, z=-2, w=5, h=5, d=5),
            P("path", "garde-corps", role="fence", x=-20, y=15, z=-2, w=41, d=1),
            P("path", "garde-corps", role="fence", x=-20, y=15, z=2, w=41, d=1),
            P("lights", "lanternes", x=-20, y=15, z=0, w=41, d=1)]


def g_cliff_dwelling():
    parts = []
    for y, z in ((0, -2), (4, -7), (8, -12)):
        parts += [P("room", "logis", x=-11, y=y, z=z, w=9, d=5, h=3),
                  P("room", "logis", x=2, y=y, z=z, w=9, d=5, h=3),
                  P("deck", "terrasse", x=-11, y=y, z=z + 5, w=22, d=2, style="norail" if y == 0 else "noposts")]
    return parts + [P("box", "échelle", role="ladder", x=0, y=0, z=0, w=1, h=9, d=1)]


def g_lumber_camp():
    parts = [*house("cabane", 9, 7, 4, x=-12, z=-10),
             P("room", "scierie", x=2, z=-10, w=9, d=7, h=4, style="open"),
             P("roof", "toit (scierie)", x=2, y=5, z=-10, w=9, d=7),
             P("box", "bûches", role="stack_log", x=2, y=0, z=1, w=4, h=2, d=2),
             P("box", "bûches", role="stack_log", x=8, y=0, z=1, w=3, h=2, d=2)]
    for x, z in ((-14, 7), (-6, 10), (6, 10), (13, 7)):
        parts.append(P("tree", "sapin", x=x, z=z, h=9, r=3, style="spruce"))
    return parts + [lamp(-4, -1)]


def g_trial_gate():
    return [P("box", "esplanade", role="base", x=-7, y=0, z=-7, w=15, h=1, d=15),
            P("well", "puits d'accès", x=-2, y=1, z=-2, w=5, style="dry"),
            P("arch", "portique de cuivre", role="copper", x=-4, y=1, z=5, w=9, h=7),
            P("box", "pilier", role="copper", x=-7, y=1, z=-7, w=1, h=4, d=1),
            P("box", "pilier", role="copper", x=7, y=1, z=-7, w=1, h=4, d=1),
            P("lights", "lanternes", x=-7, y=1, z=-7, w=15, d=15)]


def g_bakery_village():
    parts = [P("path", "chemin", x=-1, z=-20, w=3, d=40)]
    for x, z in ((-32, -8), (-32, 6), (22, -8), (22, 6)):
        parts.append(P("field", "champ de blé", x=x, z=z, w=11, d=11, style="fence"))
    parts += [P("tower", "moulin à vent", x=-8, z=-16, r=3, h=14, style="cone"),
              P("blades", "ailes du moulin", x=-8, y=12, z=-12, r=8),
              *house("maison du meunier", 9, 7, 4, x=4, z=-19),
              *house("grenier à grain", 9, 9, 6, roof="steep", x=-15, z=-6),
              P("box", "bottes de foin", role="hay_block", x=-17, y=1, z=-4, w=1, h=2, d=4),
              *house("boulangerie", 11, 7, 4, x=4, z=-6),
              P("box", "cheminée du four", role="base", x=12, y=0, z=-7, w=2, h=11, d=1),
              P("box", "socle du four", role="base", x=16, y=0, z=-6, w=5, h=1, d=5),
              P("roof", "four à pain", role="base", x=16, y=1, z=-6, w=5, d=5, style="dome"),
              P("well", "puits", x=-6, z=5, w=3),
              P("room", "étal", x=4, z=6, w=5, d=4, h=2, style="open"),
              P("roof", "toile de l'étal", x=4, y=3, z=6, w=5, d=4, style="tent"),
              P("tree", "pommier", x=-8, z=14, h=5, r=3), P("tree", "pommier", x=8, z=15, h=5, r=3),
              P("lights", "lanternes", x=-2, z=-18, w=5, d=36)]
    return parts


def g_medieval_town():
    parts = [P("enclosure", "remparts", role="base", x=-30, z=-30, w=61, d=61, h=7)]
    for x, z in ((-30, -30), (30, -30), (-30, 30), (30, 30)):
        parts.append(P("tower", "tour d'angle", role="base", x=x, z=z, r=3, h=11, style="crenel+plain"))
    parts += [P("tower", "tour de la porte", role="base", x=-4, z=30, r=2, h=10, style="crenel+nodoor"),
              P("tower", "tour de la porte", role="base", x=4, z=30, r=2, h=10, style="crenel+nodoor"),
              P("path", "grand-rue", x=-1, z=-28, w=3, d=58), P("path", "rue", x=-28, z=-1, w=57, d=3),
              P("path", "place du marché", role="base", x=-8, z=-8, w=17, d=17),
              P("pool", "fontaine", x=-2, z=-2, w=5, d=5),
              # church and its bell tower (north-west)
              *house("église", 11, 17, 8, roof="steep", x=-24, z=-27, style="hall"),
              P("room", "clocher", x=-13, z=-27, w=5, d=5, h=17, style="nodoor"),
              P("roof", "flèche du clocher", x=-13, y=18, z=-27, w=5, d=5, style="steep"),
              *house("maison", 7, 7, 4, x=-8, z=-26), *house("maison", 7, 6, 4, x=-8, z=-17, roof="steep"),
              # inn and forge (north-east)
              *house("auberge", 11, 9, 8, x=4, z=-26),
              *house("maison", 9, 7, 4, x=17, z=-26, roof="steep"), *house("maison", 9, 7, 4, x=17, z=-16),
              *house("forge", 7, 6, 3, x=8, z=-16, roof="flat"),
              P("box", "cheminée de la forge", role="base", x=13, y=0, z=-17, w=1, h=8, d=1),
              # south-west
              *house("maison", 9, 7, 4, x=-26, z=4), *house("maison", 7, 7, 4, x=-15, z=4, roof="steep"),
              *house("grande maison", 9, 9, 7, x=-26, z=15), *house("maison", 9, 7, 4, x=-14, z=16),
              # south-east
              *house("maison", 7, 7, 4, x=4, z=10, roof="steep"), *house("grande maison", 11, 9, 7, x=13, z=4),
              *house("maison", 9, 7, 4, x=4, z=20), *house("maison", 9, 9, 5, x=16, z=17, roof="steep")]
    for x, z in ((-7, -7), (4, -7), (-7, 4), (4, 4)):
        parts += [P("room", "étal", x=x, z=z, w=3, d=3, h=2, style="open"),
                  P("roof", "toile de l'étal", x=x, y=3, z=z, w=3, d=3, style="tent")]
    return parts + [P("lights", "lanternes", x=-9, z=-9, w=19, d=19),
                    P("lights", "lanternes", x=-2, z=12, w=5, d=16),
                    P("flag", "bannière", x=-30, y=12, z=-30, h=6)]


def g_cathedral():
    parts = [P("box", "parvis", role="base", x=-12, y=0, z=16, w=25, h=1, d=8),
             P("room", "nef", role="base", x=-7, z=-20, w=15, d=36, h=14, style="hall+many"),
             P("roof", "toit de la nef", x=-7, y=15, z=-20, w=15, d=36, style="steep"),
             P("room", "transept", role="base", x=-15, z=-10, w=31, d=9, h=14, style="hall+nodoor"),
             P("roof", "toit du transept", x=-15, y=15, z=-10, w=31, d=9, style="steep"),
             P("box", "croisée", role="air", x=-8, y=1, z=-9, w=17, h=13, d=7),
             P("box", "croisée", role="air", x=-6, y=1, z=-11, w=13, h=13, d=11),
             P("tower", "flèche de la croisée", role="base", x=0, y=22, z=-6, r=2, h=4, style="cone+nodoor+plain"),
             P("tower", "abside", role="base", x=0, z=-21, r=6, h=12, style="dome+nodoor"),
             P("tower", "tour de façade", role="base", x=-7, z=16, r=3, h=24, style="cone+nodoor"),
             P("tower", "tour de façade", role="base", x=7, z=16, r=3, h=24, style="cone+nodoor"),
             P("box", "rosace", role="glass", x=-2, y=8, z=15, w=5, h=5, d=1),
             P("box", "portail", role="air", x=-1, y=1, z=15, w=3, h=4, d=1)]
    for z in range(-18, 14, 6):
        if -12 <= z <= 0:
            continue
        for x in (-9, 8):
            parts.append(P("box", "contrefort", role="accent", x=x, y=0, z=z, w=2, h=10, d=1))
    return parts + [P("lights", "lanternes", x=-12, z=17, w=25, d=7)]


def g_royal_palace():
    parts = [P("box", "terrasse", role="base", x=-31, y=0, z=-15, w=63, h=1, d=22),
             *house("corps de logis", 41, 13, 9, roof="hip", x=-20, z=-14, style="many"),
             P("room", "pavillon central", x=-6, z=-16, w=13, d=13, h=13, style="many+nodoor"),
             P("roof", "coupole", x=-6, y=14, z=-16, w=13, d=13, style="dome"),
             P("room", "avant-corps", x=-4, z=-4, w=9, d=4, h=10, style="many"),
             P("roof", "fronton", x=-4, y=11, z=-4, w=9, d=4, style="gable+x"),
             *house("aile", 11, 25, 9, roof="hip", x=-31, z=-14, style="many+dright"),
             *house("aile", 11, 25, 9, roof="hip", x=21, z=-14, style="many+dleft"),
             P("path", "grande allée", role="base", x=-2, z=8, w=5, d=30),
             P("pool", "grand bassin", x=-5, z=22, w=11, d=7)]
    for x, z in ((-18, 9), (8, 9), (-18, 22), (8, 22)):
        parts += [P("field", "parterre", x=x, z=z, w=11, d=10, style="flowers"),
                  P("pool", "bassin", x=x + 4, z=z + 4, w=3, d=3)]
    for z in (10, 16, 22, 28, 34):
        parts += [P("tree", "allée d'arbres", x=-24, z=z, h=6, r=2), P("tree", "allée d'arbres", x=24, z=z, h=6, r=2)]
    return parts + [P("fence", "grille d'honneur", role="iron_bars", x=-31, z=-15, w=63, d=54),
                    P("arch", "portail", role="accent", x=-3, z=38, w=7, h=6),
                    P("lights", "lanternes", x=-4, z=8, w=9, d=30),
                    P("flag", "drapeau", x=0, y=21, z=-10, h=6)]


def g_colosseum():
    parts = [P("tower", "mur extérieur", role="base", x=0, z=0, r=20, h=14, style="none+hollow+nodoor+striped")]
    for r, h in ((19, 11), (18, 9), (17, 7), (16, 5), (15, 3)):
        parts.append(P("tower", "gradins", role="accent", x=0, z=0, r=r, h=h, style="none+hollow+nodoor+plain"))
    parts += [P("path", "piste", x=-10, z=-7, w=21, d=15)]
    for dx, dz, w, d in ((-1, 14, 3, 7), (-1, -20, 3, 7), (14, -1, 7, 3), (-20, -1, 7, 3)):
        parts.append(P("box", "entrée voûtée", role="air", x=dx, y=1, z=dz, w=w, h=4, d=d))
    parts += [P("box", "loge d'honneur", role="accent", x=-3, y=6, z=-19, w=7, h=1, d=3)]
    for x, z in ((0, 20), (0, -20), (20, 0), (-20, 0), (14, 14), (-14, 14), (14, -14), (-14, -14)):
        parts.append(P("flag", "oriflamme", x=x, y=15, z=z, h=5))
    return parts + [P("lights", "lanternes", x=-22, z=-22, w=45, d=45)]


def g_harbor_town():
    parts = [P("deck", "quai", role="base", x=-30, z=0, w=61, d=5, style="norail"),
             P("deck", "jetée", x=-22, z=5, w=4, d=14), P("deck", "jetée", x=-2, z=5, w=4, d=12),
             P("deck", "digue", role="base", x=18, z=5, w=5, d=22, style="norail"),
             P("tower", "phare", x=20, y=0, z=29, r=3, h=18, style="lantern+striped"),
             P("ship", "navire marchand", x=-18, z=12, w=15, d=5, style="float"),
             P("ship", "navire de pêche", x=2, z=10, w=11, d=5, style="float"),
             *house("entrepôt", 13, 9, 6, x=-28, z=-11, roof="hip"),
             *house("entrepôt", 11, 9, 6, x=-13, z=-11, roof="hip"),
             P("room", "halle aux poissons", x=0, z=-9, w=11, d=8, h=4, style="open"),
             P("roof", "toit de la halle", x=0, y=5, z=-9, w=11, d=8),
             *house("capitainerie", 9, 9, 7, x=13, z=-11, roof="hip"),
             P("room", "tour de l'horloge", x=17, z=-15, w=5, d=5, h=14, style="nodoor"),
             P("roof", "toit de l'horloge", x=17, y=15, z=-15, w=5, d=5, style="steep"),
             P("path", "rue du port", x=-30, z=-2, w=61, d=2)]
    for x in (-27, -18, -9, 0, 9, 22):
        parts += house("maison de pêcheur", 7, 6, 4, x=x, z=-21, roof="steep")
    return parts + [P("box", "tonneaux", role="barrel", x=-8, y=1, z=1, w=3, h=1, d=1),
                    P("lights", "lanternes", x=-30, y=1, z=0, w=61, d=5),
                    P("lights", "lanternes", x=18, y=1, z=5, w=5, d=22)]


def g_monastery():
    parts = [P("enclosure", "mur d'enceinte", role="base", x=-22, z=-34, w=45, d=52, h=4),
             # cloister: four open galleries around a garden
             P("room", "galerie", x=-10, z=-10, w=21, d=3, h=3, style="open"),
             P("room", "galerie", x=-10, z=8, w=21, d=3, h=3, style="open"),
             P("room", "galerie", x=-10, z=-7, w=3, d=15, h=3, style="open"),
             P("room", "galerie", x=8, z=-7, w=3, d=15, h=3, style="open"),
             P("roof", "toit de galerie", x=-10, y=4, z=-10, w=21, d=3),
             P("roof", "toit de galerie", x=-10, y=4, z=8, w=21, d=3),
             P("roof", "toit de galerie", x=-10, y=4, z=-7, w=3, d=15),
             P("roof", "toit de galerie", x=8, y=4, z=-7, w=3, d=15),
             P("field", "jardin du cloître", x=-6, z=-6, w=13, d=5, style="flowers"),
             P("field", "jardin du cloître", x=-6, z=2, w=13, d=5, style="flowers"),
             P("well", "puits", x=-1, z=-1, w=3),
             # abbey church and bell tower (north)
             *house("église abbatiale", 21, 11, 10, roof="steep", x=-10, z=-24, style="hall+dback"),
             P("room", "clocher", x=12, z=-24, w=5, d=5, h=20, style="nodoor"),
             P("roof", "flèche du clocher", x=12, y=21, z=-24, w=5, d=5, style="steep"),
             *house("dortoir", 7, 21, 8, roof="steep", x=13, z=-10, style="dleft"),
             *house("réfectoire", 7, 15, 5, x=-19, z=-7, style="dright"),
             P("field", "potager", x=-19, z=-30, w=7, d=12, style="fence"),
             P("field", "potager", x=-19, z=10, w=9, d=6), P("field", "potager", x=13, z=13, w=8, d=4),
             P("arch", "porte du monastère", role="frame", x=-2, z=17, w=5, h=5),
             P("path", "allée", x=-1, z=11, w=3, d=7)]
    return parts + [P("lights", "lanternes", x=-11, z=-11, w=23, d=23)]


def g_campsite():
    return [P("room", "tente", x=-7, z=-3, w=5, d=4, h=2, style="open"),
            P("roof", "toile", role="colored_wool", x=-7, y=3, z=-3, w=5, d=4, style="tent"),
            P("room", "tente", x=3, z=-3, w=5, d=4, h=2, style="open"),
            P("roof", "toile", role="white_wool", x=3, y=3, z=-3, w=5, d=4, style="tent"),
            P("box", "banc", role="frame", x=-2, y=0, z=2, w=1, h=1, d=3),
            P("box", "banc", role="frame", x=2, y=0, z=2, w=1, h=1, d=3),
            P("box", "feu de camp", role="light", x=0, y=0, z=3, w=1, h=1, d=1),
            P("box", "réserve", role="barrel", x=-7, y=0, z=2, w=2, h=1, d=1)]


def g_fishing_hut():
    return house("cabane", 7, 5, 3, x=-3, z=-6) + [
        P("deck", "ponton", x=-1, z=-1, w=3, d=9), lamp(1, 7, y=1)]


def g_chapel():
    return [*house("chapelle", 7, 11, 6, roof="steep", x=-3, z=-6, style="hall"),
            P("room", "clocheton", x=-1, z=5, w=3, d=3, h=9),
            P("roof", "flèche du clocheton", x=-1, y=10, z=5, w=3, d=3, style="steep"),
            P("box", "passage", role="air", x=0, y=1, z=5, w=1, h=2, d=1), lamp(-3, 7)]


def g_forge():
    return [P("room", "atelier", x=-7, z=-3, w=7, d=6, h=3, style="open"),
            P("roof", "toit (atelier)", x=-7, y=4, z=-3, w=7, d=6),
            P("box", "foyer", role="base", x=-5, y=1, z=-3, w=3, h=1, d=1),
            P("box", "cheminée", role="base", x=-4, y=2, z=-3, w=1, h=7, d=1),
            *house("maison du forgeron", 7, 6, 4, x=2, z=-3), lamp(0, 4)]


def g_bandstand():
    return [P("box", "estrade", role="base", x=-4, y=0, z=-4, w=9, h=1, d=9),
            P("room", "kiosque", x=-3, y=1, z=-3, w=7, d=7, h=3, style="open"),
            P("roof", "toit (kiosque)", x=-3, y=5, z=-3, w=7, d=7, style="hip"),
            P("stairs", "marche", x=-1, y=0, z=5, w=3, h=1),
            P("field", "massif", x=-7, z=-7, w=2, d=15, style="flowers"),
            P("field", "massif", x=6, z=-7, w=2, d=15, style="flowers"),
            P("field", "massif", x=-5, z=-7, w=11, d=2, style="flowers"),
            lamp(-3, 6), lamp(3, 6)]


def g_shepherd_hut():
    return [*house("cabane du berger", 7, 5, 3, x=-3, z=-8),
            P("fence", "enclos", x=-8, z=-2, w=17, d=11),
            P("box", "foin", role="hay_block", x=-7, y=0, z=-1, w=2, h=2, d=2),
            P("tree", "chêne", x=7, z=-6, h=5, r=2), lamp(-5, -2)]


def _pts(points) -> str:
    """Style of a "blocks" part from a set of (x, y, z): runs along x written as ranges."""
    by = {}
    for x, y, z in set(points):
        by.setdefault((y, z), []).append(x)
    out = []
    for (y, z), xs in sorted(by.items()):
        xs.sort()
        start = prev = xs[0]
        for x in xs[1:] + [None]:
            if x is not None and x == prev + 1:
                prev = x
                continue
            out.append(f"{start}..{prev},{y},{z}" if prev > start else f"{start},{y},{z}")
            if x is not None:
                start = prev = x
    return " ".join(out)


def B(tag, role, points, x=0, y=0, z=0):
    return P("blocks", tag, role=role, x=x, y=y, z=z, style=_pts(points))


def g_tavern():
    # Ground floor in stone, upper floor in timber overhanging it by one block, on corbels.
    corbels = [(x, 3, -5) for x in range(-5, 6)] + [(x, 3, 5) for x in range(-5, 6)]
    return [P("room", "salle commune", role="base", x=-5, z=-4, w=11, d=9, h=4),
            P("room", "chambres", x=-6, y=4, z=-5, w=13, d=11, h=4, style="nodoor"),
            P("roof", "toit", x=-6, y=9, z=-5, w=13, d=11, style="steep"),
            P("blocks", "corbeaux", role="roof", style=" ".join(f"{x},3,-5:n^ {x},3,5:s^" for x in range(-5, 6))),
            P("box", "cheminée", role="base", x=-7, y=0, z=0, w=1, h=14, d=1),
            P("room", "écurie", role="frame", x=7, z=-3, w=5, d=7, h=3, style="open"),
            P("roof", "toit (écurie)", x=7, y=4, z=-3, w=5, d=7, style="hip"),
            B("enseigne", "fence", [(3, 3, 6), (3, 2, 6)]),
            B("tonneaux", "barrel", [(-4, 1, 6), (-3, 1, 6), (-4, 2, 6)]),
            P("path", "chemin", x=-1, z=5, w=3, d=6), lamp(-3, 9), lamp(3, 9)]


def g_library():
    shelves = [(x, y, z) for z in range(-7, 7, 3) for y in (1, 2, 3)
               for x in [*range(-5, -1), *range(2, 6)]]
    tables = [(0, 1, z) for z in range(-6, 6, 3)]
    chairs = " ".join(f"-1,1,{z}:w 1,1,{z}:e" for _, _, z in tables)
    return [P("room", "grande salle", role="base", x=-7, z=-10, w=15, d=21, h=9, style="hall+empty+many"),
            P("roof", "voûte", x=-7, y=10, z=-10, w=15, d=21, style="steep"),
            P("tower", "coupole de lecture", x=0, z=-15, r=4, h=10, style="dome"),
            B("rayonnages", "bookshelf", shelves), B("tables de lecture", "table", tables),
            P("blocks", "chaises", role="chair", style=chairs),
            B("entraits", "frame", [(x, 9, z) for x in range(-6, 7) for z in (-6, 0, 6)]),
            B("lustres", "lantern", [(0, 8, z) for z in (-6, 0, 6)]),
            P("stairs", "perron", x=-1, y=0, z=13, w=3, h=1),
            P("field", "jardin de lecture", x=-12, z=-6, w=4, d=13, style="flowers"),
            lamp(-3, 13), lamp(3, 13)]


def g_clock_tower():
    faces = []
    for k in range(-1, 2):
        for j in range(15, 18):
            faces += [(k, j, 4), (k, j, -4), (4, j, k), (-4, j, k)]
    hands = [(0, 16, 4), (0, 17, 4), (1, 16, 4), (0, 16, -4), (0, 17, -4), (-1, 16, -4),
             (4, 16, 0), (4, 17, 0), (4, 16, -1), (-4, 16, 0), (-4, 17, 0), (-4, 16, 1)]
    pins = [(x, y, z) for x in (-4, 4) for z in (-4, 4) for y in (20, 21)]
    return [P("room", "tour", role="base", x=-3, z=-3, w=7, d=7, h=19),
            P("roof", "flèche de cuivre", role="minecraft:oxidized_cut_copper", x=-4, y=20, z=-4, w=9, d=9, style="steep"),
            B("cadrans", "minecraft:white_concrete", faces), B("aiguilles", "minecraft:black_concrete", hands),
            B("pinacles", "minecraft:oxidized_copper", pins),
            B("galerie", "minecraft:oxidized_cut_copper", [(x, 19, z) for x in range(-4, 5) for z in (-4, 4)]
              + [(x, 19, z) for x in (-4, 4) for z in range(-3, 4)]),
            P("pool", "bassin", x=-3, z=7, w=7, d=5),
            P("path", "place", x=-6, z=4, w=13, d=2), lamp(-5, 6), lamp(5, 6)]


def g_market_street():
    parts = [P("path", "rue", x=-2, z=-22, w=5, d=45)]
    colors = ["red", "yellow", "lime", "light_blue", "orange", "magenta"]
    for i, z in enumerate((-20, -12, -4, 4, 12)):
        for side in (-1, 1):
            c = colors[(i * 2 + (side > 0)) % len(colors)]
            x0 = -11 if side < 0 else 4
            parts += house(f"boutique {i + 1}{'a' if side < 0 else 'b'}", 7, 7, 4, x=x0, z=z,
                           style="dright" if side < 0 else "dleft", roof="gable")
            ax = -4 if side < 0 else 3
            parts.append(B("auvent", f"minecraft:{c}_wool", [(ax, 4, zz) for zz in range(z, z + 7)]))
            parts.append(B("étal", "fence", [(ax, y, zz) for zz in (z, z + 6) for y in (1, 2, 3)]))
    parts += [P("well", "puits de la place", x=-1, z=20, w=3), lamp(-2, -21), lamp(2, -21), lamp(-2, 18), lamp(2, 18)]
    return parts


def _dragon():
    body, wings, dark, gold = set(), set(), set(), set()
    for x in range(-7, 9):  # body: a rounded barrel lying along x
        rr = 3.2 if -4 <= x <= 5 else 2.4
        for y in range(-3, 4):
            for z in range(-3, 4):
                if y * y + z * z <= rr * rr:
                    body.add((x, 9 + y, z))
    for i, x in enumerate(range(9, 25)):  # tail, thinner and lower
        r = max(0.6, 2.2 - i * 0.12)
        cz = round(3 * math.sin(i / 3))
        for y in range(-2, 3):
            for z in range(-2, 3):
                if y * y + z * z <= r * r:
                    body.add((x, 9 - i // 3 + y, cz + z))
    for i in range(9):  # neck rising to the head
        x, y = -8 - i // 2, 10 + i
        for dy in (0, 1):
            for dz in (-1, 0, 1):
                body.add((x, y + dy, dz))
    for x in range(-17, -11):  # head and jaw
        for y in range(18, 22):
            for z in range(-2, 3):
                if not (x < -15 and y == 21):
                    body.add((x, y, z))
    dark |= {(-14, 22, -2), (-14, 23, -2), (-14, 22, 2), (-14, 23, 2), (-13, 23, -2), (-13, 23, 2)}  # horns
    gold |= {(-15, 20, -3), (-15, 20, 3)}  # eyes
    for lx, lz in ((-5, -3), (-5, 3), (5, -3), (5, 3)):  # legs
        for y in range(3, 9):
            body.add((lx, y, lz))
    for side in (-1, 1):  # wings: membranes rising towards their tips
        for k in range(3, 18):
            z = side * k
            top = 10 + k // 2
            for x in range(-4, 5 - k // 3):
                if x >= -4 + k // 4:
                    wings.add((x, top - (x + 4) // 3, z))
            dark.add((-4 + k // 4, top + 1, z))
    body -= dark
    wings -= body
    return body, wings, dark, gold


def g_dragon_lair():
    body, wings, dark, gold = _dragon()
    mound = [(x, y, z) for y in range(0, 4) for x in range(-12, 14) for z in range(-8, 9)
             if (x / (13 - y * 2.5)) ** 2 + (z / (9 - y * 1.8)) ** 2 <= 1]
    hoard = [(x, 4, z) for x in range(-3, 4) for z in range(-2, 3) if (x + z) % 2 == 0]
    return [B("rocher", "minecraft:blackstone", mound),
            B("corps du dragon", "minecraft:red_nether_bricks", body),
            B("ailes", "minecraft:crimson_planks", wings), B("cornes et griffes", "minecraft:obsidian", dark),
            B("yeux", "minecraft:gold_block", gold), B("trésor", "minecraft:gold_block", hoard),
            P("tower", "tour en ruine", x=-26, z=10, r=3, h=12, style="crenel"),
            P("tower", "tour en ruine", x=24, z=-12, r=3, h=9, style="crenel"),
            P("path", "sentier", x=-24, z=4, w=2, d=10), lamp(-24, 4)]


def g_apiary():
    hives = [(x, 1, z) for x in (-6, -3, 3, 6) for z in (4, 8)]
    posts = [(x, 0, z) for x, _, z in hives]
    return [*house("miellerie", 7, 5, 3, x=-3, z=-6),
            B("poteaux", "fence", posts), B("ruches", "minecraft:beehive", hives),
            P("field", "fleurs", x=-9, z=2, w=19, d=9, style="flowers"),
            P("tree", "tilleul", x=10, z=-4, h=5, r=3), P("tree", "cerisier", x=-10, z=-4, h=5, r=3, style="cherry"),
            lamp(4, -2), lamp(-4, 0)]


def g_fountain_garden():
    hedge = [(x, 0, z) for x in range(-12, 13) for z in (-12, 12)] + \
            [(x, 0, z) for x in (-12, 12) for z in range(-11, 12)]
    hedge = [q for q in hedge if abs(q[0]) > 1 and abs(q[2]) > 1]
    benches = " ".join(f"{x},0,{z}:{f}" for x, z, f in ((-5, -2, "n"), (5, -2, "n"), (-5, 2, "s"), (5, 2, "s")))
    return [P("path", "allée", x=-1, z=-12, w=3, d=25), P("path", "allée", x=-12, z=-1, w=25, d=3),
            P("pool", "bassin", x=-3, z=-3, w=7, d=7),
            B("vasque", "accent", [(0, y, 0) for y in range(0, 3)] + [(x, 3, z) for x in (-1, 0, 1) for z in (-1, 0, 1)]),
            B("jet d'eau", "water", [(0, 4, 0)]),
            B("haies", "minecraft:oak_leaves", hedge + [(x, 1, z) for x, _, z in hedge if (x + z) % 4 == 0]),
            *[P("field", "massif", x=x, z=z, w=8, d=8, style="flowers") for x in (-11, 4) for z in (-11, 4)],
            P("blocks", "bancs", role="chair", style=benches),
            lamp(-2, -12), lamp(2, -12), lamp(-2, 12), lamp(2, 12)]


def g_floating_island():
    top = 24
    grass, dirt, stone, ores = set(), set(), set(), set()
    for k in range(0, 12):
        r = 10 - k * 0.85
        for x in range(-11, 12):
            for z in range(-11, 12):
                d = math.hypot(x, z * 1.15) + 0.6 * math.sin(x * 1.7 + z)
                if d <= r:
                    q = (x, top - k, z)
                    (grass if k == 0 else dirt if k < 3 else ores if (x * 7 + z * 3 + k) % 17 == 0 else stone).add(q)
    fall = [(9, y, 0) for y in range(1, top)]
    stone -= {(9, y, 0) for y in range(top)}
    return [B("dessus de l'île", "minecraft:grass_block", grass), B("terre", "minecraft:dirt", dirt),
            B("roche", "minecraft:stone", stone), B("filons", "minecraft:iron_ore", ores),
            *house("refuge", 7, 5, 3, x=-4, z=-3, y=top),
            P("tree", "chêne", x=4, y=top + 1, z=-5, h=5, r=3),
            B("cascade", "water", fall),
            P("pool", "bassin de la cascade", x=6, z=-3, w=7, d=7),
            B("ruine", "minecraft:mossy_cobblestone", [(x, y, z) for x, z in ((-6, 6), (-6, 10), (-2, 10)) for y in range(0, 3)]),
            P("path", "sentier", x=-4, z=-2, w=1, d=12)]


def g_serpent_skeleton():
    spine, ribs, skull = set(), set(), set()
    for i, x in enumerate(range(-30, 26)):
        z = round(6 * math.sin(i / 6))
        y = 1 + round(2 * math.sin(i / 4))
        for dz in (0, 1):
            spine.add((x, y, z + dz))
        for dy in range(0, y):
            if i % 9 == 0:
                spine.add((x, dy, z))
        if i % 3 == 0 and i < 48:  # ribs arching over the spine
            ry = 5 - i // 16
            for t in range(-ry, ry + 1):
                h = y + round(math.sqrt(max(0, ry * ry - t * t)) * 0.9)
                ribs.add((x, max(0, h - ry + 1), z + t + (1 if t > 0 else 0)))
    for x in range(26, 33):  # skull
        for y in range(0, 6):
            for z in range(-3, 4):
                if (x - 29) ** 2 / 12 + (y - 2) ** 2 / 7 + z * z / 9 <= 1:
                    skull.add((x, y, z))
    # keep only the rib blocks joined to the spine
    keep, todo = set(spine), list(spine)
    while todo:
        x, y, z = todo.pop()
        for n in ((x + a, y + b, z + c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)):
            if n in ribs and n not in keep:
                keep.add(n)
                todo.append(n)
    ribs &= keep
    eyes = [(31, 3, -2), (31, 3, 2)]
    skull -= set(eyes)
    return [B("vertèbres", "minecraft:bone_block", spine), B("côtes", "minecraft:bone_block", ribs),
            B("crâne", "minecraft:bone_block", skull), B("orbites", "air", eyes),
            P("room", "tente des fouilles", role="white_wool", x=-14, z=10, w=7, d=5, h=3, style="open"),
            P("roof", "toile", x=-14, y=4, z=10, w=7, d=5, style="tent"),
            P("path", "passerelle", x=-20, z=-2, w=2, d=12), lamp(-12, 12), lamp(-8, 12)]


def g_generic():
    return house("maison", 9, 7, 4) + [P("path", "chemin", x=0, z=4, w=1, d=4)]


GENERATORS = {k[2:]: v for k, v in globals().items() if k.startswith("g_") and callable(v)}
ANCHOR = {"harbor": "water", "pirate_cove": "water", "underwater_base": "seabed", "stilt_house": "water_or_ground"}
NO_LEVEL = {"mine_entrance", "cliff_dwelling", "dam", "bridge"}
SITE_AWARE = {"bridge"}  # generators that take the site (span and axis of a crossing)
PIERS = {"bridge"}       # columns standing in water are founded solid, not on pilings
FACE_DOWNHILL = {"mine_entrance", "cliff_dwelling"}


# ---------------------------------------------------------------- placement on the terrain

def _cell_of(a, wx: int, wz: int):
    area = a.area
    i, j = (wx - area.x0) // 4, (wz - area.z0) // 4
    if 0 <= i < area.size and 0 <= j < area.size:
        return j * area.size + i
    return None


def _ground(a, k) -> tuple[int, bool]:
    """(surface height, is water) of a 4×4 cell."""
    h = round(a.area.heights[k])
    name = world.biome_name(a.mc, a.area.biomes[k])
    return h, is_water(name) or h < world.SEA_LEVEL - 1


def _rotate(x: int, z: int, rot: int) -> tuple[int, int]:
    """Quarter turns: the local front (+z, south) faces south, west, north, east for rot 0..3."""
    return ((x, z), (-z, x), (-x, -z), (z, -x))[rot % 4]


def rot_towards(vx: float, vz: float) -> int:
    if abs(vx) < 1e-6 and abs(vz) < 1e-6:
        return 0
    if abs(vz) >= abs(vx):
        return 0 if vz > 0 else 2
    return 3 if vx > 0 else 1


def front_rotation(a, build_id: str, faces_water: bool, sx: int, sz: int) -> int:
    """Face the water for waterside builds, downhill for builds dug into a slope, else the player."""
    area = a.area
    ci, cj = (sx - area.x0) // 4, (sz - area.z0) // 4
    if faces_water or build_id in FACE_DOWNHILL:
        vx = vz = 0.0
        hc = area.heights[cj * area.size + ci] if 0 <= ci < area.size and 0 <= cj < area.size else 64
        for dj in range(-7, 8):
            for di in range(-7, 8):
                i, j = ci + di, cj + dj
                if (di or dj) and 0 <= i < area.size and 0 <= j < area.size:
                    k = j * area.size + i
                    dist = math.hypot(di, dj)
                    if faces_water:
                        if _ground(a, k)[1]:
                            vx += di / dist ** 2
                            vz += dj / dist ** 2
                    else:
                        drop = hc - area.heights[k]
                        vx += di / dist * drop
                        vz += dj / dist * drop
        if vx or vz:
            return rot_towards(vx, vz)
    dx, dz = a.x - sx, a.z - sz
    return rot_towards(dx, dz) if math.hypot(dx, dz) > 10 else 0


def model_for(build, a, site) -> dict:
    gen = GENERATORS.get(build.id, g_generic)
    if build.id in SITE_AWARE:
        parts = gen(site)
        # a bridge runs along its local z axis: across the gap the site found
        rot = 1 if getattr(site, "axis", "") == "x" else 0
    else:
        parts = gen()
        rot = front_rotation(a, build.id, build.faces_water, site.x, site.z)
    return {"parts": parts, "rot": rot, "anchor": ANCHOR.get(build.id, "ground"),
            "level": build.id not in NO_LEVEL, "piers": build.id in PIERS, "x": site.x, "z": site.z}


def clean_model(m: dict) -> dict:
    parts = [p for p in (normalize(q) for q in (m.get("parts") or [])[:MAX_PARTS]) if p]
    return {"parts": parts or g_generic(), "rot": int(m.get("rot") or 0) % 4,
            "anchor": m.get("anchor") if m.get("anchor") in ("ground", "water", "seabed", "water_or_ground") else "ground",
            "level": bool(m.get("level", True)), "piers": bool(m.get("piers")),
            "x": int(m.get("x") or 0), "z": int(m.get("z") or 0)}


def _rot_form(f: int, rot: int) -> int:
    """A stair turns with the build: its raised quarters move with the rotation."""
    if not f & STAIR or not rot % 4:
        return f
    mask = 0
    for bit, (qx, qz) in QUARTERS.items():
        if f & bit:
            mask |= QBIT[_rotate(qx, qz, rot)]
    return (f & ~15) | mask


def _block(key: str, palette: dict) -> dict | None:
    """Palette entry of a role, or the same for a block given by its id."""
    if key in palette:
        return palette[key]
    if RAW.match(key):
        block = key.removeprefix("minecraft:")
        name, color = palettes.block_info(block)
        return {"id": key, "name": name, "color": color}
    return None


def _variants(key: str, palette: dict) -> dict:
    b = _block(key, palette)
    return textures.variants(b["id"].removeprefix("minecraft:")) if b and key not in FIXED else {}


def realize(a, model: dict, palette: list[dict], with_voxels: bool = True) -> dict:
    """Blocks of the model set on the terrain, with counts and what the 3D view needs."""
    vx = voxelize(model["parts"])
    rot, ox, oz = model["rot"], model["x"], model["z"]
    pal = {p["role"]: p for p in palette}
    world_vox: dict[tuple[int, int, int], str] = {}
    forms: dict[tuple[int, int, int], int] = {}
    floating = set()
    var = {k: _variants(k, pal) for k in set(vx.v.values())}
    for (x, y, z), key in vx.v.items():
        rx, rz = _rotate(x, z, rot)
        f = vx.f.get((x, y, z), FULL)
        if f:
            if ("stair" if f & STAIR else "slab") in var[key] or key == "chair":
                forms[(rx, y, rz)] = _rot_form(f & ~DECO, rot)
            elif f & DECO:
                continue  # a detail this block cannot make (no stairs in terracotta…)
        world_vox[(rx, y, rz)] = key
        if (x, y, z) in vx.floating:
            floating.add((rx, y, rz))

    # Columns standing on the ground (lowest block at local y <= 0, not floating).
    lowest: dict[tuple[int, int], int] = {}
    for (x, y, z) in world_vox:
        if (x, y, z) in floating:
            continue
        if y < lowest.get((x, z), 10 ** 6):
            lowest[(x, z)] = y
    ground_cols = {c: y for c, y in lowest.items() if y <= 0}
    cells: dict[int, tuple[int, bool]] = {}
    for (x, z) in ground_cols:
        k = _cell_of(a, ox + x, oz + z)
        if k is not None and k not in cells:
            cells[k] = _ground(a, k)
    land = [h for h, wet in cells.values() if not wet]
    anchor = model["anchor"]
    if anchor == "water_or_ground":
        anchor = "water" if len(land) < len(cells) / 2 else "ground"
    if anchor == "water":
        y0 = world.SEA_LEVEL
    elif anchor == "seabed":
        y0 = round(statistics.median([h for h, _ in cells.values()])) if cells else world.SEA_LEVEL - 10
    else:
        y0 = max(world.SEA_LEVEL, round(statistics.median(land))) if land else world.SEA_LEVEL

    # Foundations on land, pilings every 3 blocks in water, down to the ground.
    supports = 0
    for (x, z), ly in ground_cols.items():
        k = _cell_of(a, ox + x, oz + z)
        if k is None:
            continue
        h, wet = cells[k]
        top = y0 + ly - 1
        if h > top:
            continue
        piers = model.get("piers")
        if wet and anchor != "seabed" and not piers and not ((ox + x) % 3 == 0 and (oz + z) % 3 == 0):
            continue
        key = "frame" if wet and not piers else "base"
        for wy in range(max(h, top - 48), top + 1):
            world_vox[(x, wy - y0, z)] = key
            forms.pop((x, wy - y0, z), None)
            supports += 1

    counts: dict[str, int] = {}
    for pos, key in world_vox.items():
        f = forms.get(pos)
        c = key if not f or key in FIXED else f"{key}/stair" if f & STAIR else f"{key}/slab"
        counts[c] = counts.get(c, 0) + 1

    out = {"origin": {"x": ox, "y": y0, "z": oz}, "counts": counts, "supports": supports,
           "level": {"y": y0, "cells": sorted(cells)} if model.get("level", True) and anchor != "seabed" else None}
    xs = [p[0] for p in world_vox] or [0]
    ys = [p[1] for p in world_vox] or [0]
    zs = [p[2] for p in world_vox] or [0]
    out["bounds"] = {"x0": min(xs), "x1": max(xs), "y0": min(ys), "y1": max(ys), "z0": min(zs), "z1": max(zs)}
    if with_voxels:
        out["materials"], out["voxels"] = _render_payload(world_vox, forms, pal)
        out["cuts"] = _cuts(model["parts"])
    return out


def _cuts(parts: list[dict]) -> list[int]:
    """Heights at which the 3D view cuts the build to show a floor: 3 blocks above each floor
    of the closed rooms (their furniture and the bottom of their windows stay)."""
    cuts = set()
    for p in parts:
        p = normalize(p)
        if not p:
            continue
        st = _tokens(p)
        if p["kind"] == "tower":  # floors every 5 blocks, like _tower
            y0, h = p["y"], max(3, p["h"] or 10)
            floors = [y0] if "hollow" in st else [y0, *range(y0 + 5, y0 + h - 1, 5)]
            cuts.update(fy + 3 for fy in floors)
            continue
        if p["kind"] == "mushroom" and max(3, p["r"] or 5) >= 6:  # wide stems are hollow houses
            cuts.add(p["y"] + 3)
            continue
        if p["kind"] != "room" or "open" in st:
            continue
        y0, h = p["y"], max(2, p["h"])
        for fy in [y0] + ([] if "hall" in st else list(range(y0 + 4, y0 + h - 1, 4))):
            cuts.add(fy + 3)
    return sorted(cuts)


def _material_info(key: str, palette: dict) -> dict:
    if key in FIXED:
        bid, name, color, alpha, shape, _ = FIXED[key]
        return {"key": key, "id": bid, "name": name, "color": color, "alpha": alpha, "shape": shape,
                "tex": textures.FIXED_TEX.get(key)}
    b = _block(key, palette) or {"id": "", "name": key, "color": "#999999"}
    block = b["id"].removeprefix("minecraft:")
    shape, tex = textures.shape_of(block) if block else ("cube", None)
    glassy = ("glass" in block and shape == "cube") or block == "ice"
    return {"key": key, "id": b["id"], "name": b["name"], "color": b["color"],
            "alpha": 0.45 if glassy else 1.0, "shape": shape, "tex": tex}


def _render_payload(world_vox, forms, palette):
    """Visible blocks grouped by material, 4 numbers each: x, y, z (from the origin) and form."""
    info = {k: _material_info(k, palette) for k in set(world_vox.values())}
    opaque = {k for k, m in info.items() if m["alpha"] >= 1 and m["shape"] == "cube"
              and not (m["tex"] or {}).get("cutout")}
    solid = {pos for pos, k in world_vox.items() if k in opaque and pos not in forms}
    groups: dict[str, list[int]] = {}
    for (x, y, z), key in world_vox.items():
        if (x, y, z) in solid and all(n in solid for n in ((x + 1, y, z), (x - 1, y, z), (x, y + 1, z),
                                                          (x, y - 1, z), (x, y, z + 1), (x, y, z - 1))):
            continue  # hidden inside
        groups.setdefault(key, []).extend((x, y, z, forms.get((x, y, z), FULL)))
    keys = sorted(groups)
    return [info[k] for k in keys], [groups[k] for k in keys]


def materials_from_counts(counts: dict[str, int], palette_rows: list[dict], extras: list[dict]) -> list[dict]:
    """Shopping list: construction blocks counted on the model, then the objects to bring."""
    palette = {p["role"]: p for p in palette_rows}
    rows: dict[str, dict] = {}
    for ckey, n in counts.items():
        key, _, form = ckey.partition("/")
        hint = ""
        if key in FIXED:
            bid, name, color, _, _, per = FIXED[key]
            if not per:
                continue
            n = math.ceil(n / per)
            rid, stack, roles = bid or name, 64, []
        else:
            b = _block(key, palette)
            if not b:
                continue
            bid, name, color, rid, stack, roles = b["id"], b["name"], b["color"], b["id"], 64, \
                [b.get("role_label")] if b.get("role_label") else []
            if bid.endswith("_door"):
                n = math.ceil(n / 2)
            vid = textures.variants(bid.removeprefix("minecraft:")).get(form) if form else None
            if vid:
                bid, rid, name = vid, vid, textures.variant_name(b["name"], form)
                hint = "6 blocs → 4 escaliers à l'établi" if form == "stair" else "3 blocs → 6 dalles à l'établi"
        row = rows.setdefault(rid, {"id": bid, "name": name, "color": color, "count": 0, "stack": stack,
                                    "group": "construction", "roles": [], "hint": hint})
        row["count"] += n
        for r in roles:
            if r not in row["roles"]:
                row["roles"].append(r)
    out = sorted(rows.values(), key=lambda r: -r["count"])
    counted = {g for r in out for g in _kinds(r["id"], r["name"])}
    for e in extras:
        if e.get("group") == "construction":
            continue
        if _kinds(e.get("id") or "", e.get("name") or "") & counted:
            continue  # already counted on the model (doors, fences, panes…)
        out.append(dict(e))
    return out


# Families of objects that the model counts, whatever their exact block id.
KIND_WORDS = {
    "door": ("_door", "porte"), "fence": ("_fence", "barrière"), "pane": ("glass_pane", "vitre"),
    "glass": ("minecraft:glass ", "verre "), "rail": ("minecraft:rail", "rails"),
    "wool": ("_wool", "laine"), "obsidian": ("obsidian", "obsidienne"), "hay": ("hay_block", "foin"),
    "ladder": ("ladder", "échelle"), "scaffolding": ("scaffolding", "échafaudage"),
    "bars": ("iron_bars", "barreaux"), "copper": ("copper_block", "cuivre"), "barrel": ("barrel", "tonneau"),
    "bed": ("_bed",), "furnace": ("minecraft:furnace", "fourneau"), "crafting": ("crafting_table", "établi"),
    "bookshelf": ("bookshelf", "bibliothèque"), "lantern": ("minecraft:lantern", "lanterne"),
}


def _kinds(bid: str, name: str) -> set[str]:
    s = (bid + " " + name + " ").lower()
    return {k for k, words in KIND_WORDS.items() if any(w in s for w in words)}


def part_schema() -> dict:
    """JSON schema of one part, for Claude's structured outputs (every field required)."""
    props = {
        "kind": {"type": "string", "enum": list(KINDS)},
        "tag": {"type": "string", "description": "nom court en français : « tour », « cheminée »…"},
        "role": {"type": "string", "description": "rôle de la palette, matériau fixe, « air », "
                 "ou n'importe quel bloc du jeu par son identifiant (minecraft:polished_blackstone…)"},
        **{k: {"type": "integer"} for k in ("x", "y", "z", "w", "h", "d", "r")},
        "style": {"type": "string"},
    }
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def parts_doc() -> str:
    roles = ", ".join(ROLES)
    fixed = ", ".join(k for k in FIXED)
    kinds = "\n".join(f"- {k} : {v}" for k, v in KINDS.items())
    return f"""Repère local : x vers l'est, y vers le haut, z vers le sud ; origine au sol à l'emplacement choisi ;
la façade (porte) est côté +z. y = 0 est le premier bloc au-dessus du sol ; fondations et pilotis sont ajoutés
automatiquement jusqu'au terrain. Pour les parties rectangulaires, x et z sont le coin nord-ouest ; pour les
parties rondes (tower, mushroom, tree), x et z sont le centre. Champs inutiles : 0 ou "".
Matériau (champ role) : un rôle de la palette ({roles}), un matériau fixe ({fixed}), « air » pour creuser,
ou N'IMPORTE QUEL bloc du jeu par son identifiant exact (minecraft:chiseled_stone_bricks, minecraft:oxidized_cut_copper,
minecraft:cyan_stained_glass_pane, minecraft:spruce_fence, minecraft:red_carpet, minecraft:lantern, minecraft:torch…).
Les rôles gardent le build cohérent avec la palette ; les identifiants servent aux touches de matière et aux détails.
Escaliers et dalles sont posés automatiquement sur les volumes (pentes des toits, cônes, corniches, appuis de
fenêtre, marches, auvents) ; pour en placer ailleurs, utilisez une partie blocks avec le bloc de base
(minecraft:oak_planks, minecraft:stone_bricks…) et la forme (n/s/e/w, slab, top).
Les pièces fermées sont meublées automatiquement (style empty pour l'éviter).
Composez les volumes avec les types simples, puis donnez du caractère avec des parties blocks : statues,
gargouilles, vitraux, piliers sculptés, frises, enseignes, jardins, mobilier sur mesure… Ce sont ces détails
qui font un beau build.
Types :
{kinds}
Restez dans un rayon de 40 blocs et sous y = 60 ; 6 à 60 parties."""

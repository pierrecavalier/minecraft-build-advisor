"""Block faces and textures for the 3D preview, and their stair / slab variants.

The textures themselves belong to Mojang: they are never shipped with this project. The
server reads them from the player's own copy of the game (a client .jar), or from a
resource pack, found in this order:

1. the MC_TEXTURES environment variable (a .jar, a .zip or a folder holding assets/);
2. the textures/ folder of the project (resource packs first, then .jar files);
3. .cache/, where `python -m app.textures --download` puts the official client;
4. the usual launcher folders (.minecraft, Prism Launcher, MultiMC, Flatpak…).

Without any of them, the browser draws simple generated textures instead.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
NAME = re.compile(r"^[a-z0-9_]{1,64}$")

# ---------------------------------------------------------------- faces of each block

WOODS = ("oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "mangrove", "cherry", "pale_oak")

# block -> (top, side, bottom) texture names; a block missing here uses its own name on all faces
FACES: dict[str, tuple[str, str, str]] = {
    "sandstone": ("sandstone_top", "sandstone", "sandstone_bottom"),
    "smooth_sandstone": ("sandstone_top", "sandstone_top", "sandstone_top"),
    "cut_sandstone": ("sandstone_top", "cut_sandstone", "sandstone_top"),
    "cut_red_sandstone": ("red_sandstone_top", "cut_red_sandstone", "red_sandstone_top"),
    "hay_block": ("hay_block_top", "hay_block_side", "hay_block_top"),
    "barrel": ("barrel_top", "barrel_side", "barrel_bottom"),
    "mycelium": ("mycelium_top", "mycelium_side", "dirt"),
    "snow_block": ("snow", "snow", "snow"),
    "scaffolding": ("scaffolding_top", "scaffolding_side", "scaffolding_bottom"),
    "dirt_path": ("dirt_path_top", "dirt_path_side", "dirt"),
    "grass_block": ("grass_block_top", "@grass_side", "dirt"),
    "smooth_stone": ("smooth_stone", "smooth_stone_slab_side", "smooth_stone"),
    "glass_pane": ("glass_pane_top", "glass", "glass_pane_top"),
}
for _w in WOODS:
    FACES[f"{_w}_log"] = (f"{_w}_log_top", f"{_w}_log", f"{_w}_log_top")
    FACES[f"stripped_{_w}_log"] = (f"stripped_{_w}_log_top", f"stripped_{_w}_log", f"stripped_{_w}_log_top")
FACES["mushroom_stem"] = ("mushroom_block_inside", "mushroom_stem", "mushroom_block_inside")

# Grey textures that the game colours by biome; here, one plain colour each.
TINT = {
    "oak_leaves": "#59ae30", "spruce_leaves": "#619961", "birch_leaves": "#80a755", "jungle_leaves": "#30bb0b",
    "acacia_leaves": "#77ab2f", "dark_oak_leaves": "#59ae30", "mangrove_leaves": "#8db127",
    "grass_block_top": "#91bd59", "water_still": "#3f76e4",
}
# Holes in the texture (drawn as cut-outs): leaves, glass, bars, ladders, plants…
CUTOUT_WORDS = ("leaves", "glass", "iron_bars", "ladder", "rail", "scaffolding", "door", "wheat", "poppy",
                "dandelion", "cornflower", "allium", "oxeye_daisy", "azure_bluet", "short_grass")
# Seen through (drawn translucent).
TRANSLUCENT = {"ice", "water_still", "nether_portal"}
GLOW = {"sea_lantern", "shroomlight", "lantern", "soul_lantern", "glowstone", "nether_portal"}
FLOWERS = ("poppy", "dandelion", "cornflower", "allium", "oxeye_daisy", "azure_bluet")


def faces(block: str) -> dict:
    """Texture info of a block (name without "minecraft:") for the browser."""
    top, side, bottom = FACES.get(block, (block, block, block))
    info = {"top": top, "side": side, "bottom": bottom}
    if block in TINT:
        info["tint"] = TINT[block]
    elif top in TINT:  # only the top is a grey texture coloured by the biome (grass block)
        info["tint"], info["tint_top"] = TINT[top], True
    if any(w in block for w in CUTOUT_WORDS):
        info["cutout"] = True
    if block in TRANSLUCENT:
        info["translucent"] = True
    if block in GLOW:
        info["glow"] = True
    if block.endswith("_log") or block in ("hay_block", "barrel"):
        info["axis"] = True  # oriented like a log: rings on the end faces
    return info


# Fixed materials of the models (see models.FIXED) -> what they look like.
FIXED_TEX = {
    "glass": faces("glass"), "glass_pane": faces("glass_pane"),
    "door": {"top": "spruce_door_top", "side": "spruce_door_bottom", "bottom": "spruce_door_bottom", "cutout": True},
    "fence": faces("oak_planks"), "iron_bars": {**faces("iron_bars"), "cutout": True},
    "ladder": {**faces("ladder"), "cutout": True}, "scaffolding": faces("scaffolding"),
    "rail": {**faces("rail"), "cutout": True}, "white_wool": faces("white_wool"),
    "colored_wool": faces("red_wool"), "obsidian": faces("obsidian"), "hay_block": faces("hay_block"),
    "copper": faces("copper_block"), "barrel": faces("barrel"), "leaves_built": faces("oak_leaves"),
    "water": faces("water_still"), "portal": faces("nether_portal"),
    "crops": {"top": "wheat_stage7", "side": "wheat_stage7", "bottom": "farmland_moist", "cutout": True},
    "flowers": {"top": "poppy", "side": "poppy", "bottom": "dirt", "cutout": True, "plants": list(FLOWERS)},
    "dirt_path": faces("dirt_path"), "log": faces("oak_log"), "leaves": faces("oak_leaves"),
    "leaves_pink": faces("cherry_leaves"), "stack_log": faces("oak_log"),
    "log_spruce": faces("spruce_log"), "leaves_spruce": faces("spruce_leaves"),
    "bed": faces("red_wool"), "bed_head": faces("white_wool"),
    "crafting_table": {"top": "crafting_table_top", "side": "crafting_table_front", "bottom": "oak_planks"},
    "furnace": {"top": "furnace_top", "side": "furnace_front", "bottom": "furnace_top"},
    "bookshelf": {"top": "oak_planks", "side": "bookshelf", "bottom": "oak_planks"},
    "table": faces("oak_planks"), "chair": faces("oak_planks"), "lantern": faces("lantern"),
    "carpet": faces("red_wool"),
    "log_jungle": faces("jungle_log"), "leaves_jungle": faces("jungle_leaves"), "log_cherry": faces("cherry_log"),
}

# ---------------------------------------------------------------- stairs and slabs

# Blocks that have stairs and/or slabs, with the id prefix of those variants.
_BOTH = {
    "cobblestone": "cobblestone", "mossy_cobblestone": "mossy_cobblestone", "stone": "stone",
    "stone_bricks": "stone_brick", "mossy_stone_bricks": "mossy_stone_brick", "polished_andesite": "polished_andesite",
    "cobbled_deepslate": "cobbled_deepslate", "deepslate_bricks": "deepslate_brick", "deepslate_tiles": "deepslate_tile",
    "tuff_bricks": "tuff_brick", "polished_blackstone_bricks": "polished_blackstone_brick",
    "resin_bricks": "resin_brick", "mud_bricks": "mud_brick", "sandstone": "sandstone",
    "smooth_sandstone": "smooth_sandstone", "prismarine": "prismarine", "prismarine_bricks": "prismarine_brick",
    "dark_prismarine": "dark_prismarine", "weathered_cut_copper": "weathered_cut_copper",
    "bamboo_planks": "bamboo", **{f"{w}_planks": w for w in WOODS},
}
_SLAB_ONLY = {"cut_sandstone": "cut_sandstone", "cut_red_sandstone": "cut_red_sandstone"}


# More blocks with stairs and slabs (any block id can be used by Claude's models).
_BOTH.update({
    "bricks": "brick", "nether_bricks": "nether_brick", "red_nether_bricks": "red_nether_brick",
    "end_stone_bricks": "end_stone_brick", "quartz_block": "quartz", "smooth_quartz": "smooth_quartz",
    "purpur_block": "purpur", "red_sandstone": "red_sandstone", "smooth_red_sandstone": "smooth_red_sandstone",
    "granite": "granite", "polished_granite": "polished_granite", "diorite": "diorite",
    "polished_diorite": "polished_diorite", "andesite": "andesite", "blackstone": "blackstone",
    "polished_blackstone": "polished_blackstone", "polished_deepslate": "polished_deepslate",
    "tuff": "tuff", "polished_tuff": "polished_tuff", "mossy_cobblestone": "mossy_cobblestone",
    "cut_copper": "cut_copper", "exposed_cut_copper": "exposed_cut_copper", "oxidized_cut_copper": "oxidized_cut_copper",
    "waxed_cut_copper": "waxed_cut_copper", "waxed_weathered_cut_copper": "waxed_weathered_cut_copper",
    "waxed_oxidized_cut_copper": "waxed_oxidized_cut_copper", "crimson_planks": "crimson", "warped_planks": "warped",
    "bamboo_mosaic": "bamboo_mosaic", "stone_bricks": "stone_brick",
})
_SLAB_ONLY.update({"smooth_stone": "smooth_stone", "petrified_oak": "petrified_oak"})
# stairs / slab id -> the block they are made of
_BASE = {f"{v}_{f}": k for k, v in _BOTH.items() for f in ("stairs", "slab")}
_BASE.update({f"{v}_slab": k for k, v in _SLAB_ONLY.items()})


def variants(block: str) -> dict[str, str]:
    """{"stair": id, "slab": id} for the variants that exist (empty for most other blocks)."""
    out = {}
    if block in _BOTH:
        out["stair"] = f"minecraft:{_BOTH[block]}_stairs"
        out["slab"] = f"minecraft:{_BOTH[block]}_slab"
    elif block in _SLAB_ONLY:
        out["slab"] = f"minecraft:{_SLAB_ONLY[block]}_slab"
    return out


_known: dict[str, bool] = {}


def exists(name: str) -> bool:
    """Is there a texture of this name in the player's copy of the game?"""
    if name not in _known:
        _known[name] = read(name) is not None
    return _known[name]


def _guess(block: str) -> dict:
    """Faces of a block not in FACES, from the texture names the game uses (_top, _side, _front…)."""
    if not sources() or exists(block) or block in FACES:
        return faces(block)
    side = next((block + s for s in ("_side", "_front", "_0") if exists(block + s)), block)
    top = next((block + s for s in ("_top", "_end") if exists(block + s)), side)
    bottom = block + "_bottom" if exists(block + "_bottom") else top
    info = faces(block)
    info.update(top=top, side=side, bottom=bottom)
    return info


PLANT_WORDS = ("_sapling", "torch", "flower", "tulip", "orchid", "lily_of", "rose_bush", "lilac", "peony",
               "short_grass", "fern", "sweet_berry", "_mushroom", "wheat", "carrots", "potatoes", "beetroots",
               "dead_bush", "sugar_cane", "bamboo", "poppy", "dandelion", "cornflower", "allium", "bluet",
               "daisy", "wither_rose", "pitcher_plant", "torchflower")


def shape_of(block: str) -> tuple[str, dict]:
    """How the 3D view draws a block given by its id (Claude's models): shape and textures."""
    if block in _BASE:  # stairs or slab named directly: drawn as their block
        return "cube", _guess(_BASE[block])
    if block.endswith("_fence") or block.endswith("_wall"):
        base = block.rsplit("_", 1)[0]
        base = base + "_planks" if base in WOODS or base in ("crimson", "warped", "bamboo") else base
        base = base.replace("_brick", "_bricks") if base.endswith("_brick") else base
        return "post", _guess(base)
    if block.endswith("_pane") or block == "iron_bars":
        glass = block.removesuffix("_pane")
        return "pane", {**faces(glass), "cutout": True}
    if block.endswith("_door"):
        return "door", {"top": block + "_top", "side": block + "_bottom", "bottom": block + "_bottom", "cutout": True}
    if block == "ladder":
        return "ladder", {**faces("ladder"), "cutout": True}
    if block.endswith("_carpet"):
        return "flat", faces(block.removesuffix("_carpet") + "_wool")
    if block.endswith("rail"):
        return "flat", {**faces(block), "cutout": True}
    if block in ("lantern", "soul_lantern"):
        return "lantern", faces(block)
    if block.endswith("_wall_torch"):
        block = block.replace("_wall_torch", "_torch").replace("wall_torch", "torch")
    if any(w in block for w in PLANT_WORDS) and not block.endswith(("_block", "_planks", "_stem", "_log")):
        tex = block.removeprefix("potted_")
        tex = {"sweet_berry_bush": "sweet_berry_bush_stage3", "wheat": "wheat_stage7", "carrots": "carrots_stage3",
               "potatoes": "potatoes_stage3", "beetroots": "beetroots_stage3", "rose_bush": "rose_bush_top",
               "lilac": "lilac_top", "peony": "peony_top", "bamboo": "bamboo_stalk"}.get(tex, tex)
        return "plant", {"top": tex, "side": tex, "bottom": None, "cutout": True}
    return "cube", _guess(block)


def variant_name(block_name: str, form: str) -> str:
    """French name of the stairs / slab made of a block: « Planches de chêne » -> « Escalier en chêne »."""
    base = re.sub(r"^Planches (de |d')", "", block_name)
    base = base[0].lower() + base[1:] if base else base
    return ("Escalier en " if form == "stair" else "Dalle en ") + base


# ---------------------------------------------------------------- where the textures come from

_lock = threading.Lock()
_sources: list | None = None


class _Source:
    def __init__(self, path: Path):
        self.path = path
        self.zip = zipfile.ZipFile(path) if path.is_file() else None
        self.label = path.name
        self.lock = threading.Lock()  # the server reads from several threads

    def read(self, name: str) -> bytes | None:
        rel = f"assets/minecraft/textures/block/{name}.png"
        try:
            if self.zip:
                with self.lock:
                    return self.zip.read(rel)
            f = self.path / rel
            return f.read_bytes() if f.is_file() else None
        except (KeyError, OSError, zipfile.BadZipFile):
            return None


def _has_textures(path: Path) -> bool:
    try:
        if path.is_dir():
            return (path / "assets/minecraft/textures/block").is_dir()
        with zipfile.ZipFile(path) as z:
            return any(n.startswith("assets/minecraft/textures/block/") for n in z.namelist())
    except (OSError, zipfile.BadZipFile):
        return False


def _launcher_jars() -> list[Path]:
    home = Path.home()
    globs = [
        (home / ".minecraft/versions", "*/*.jar"),
        (home / ".var/app/com.mojang.Minecraft/.minecraft/versions", "*/*.jar"),
        (home / "Library/Application Support/minecraft/versions", "*/*.jar"),
        (Path(os.environ.get("APPDATA", "/nonexistent")) / ".minecraft/versions", "*/*.jar"),
        (home / ".local/share/PrismLauncher/libraries/com/mojang/minecraft", "*/minecraft-*-client.jar"),
        (home / ".var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher/libraries/com/mojang/minecraft",
         "*/minecraft-*-client.jar"),
        (home / ".local/share/multimc/libraries/com/mojang/minecraft", "*/minecraft-*-client.jar"),
    ]
    jars = []
    for base, pattern in globs:
        if base.is_dir():
            jars += [p for p in base.glob(pattern) if p.is_file()]
    return sorted(jars, key=lambda p: p.stat().st_mtime, reverse=True)


def _find() -> list[_Source]:
    cands: list[Path] = []
    env = os.environ.get("MC_TEXTURES")
    if env:
        cands.append(Path(env).expanduser())
    tex_dir = ROOT / "textures"
    if tex_dir.is_dir():
        items = sorted(tex_dir.iterdir())
        cands += [p for p in items if p.suffix == ".zip" or (p.is_dir() and (p / "assets").is_dir())]
        cands += [p for p in items if p.suffix == ".jar"]
    if CACHE.is_dir():
        cands += sorted(CACHE.glob("*.jar"), key=lambda p: p.stat().st_mtime, reverse=True)
    cands += _launcher_jars()
    out, seen, has_jar = [], set(), False
    for p in cands:
        key = str(p.resolve()) if p.exists() else None
        if not key or key in seen or not _has_textures(p):
            continue
        seen.add(key)
        if p.suffix == ".jar":
            if has_jar:
                continue  # one game version is enough; resource packs stay on top of it
            has_jar = True
        out.append(_Source(p))
    return out


def sources() -> list[_Source]:
    global _sources
    with _lock:
        if _sources is None:
            _sources = _find()
        return _sources


def read(name: str) -> bytes | None:
    if not NAME.match(name):
        return None
    for s in sources():
        data = s.read(name)
        if data:
            return data
    return None


def status() -> dict:
    src = sources()
    return {"available": bool(src), "source": " + ".join(s.label for s in src) or None}


# ---------------------------------------------------------------- download of the official client

MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
NOTICE = """Les textures de Minecraft appartiennent à Mojang. Ce script télécharge le client officiel
(une quarantaine de Mo) depuis les serveurs de Mojang, pour votre usage personnel, dans .cache/ ;
il n'est jamais redistribué avec ce projet. Voir https://www.minecraft.net/eula"""


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "mc-build-advisor"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def download(version: str | None = None) -> Path:
    manifest = json.loads(_get(MANIFEST))
    vid = version or manifest["latest"]["release"]
    entry = next((v for v in manifest["versions"] if v["id"] == vid), None)
    if not entry:
        raise SystemExit(f"Version inconnue : {vid}")
    client = json.loads(_get(entry["url"]))["downloads"]["client"]
    CACHE.mkdir(exist_ok=True)
    target = CACHE / f"minecraft-{vid}-client.jar"
    if target.is_file() and hashlib.sha1(target.read_bytes()).hexdigest() == client["sha1"]:
        return target
    print(f"Téléchargement de Minecraft {vid} ({client['size'] / 1e6:.0f} Mo)…")
    data = _get(client["url"])
    if hashlib.sha1(data).hexdigest() != client["sha1"]:
        raise SystemExit("Fichier corrompu (empreinte SHA-1 différente) : réessayez.")
    tmp = target.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(target)
    return target


def main() -> None:
    ap = argparse.ArgumentParser(description="Textures de Minecraft pour l'aperçu 3D.")
    ap.add_argument("--download", action="store_true", help="télécharger le client officiel dans .cache/")
    ap.add_argument("--version", help="version du jeu (par défaut : la dernière version stable)")
    ap.add_argument("--yes", action="store_true", help="ne pas demander de confirmation")
    args = ap.parse_args()
    if args.download:
        print(NOTICE)
        if not args.yes:
            if not sys.stdin.isatty() or input("Continuer ? [o/N] ").strip().lower() not in ("o", "oui", "y", "yes"):
                raise SystemExit("Annulé.")
        path = download(args.version)
        print(f"Prêt : {path.relative_to(ROOT)}. Relancez le serveur pour l'utiliser.")
        return
    st = status()
    print(f"Textures : {st['source']}" if st["available"] else
          "Aucune texture de Minecraft trouvée : python -m app.textures --download, ou un .jar / pack dans textures/.")


if __name__ == "__main__":
    main()

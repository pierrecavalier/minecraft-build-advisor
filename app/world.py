"""Read a Minecraft world from its seed, through cubiomes (native/libadvisor.so)."""

from __future__ import annotations

import ctypes
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

LIB_PATH = Path(__file__).resolve().parent.parent / "native" / "libadvisor.so"
SEA_LEVEL = 63

_lib = ctypes.CDLL(str(LIB_PATH))
_lib.adv_str2mc.argtypes = [ctypes.c_char_p]
_lib.adv_str2mc.restype = ctypes.c_int
_lib.adv_mc2str.argtypes = [ctypes.c_int]
_lib.adv_mc2str.restype = ctypes.c_char_p
_lib.adv_biome_name.argtypes = [ctypes.c_int, ctypes.c_int]
_lib.adv_biome_name.restype = ctypes.c_char_p
_lib.adv_struct_name.argtypes = [ctypes.c_int]
_lib.adv_struct_name.restype = ctypes.c_char_p
_lib.adv_biome_colors.argtypes = [ctypes.POINTER(ctypes.c_ubyte)]
_lib.adv_biome_colors.restype = None
_lib.adv_area.argtypes = [
    ctypes.c_int, ctypes.c_uint64, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_float),
]
_lib.adv_area.restype = ctypes.c_int
_lib.adv_biome_at.argtypes = [ctypes.c_int, ctypes.c_uint64, ctypes.c_int, ctypes.c_int, ctypes.c_int]
_lib.adv_biome_at.restype = ctypes.c_int
_lib.adv_spawn.argtypes = [ctypes.c_int, ctypes.c_uint64, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
_lib.adv_spawn.restype = ctypes.c_int
_lib.adv_structures.argtypes = [
    ctypes.c_int, ctypes.c_uint64, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int), ctypes.c_int,
]
_lib.adv_structures.restype = ctypes.c_int

# Versions offered in the UI: label -> cubiomes version string.
# Biome generation has not changed since the 1.21.4 Winter Drop (pale garden).
VERSIONS = {
    "1.21.4+": "1.21 WD",
    "1.21.2 – 1.21.3": "1.21.3",
    "1.21 – 1.21.1": "1.21.1",
    "1.20": "1.20",
    "1.19": "1.19",
    "1.18": "1.18",
}
DEFAULT_VERSION = "1.21.4+"

STRUCTURE_LABELS = {
    "village": "Village",
    "desert_pyramid": "Temple du désert",
    "jungle_pyramid": "Temple de la jungle",
    "swamp_hut": "Cabane de sorcière",
    "igloo": "Igloo",
    "ocean_ruin": "Ruines sous-marines",
    "shipwreck": "Épave",
    "monument": "Monument océanique",
    "mansion": "Manoir des bois",
    "pillager_outpost": "Avant-poste de pillards",
    "ruined_portal": "Portail en ruine",
    "ancient_city": "Cité antique (sous terre)",
    "trail_ruins": "Ruines de piste",
    "trial_chambers": "Chambres des épreuves (sous terre)",
}


def mc_version(label: str) -> int:
    key = VERSIONS.get(label)
    if key is None:
        raise ValueError(f"Version inconnue : {label}")
    return _lib.adv_str2mc(key.encode())


def java_string_hash(s: str) -> int:
    """String.hashCode() as Java computes it (UTF-16 code units), as a signed 32-bit int."""
    h = 0
    data = s.encode("utf-16-be")
    for i in range(0, len(data), 2):
        h = (31 * h + ((data[i] << 8) | data[i + 1])) & 0xFFFFFFFF
    return h - (1 << 32) if h >= (1 << 31) else h


def parse_seed(raw: str) -> int:
    """Turn what a player types in the seed field into the numeric world seed.

    Minecraft uses the number if the text is a valid 64-bit integer, and the
    Java hash of the text otherwise.
    """
    s = raw.strip()
    if not s:
        raise ValueError("La seed est vide.")
    if re.fullmatch(r"[+-]?\d+", s):
        n = int(s)
        if -(1 << 63) <= n < (1 << 63):
            return n
    return java_string_hash(s)


def biome_name(mc: int, biome_id: int) -> str:
    name = _lib.adv_biome_name(mc, biome_id)
    return name.decode() if name else f"biome_{biome_id}"


@lru_cache(maxsize=1)
def biome_colors() -> dict[int, str]:
    buf = (ctypes.c_ubyte * (256 * 3))()
    _lib.adv_biome_colors(buf)
    return {i: "#%02x%02x%02x" % (buf[3 * i], buf[3 * i + 1], buf[3 * i + 2]) for i in range(256)}


@dataclass
class Area:
    """A square of the world sampled at 1:4 (one cell = 4x4 blocks)."""
    x0: int  # block x of the north-west corner
    z0: int
    size: int  # cells per side
    biomes: list[int] = field(default_factory=list)
    heights: list[float] = field(default_factory=list)

    def cell(self, i: int, j: int) -> tuple[int, float]:
        k = j * self.size + i
        return self.biomes[k], self.heights[k]


def sample_area(mc: int, seed: int, cx: int, cz: int, half_cells: int) -> Area:
    size = 2 * half_cells + 1
    x4 = (cx >> 2) - half_cells
    z4 = (cz >> 2) - half_cells
    biomes = (ctypes.c_int * (size * size))()
    heights = (ctypes.c_float * (size * size))()
    err = _lib.adv_area(mc, ctypes.c_uint64(seed & 0xFFFFFFFFFFFFFFFF), x4, z4, size, size, biomes, heights)
    if err:
        raise RuntimeError(f"La génération a échoué (code {err}).")
    return Area(x0=x4 * 4, z0=z4 * 4, size=size, biomes=list(biomes), heights=[float(h) for h in heights])


def biome_at(mc: int, seed: int, x: int, y: int, z: int) -> int:
    return _lib.adv_biome_at(mc, ctypes.c_uint64(seed & 0xFFFFFFFFFFFFFFFF), x, y, z)


@lru_cache(maxsize=256)
def spawn(mc: int, seed: int) -> tuple[int, int]:
    x, z = ctypes.c_int(), ctypes.c_int()
    _lib.adv_spawn(mc, ctypes.c_uint64(seed & 0xFFFFFFFFFFFFFFFF), ctypes.byref(x), ctypes.byref(z))
    return x.value, z.value


@dataclass
class Structure:
    kind: str
    label: str
    x: int
    z: int
    distance: int
    direction: str


def direction_fr(dx: float, dz: float) -> str:
    """Compass direction in Minecraft axes: -z is north, +x is east."""
    if dx == 0 and dz == 0:
        return "ici"
    angle = math.degrees(math.atan2(dx, -dz)) % 360
    names = ["nord", "nord-est", "est", "sud-est", "sud", "sud-ouest", "ouest", "nord-ouest"]
    return names[int((angle + 22.5) // 45) % 8]


def vers(direction: str) -> str:
    """'vers le nord', 'vers l'est'…"""
    return f"vers l'{direction}" if direction[0] in "eo" else f"vers le {direction}"


def au(direction: str) -> str:
    """'au nord', 'à l'est'…"""
    return f"à l'{direction}" if direction[0] in "eo" else f"au {direction}"


def structures_near(mc: int, seed: int, x: int, z: int, radius: int, maxn: int = 64) -> list[Structure]:
    types = (ctypes.c_int * maxn)()
    xs = (ctypes.c_int * maxn)()
    zs = (ctypes.c_int * maxn)()
    n = _lib.adv_structures(mc, ctypes.c_uint64(seed & 0xFFFFFFFFFFFFFFFF), x, z, radius, types, xs, zs, maxn)
    out = []
    for k in range(max(n, 0)):
        kind = _lib.adv_struct_name(types[k]).decode()
        dx, dz = xs[k] - x, zs[k] - z
        out.append(Structure(
            kind=kind,
            label=STRUCTURE_LABELS.get(kind, kind),
            x=xs[k], z=zs[k],
            distance=round(math.hypot(dx, dz)),
            direction=direction_fr(dx, dz),
        ))
    out.sort(key=lambda s: s.distance)
    return out

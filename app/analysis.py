"""Describe the terrain around a point: biome, relief, water, structures, good spots."""

from __future__ import annotations

import math
import statistics
from collections import Counter
from dataclasses import dataclass, field

from . import world
from .biomes import biome_fr, biome_tags, is_ocean, is_river, is_water

HALF_CELLS = 48          # sampled square: 97 x 97 cells of 4 blocks = 388 blocks
SITE_RADIUS_CELLS = 24   # good spots are searched within ~96 blocks
STRUCTURE_RADIUS = 1000


@dataclass
class Site:
    x: int
    z: int
    y: int
    note: str
    distance: int
    direction: str
    biome: str = ""
    span: int = 0      # crossing sites: width of the gap to bridge, in blocks
    axis: str = ""     # crossing sites: "x" or "z", the direction a bridge runs


@dataclass
class Analysis:
    seed: int
    version: str
    mc: int
    x: int
    z: int
    y: int
    biome: str
    biome_label: str
    relief: int              # height range around the point, in blocks
    relief_label: str
    elevation_label: str
    water: dict
    nearby_biomes: list[dict]
    structures: list[world.Structure]
    spawn: tuple[int, int]
    spawn_distance: int
    tags: set[str] = field(default_factory=set)
    area: world.Area | None = None
    sites: dict[str, Site] = field(default_factory=dict)


class Grid:
    """Helpers over a sampled Area, indexed by cell (i, j) with the point at the centre."""

    def __init__(self, mc: int, area: world.Area):
        self.mc = mc
        self.area = area
        self.n = area.size
        self.c = area.size // 2
        self.names = [world.biome_name(mc, b) for b in area.biomes]

    def h(self, i: int, j: int) -> float:
        return self.area.heights[j * self.n + i]

    def name(self, i: int, j: int) -> str:
        return self.names[j * self.n + i]

    def inside(self, i: int, j: int) -> bool:
        return 0 <= i < self.n and 0 <= j < self.n

    def block(self, i: int, j: int) -> tuple[int, int]:
        return self.area.x0 + 4 * i + 2, self.area.z0 + 4 * j + 2

    def disc(self, radius_cells: int):
        r2 = radius_cells * radius_cells
        for dj in range(-radius_cells, radius_cells + 1):
            for di in range(-radius_cells, radius_cells + 1):
                if di * di + dj * dj <= r2:
                    i, j = self.c + di, self.c + dj
                    if self.inside(i, j):
                        yield i, j

    def is_land(self, i: int, j: int) -> bool:
        return not is_water(self.name(i, j)) and self.h(i, j) >= world.SEA_LEVEL - 1

    def local_range(self, i: int, j: int, r: int) -> float:
        hs = [self.h(a, b) for b in range(j - r, j + r + 1) for a in range(i - r, i + r + 1) if self.inside(a, b)]
        return max(hs) - min(hs)

    def nearest(self, pred, radius_cells: int):
        best, best_d = None, math.inf
        for i, j in self.disc(radius_cells):
            if pred(i, j):
                d = (i - self.c) ** 2 + (j - self.c) ** 2
                if d < best_d:
                    best, best_d = (i, j), d
        return best


def _relief_label(r: float) -> str:
    if r < 5:
        return "plat"
    if r < 12:
        return "légèrement vallonné"
    if r < 25:
        return "vallonné"
    return "escarpé"


def _elevation_label(y: float, underwater: bool) -> str:
    if underwater:
        depth = world.SEA_LEVEL - y
        return f"sous l'eau (≈{max(1, round(depth))} blocs de profondeur)"
    if y < 70:
        return "au niveau de la mer"
    if y < 100:
        return "basse altitude"
    if y < 140:
        return "en hauteur"
    return "très haute altitude"


def _site(grid: Grid, cell, note: str) -> Site | None:
    if cell is None:
        return None
    i, j = cell
    x, z = grid.block(i, j)
    dx, dz = x - grid.block(grid.c, grid.c)[0], z - grid.block(grid.c, grid.c)[1]
    return Site(x=x, z=z, y=round(grid.h(i, j)), note=note,
                distance=round(math.hypot(dx, dz)), direction=world.direction_fr(dx, dz),
                biome=grid.name(i, j))


def _crossing(grid: Grid, R: int) -> Site | None:
    """Where a bridge is worth building: from a bank, straight across water or a ravine to a
    bank of about the same height, preferring a gap of 12 to 40 blocks close to the point."""
    best, best_score = None, math.inf
    for i, j in grid.disc(R):
        if not grid.is_land(i, j):
            continue
        hb = grid.h(i, j)
        for di, dj in ((1, 0), (0, 1)):
            k = 1
            while k <= 14:
                a, b = i + di * k, j + dj * k
                if not grid.inside(a, b) or (grid.is_land(a, b) and grid.h(a, b) > hb - 5):
                    break
                k += 1
            n = k - 1
            far = (i + di * k, j + dj * k)
            if n < 2 or k > 14 or not grid.inside(*far) or not grid.is_land(*far):
                continue
            h2 = grid.h(*far)
            if abs(h2 - hb) > 6:
                continue
            gap = [(i + di * t, j + dj * t) for t in range(1, k)]
            wet = any(not grid.is_land(a, b) for a, b in gap)
            drop = min(hb, h2) - min(grid.h(a, b) for a, b in gap)
            if not wet and drop < 6:
                continue
            ci, cj = (i + far[0]) / 2, (j + far[1]) / 2
            dist = 4 * math.hypot(ci - grid.c, cj - grid.c)
            score = dist / 16 + max(0, 3 - n) + max(0, n - 10) * 0.7 + abs(h2 - hb) * 0.3 + (0 if wet else 1)
            if score < best_score:
                best_score, best = score, (i, j, far, n, wet, min(hb, h2), di)
    if best is None:
        return None
    i, j, far, n, wet, y, di = best
    (x1, z1), (x2, z2) = grid.block(i, j), grid.block(*far)
    x, z = (x1 + x2) // 2, (z1 + z2) // 2
    cx, cz = grid.block(grid.c, grid.c)
    span = 4 * n
    what = "l'eau" if wet else "le ravin"
    return Site(x=x, z=z, y=round(y), note=f"passage le plus étroit au-dessus de {what} (≈ {span} blocs d'une rive à l'autre)",
                distance=round(math.hypot(x - cx, z - cz)), direction=world.direction_fr(x - cx, z - cz),
                biome=grid.name(i, j), span=span, axis="x" if di else "z")


def _find_sites(grid: Grid) -> dict[str, Site]:
    R = SITE_RADIUS_CELLS
    sites: dict[str, Site] = {}
    land = [(i, j) for i, j in grid.disc(R) if grid.is_land(i, j)]

    def dist2(cell):
        return (cell[0] - grid.c) ** 2 + (cell[1] - grid.c) ** 2

    if land:
        # Flattest 20x20-block patch, preferring close ones.
        flat = min(land, key=lambda c: grid.local_range(c[0], c[1], 2) + 0.02 * dist2(c) ** 0.5)
        sites["flat"] = _site(grid, flat, f"zone la plus plate à proximité (dénivelé ≈{round(grid.local_range(*flat, 2))} blocs)")
        peak = max(land, key=lambda c: grid.h(*c) - 0.03 * dist2(c) ** 0.5)
        sites["peak"] = _site(grid, peak, "point culminant à proximité")
        cliff = max(land, key=lambda c: grid.local_range(c[0], c[1], 1) - 0.02 * dist2(c) ** 0.5)
        if grid.local_range(*cliff, 1) >= 10:
            sites["cliff"] = _site(grid, cliff, "pente la plus raide à proximité")
        valley = min(land, key=lambda c: grid.h(*c) + 0.03 * dist2(c) ** 0.5)
        sites["valley"] = _site(grid, valley, "creux de vallée à proximité")

    def near(pred, r=2):
        def f(i, j):
            return any(grid.inside(a, b) and pred(a, b)
                       for b in range(j - r, j + r + 1) for a in range(i - r, i + r + 1))
        return f

    shore = grid.nearest(lambda i, j: grid.is_land(i, j) and near(lambda a, b: is_ocean(grid.name(a, b)))(i, j), R)
    if shore:
        sites["shore"] = _site(grid, shore, "rivage le plus proche")
    bank = grid.nearest(lambda i, j: grid.is_land(i, j) and near(lambda a, b: is_river(grid.name(a, b)))(i, j), R)
    if bank:
        sites["riverbank"] = _site(grid, bank, "berge la plus proche")
    crossing = _crossing(grid, R)
    if crossing:
        sites["crossing"] = crossing
    seabed = grid.nearest(lambda i, j: is_ocean(grid.name(i, j)) and 28 <= grid.h(i, j) <= 50, R)
    if seabed:
        sites["seabed"] = _site(grid, seabed, "fond marin à bonne profondeur")
    woods = grid.nearest(lambda i, j: grid.is_land(i, j) and "woods" in biome_tags(grid.name(i, j)), R)
    if woods:
        sites["woods"] = _site(grid, woods, "lisière boisée la plus proche")
    return sites


def analyze(seed: int, version: str, x: int, z: int) -> Analysis:
    mc = world.mc_version(version)
    area = world.sample_area(mc, seed, x, z, HALF_CELLS)
    grid = Grid(mc, area)
    c = grid.c

    y = grid.h(c, c)
    biome = world.biome_name(mc, world.biome_at(mc, seed, x, max(round(y), -60), z))
    tags = biome_tags(biome)
    underwater = is_water(biome) or y < world.SEA_LEVEL - 1

    # Relief within ~24 blocks, and whether the point stands out from ~64 blocks around.
    relief = grid.local_range(c, c, 6)
    tags.add({"plat": "flat", "légèrement vallonné": "gentle", "vallonné": "hilly", "escarpé": "steep"}[_relief_label(relief)])
    around = [grid.h(i, j) for i, j in grid.disc(16) if grid.is_land(i, j)]
    if around and not underwater:
        mean = statistics.fmean(around)
        if y >= mean + 8 and y >= sorted(around)[int(0.85 * (len(around) - 1))]:
            tags.add("hilltop")
        elif y <= mean - 8:
            tags.add("valley")
    if underwater:
        tags.add("underwater")
        if is_river(biome):
            tags.update({"riverside", "waterfront"})
        if y < 45:
            tags.add("deep_water")
    else:
        tags.add("elev_low" if y < 70 else "elev_mid" if y < 100 else "elev_high")
        if y >= 140:
            tags.add("elev_very_high")

    # Water nearby.
    water = {}
    ocean_cell = grid.nearest(lambda i, j: is_ocean(grid.name(i, j)), 24)
    river_cell = grid.nearest(lambda i, j: is_river(grid.name(i, j)), 24)
    for key, cell in (("ocean", ocean_cell), ("river", river_cell)):
        if cell:
            s = _site(grid, cell, "")
            water[key] = {"distance": s.distance, "direction": s.direction}
    if not underwater:
        if "ocean" in water and water["ocean"]["distance"] <= 48:
            tags.add("coast")
        if "river" in water and water["river"]["distance"] <= 32:
            tags.add("riverside")
        if any(w["distance"] <= 24 for w in water.values()):
            tags.add("waterfront")
        land_share = sum(grid.is_land(i, j) for i, j in grid.disc(24)) / max(1, sum(1 for _ in grid.disc(24)))
        if land_share < 0.35:
            tags.add("small_island")

    # Biome mix.
    counts = Counter(grid.name(i, j) for i, j in grid.disc(16))
    total = sum(counts.values())
    nearby = [{"biome": b, "label": biome_fr(b), "share": round(100 * n / total)} for b, n in counts.most_common(5)]
    if len({grid.name(i, j) for i, j in grid.disc(8)}) >= 3:
        tags.add("biome_border")

    # Structures.
    structures = world.structures_near(mc, seed, x, z, STRUCTURE_RADIUS)
    limits = {
        "village": 250, "ruined_portal": 150, "shipwreck": 200, "pillager_outpost": 300,
        "monument": 400, "trail_ruins": 250, "desert_pyramid": 250, "jungle_pyramid": 250,
        "swamp_hut": 250, "igloo": 250, "mansion": 600, "ocean_ruin": 200,
        "trial_chambers": 200, "ancient_city": 300,
    }
    for s in structures:
        if s.distance <= limits.get(s.kind, 0):
            tags.add(f"near_{s.kind}")
    if any(s.kind == "village" and s.distance <= 80 for s in structures):
        tags.add("in_village")

    sp = world.spawn(mc, seed)
    spawn_distance = round(math.hypot(x - sp[0], z - sp[1]))
    if spawn_distance <= 250:
        tags.add("near_spawn")
    elif spawn_distance >= 3000:
        tags.add("remote")

    water_label = []
    if "ocean" in water:
        water_label.append(f"océan à {water['ocean']['distance']} blocs ({water['ocean']['direction']})")
    if "river" in water:
        water_label.append(f"rivière à {water['river']['distance']} blocs ({water['river']['direction']})")

    sites = _find_sites(grid)
    if underwater and "shore" in sites and sites["shore"].distance <= 64:
        tags.add("near_land")
    if not underwater:
        tags.add("land")

    return Analysis(
        seed=seed, version=version, mc=mc, x=x, z=z, y=round(y),
        biome=biome, biome_label=biome_fr(biome),
        relief=round(relief), relief_label=_relief_label(relief),
        elevation_label=_elevation_label(y, underwater),
        water={**water, "label": ", ".join(water_label) or "pas d'eau dans les ~100 blocs"},
        nearby_biomes=nearby, structures=structures,
        spawn=sp, spawn_distance=spawn_distance,
        tags=tags, area=area, sites=sites,
    )

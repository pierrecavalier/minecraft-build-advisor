"""Rank the catalogue against an Analysis and turn the best builds into suggestion cards."""

from __future__ import annotations

import hashlib

from . import world
from .analysis import Analysis, Site
from .biomes import BIOME_TAGS, BIOME_THEME
from .builds import CATALOG, LAND, Build
from .materials import extras_for
from .models import materials_from_counts, model_for, realize
from .palettes import THEMES, block_names, palette

BIOME_TAG_SET = set().union(*BIOME_TAGS.values())

REASONS = {
    "flat": "le terrain est plat : presque pas de terrassement",
    "gentle": "le terrain ondule doucement, facile à aménager",
    "hilly": "le relief vallonné met les grands volumes en valeur",
    "steep": "le terrain escarpé offre des points de vue spectaculaires",
    "hilltop": "vous êtes sur une hauteur qui domine les alentours",
    "valley": "le creux de la vallée abrite la construction",
    "coast": "l'océan est tout proche",
    "riverside": "une rivière coule à côté",
    "waterfront": "l'eau est à deux pas",
    "small_island": "vous êtes sur une petite île",
    "near_land": "la côte est toute proche",
    "underwater": "le point est sous l'eau",
    "deep_water": "l'eau est assez profonde pour des dômes",
    "elev_high": "l'altitude est élevée",
    "elev_very_high": "vous êtes presque au plafond du monde",
    "in_village": "vous êtes en plein village",
    "near_village": "un village est à proximité",
    "near_ruined_portal": "un portail en ruine attend d'être restauré",
    "near_shipwreck": "une épave gît non loin",
    "near_pillager_outpost": "un avant-poste de pillards rôde dans le coin",
    "near_monument": "un monument océanique est proche",
    "near_trail_ruins": "des ruines de piste sont enfouies tout près",
    "near_desert_pyramid": "un temple du désert est proche",
    "near_jungle_pyramid": "un temple de la jungle est proche",
    "near_swamp_hut": "une cabane de sorcière se cache à côté",
    "near_igloo": "un igloo est dans les parages",
    "near_mansion": "un manoir des bois n'est pas loin",
    "near_ocean_ruin": "des ruines sous-marines sont proches",
    "near_trial_chambers": "des Chambres des épreuves sont sous terre, tout près",
    "near_ancient_city": "une cité antique dort dans les profondeurs",
    "near_spawn": "vous êtes près du spawn : idéal pour un bâtiment commun",
    "remote": "vous êtes loin du spawn, au calme",
    "biome_border": "plusieurs biomes se rencontrent ici",
}


def _jitter(a: Analysis, build: Build) -> float:
    """Small, stable tie-breaker so nearby spots of a world don't all get the same idea."""
    key = f"{a.seed}:{a.x >> 4}:{a.z >> 4}:{build.id}".encode()
    return int.from_bytes(hashlib.sha1(key).digest()[:4], "big") / 2**32


def _here(a: Analysis) -> Site:
    return Site(x=a.x, z=a.z, y=a.y, note="à l'endroit indiqué", distance=0, direction="ici", biome=a.biome)


def _resolve_site(build: Build, a: Analysis) -> tuple[Site, str] | None:
    """The first usable spot among the build's preferred sites, and which kind it is."""
    underwater = "underwater" in a.tags
    for key in build.sites:
        if key == "here":
            if underwater == build.aquatic:
                return _here(a), key
        elif key.startswith("struct:"):
            kinds = key[len("struct:"):].split("|")
            found = [s for s in a.structures if s.kind in kinds and s.distance <= 400]
            if found:
                s = found[0]
                return Site(x=s.x, z=s.z, y=None, note=f"à côté de : {s.label.lower()}",
                            distance=s.distance, direction=s.direction), "struct"
        elif a.sites.get(key):
            return a.sites[key], key
    return None


SITE_REASONS = {
    "flat": ("flat", "une zone presque plate se trouve à {d} blocs"),
    "peak": ("hilltop", "un point culminant (Y ≈ {y}) domine les environs à {d} blocs"),
    "cliff": ("steep", "une paroi abrupte se dresse à {d} blocs"),
    "shore": ("coast", "le rivage est à {d} blocs"),
    "riverbank": ("riverside", "la berge est à {d} blocs"),
    "crossing": ("", "à {d} blocs, la rivière se franchit au plus court"),
    "seabed": ("deep_water", "le fond marin est à bonne profondeur pour construire"),
    "woods": ("woods", "la forêt commence à {d} blocs"),
}


def _requirements_met(build: Build, tags: set[str]) -> bool:
    if build.excludes & tags:
        return False
    return all(group & tags for group in build.requires)


def _reasons(build: Build, a: Analysis, site: Site, site_key: str) -> list[str]:
    matched = sorted(((t, w) for t, w in build.likes.items() if t in a.tags), key=lambda tw: -tw[1])
    out, biome_done = [], False
    for tag, _ in matched:
        if tag in REASONS:
            out.append(REASONS[tag])
        elif tag in BIOME_TAG_SET and not biome_done:
            out.insert(0, f"le biome « {a.biome_label} » s'y prête parfaitement")
            biome_done = True
    # Say what the chosen spot offers, unless a tag reason already says the same thing.
    if site_key in SITE_REASONS and site.distance > 8:
        same_tag, text = SITE_REASONS[site_key]
        if same_tag not in dict(matched):
            out.insert(1 if biome_done else 0, text.format(d=site.distance, y=site.y))
    if not out:
        out.append("un classique qui s'adapte à presque tous les terrains")
    return out[:4]


def _tips(build: Build, a: Analysis, site: Site, theme: str) -> list[str]:
    tips = []
    if build.faces_water and site.distance <= 8:
        nearest = min((w for k, w in a.water.items() if k in ("ocean", "river")),
                      key=lambda w: w["distance"], default=None)
        if nearest and nearest["distance"] > 0:
            tips.append(f"Tournez la façade principale vers l'eau, {world.au(nearest['direction'])}.")
    village = next((s for s in a.structures if s.kind == "village" and s.distance <= 300), None)
    if village and build.id != "village_walls":
        tips.append(f"Un village se trouve à {village.distance} blocs {world.au(village.direction)} : "
                    "reliez-le par un chemin pour commercer avec les villageois.")
    if not build.aquatic:
        light = block_names(theme)["light"]
        tips.append(f"Posez des {light} tous les 8 blocs environ pour empêcher les monstres d'apparaître.")
    return tips


def rank(a: Analysis, require: bool = True) -> list[tuple[float, Build, Site, str]]:
    """Catalogue builds that can be placed around the point, best first.

    With require=False, builds whose terrain requirements are not met are kept too
    (used when the player explicitly asks for something), with a lower score.
    """
    ranked = []
    for build in CATALOG:
        fits = _requirements_met(build, a.tags)
        if require and not fits:
            continue
        resolved = _resolve_site(build, a)
        if resolved is None:
            continue
        site, site_key = resolved
        score = sum(w for t, w in build.likes.items() if t in a.tags) + _jitter(a, build)
        # The further the spot is from where the player asked, the less it answers the question.
        score -= max(0, site.distance - 24) / 60
        if not fits:
            score -= 3
        ranked.append((score, build, site, site_key))
    ranked.sort(key=lambda r: -r[0])
    return ranked


def default_theme(build: Build, a: Analysis, site: Site) -> str:
    theme = build.theme or BIOME_THEME.get(site.biome or a.biome, "medieval")
    if theme == "atlantis" and not build.aquatic:
        theme = "maritime"
    return theme


def site_dict(site: Site) -> dict:
    return {"x": site.x, "z": site.z, "y": site.y, "note": site.note,
            "distance": site.distance, "direction": site.direction}


def card(a: Analysis, build: Build, site: Site, site_key: str, score: float,
         theme: str | None = None, extra_reasons: list[str] | None = None, origin: str = "catalogue") -> dict:
    """A suggestion as the page shows it: description, style, spot, steps, tips and block list."""
    theme = theme or default_theme(build, a, site)
    names = block_names(theme)
    reasons = (extra_reasons or []) + _reasons(build, a, site, site_key)
    pal = palette(theme)
    model = model_for(build, a, site)
    counts = realize(a, model, pal, with_voxels=False)["counts"]
    return {
        "id": build.id,
        "origin": origin,
        "name": build.name,
        "pitch": build.pitch,
        "score": round(score, 1),
        "reasons": reasons[:5],
        "theme": {"id": theme, "label": THEMES[theme]["label"]},
        "palette": pal,
        "size": build.size,
        "footprint": build.footprint,
        "difficulty": build.difficulty,
        "duration": build.duration,
        "features": build.features,
        "steps": [s.format(**names) for s in build.steps],
        "site": site_dict(site),
        "tips": _tips(build, a, site, theme),
        "materials": materials_from_counts(counts, pal, extras_for(build.id)),
        "model": model,
    }


# The size filter of the page: "grand" also takes the very large ensembles.
SIZES = {"petit": {"petit"}, "moyen": {"moyen"}, "grand": {"grand", "très grand"}}


def ranked_by_size(a: Analysis, size: str | None) -> list[tuple[float, Build, Site, str]]:
    """rank(), keeping only builds of the asked size; when none suits the terrain, the ones
    of that size that can still be placed (lower score) rather than nothing."""
    ranked = rank(a)
    if size not in SIZES:
        return ranked
    keep = [r for r in ranked if r[1].size in SIZES[size]]
    return keep or [r for r in rank(a, require=False) if r[1].size in SIZES[size]]


def suggest(a: Analysis, limit: int = 6, size: str | None = None) -> list[dict]:
    return [card(a, build, site, site_key, score)
            for score, build, site, site_key in ranked_by_size(a, size)[:limit]]


__all__ = ["suggest", "rank", "ranked_by_size", "card", "LAND", "SIZES"]

"""Ideas on demand.

- surprise(): a random build among those that fit the terrain, sometimes in an unexpected style.
- from_prompt(): a build for a free-text request. With Claude configured (the `anthropic`
  package plus credentials), Claude invents a build for this terrain; otherwise the request
  is matched by keywords against the catalogue.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import threading
import unicodedata
from collections import OrderedDict

from . import claude, world
from .analysis import Analysis, Site
from .builds import CATALOG
from .materials import ITEMS
from .models import MAX_PARTS, front_rotation, materials_from_counts, normalize, part_schema, parts_doc, realize
from .palettes import ROLES, THEMES
from .suggest import card, default_theme, rank, ranked_by_size, site_dict

MODEL = claude.MODEL
PROMPT_MAX = 500

# ---------------------------------------------------------------- surprise

SURPRISE_THEMES = [t for t in THEMES if t not in ("atlantis", "mushroom")]


def surprise(a: Analysis, exclude: set[str], rng: random.Random | None = None, size: str | None = None) -> dict | None:
    rng = rng or random.Random()
    ranked = ranked_by_size(a, size)
    pool = [r for r in ranked if r[1].id not in exclude] or ranked
    if not pool:
        return None
    score, build, site, site_key = rng.choices(pool, weights=[max(0.5, r[0]) for r in pool])[0]
    theme, reasons = None, []
    if not build.aquatic and rng.random() < 0.35:
        base = default_theme(build, a, site)
        theme = rng.choice([t for t in SURPRISE_THEMES if t != base])
        reasons.append(f"petit twist : on le revisite en style {THEMES[theme]['label']}")
    return card(a, build, site, site_key, score, theme=theme, extra_reasons=reasons, origin="surprise")


# ---------------------------------------------------------------- keyword fallback

KEYWORDS: dict[str, list[str]] = {
    "starter_house": ["maison", "base", "abri", "home", "habitation", "logement", "starter"],
    "farm_windmill": ["ferme", "moulin a vent", "champ", "culture", "ble", "agricol", "eolienne", "potager"],
    "watermill": ["moulin a eau", "roue a aube", "moulin"],
    "lighthouse": ["phare"],
    "harbor": ["port", "quai", "peche", "pecheur", "ponton", "bateau", "marina"],
    "stilt_house": ["pilotis", "marais", "bayou", "mangrove"],
    "treehouse": ["arbre", "cabane", "perche"],
    "castle": ["chateau", "forteresse", "donjon", "rempart", "chevalier", "roi", "reine"],
    "eagle_nest": ["nid d aigle", "montagne", "sommet", "falaise", "repaire"],
    "pagoda": ["pagode", "japon", "zen", "asiati", "cerisier", "samourai", "temple japonais"],
    "longhouse": ["viking", "drakkar", "scandinav", "longhouse"],
    "chalet": ["chalet", "ski", "alpin", "station de ski"],
    "ice_palace": ["palais de glace", "glace", "gele", "reine des neiges", "hiver"],
    "polar_base": ["polaire", "expedition", "arctique", "antarctique", "station de recherche"],
    "oasis": ["oasis", "caravan", "auberge", "souk", "arabe"],
    "pyramid": ["pyramide", "egypt", "pharaon", "tombeau", "sphinx"],
    "western_town": ["western", "far west", "cowboy", "saloon", "sherif"],
    "mine_entrance": ["mine", "mineur", "minerai", "galerie", "filon"],
    "safari_lodge": ["safari", "savane", "hutte", "afrique", "africain", "lodge"],
    "maya_temple": ["maya", "azteque", "inca", "temple de la jungle", "pyramide a degre"],
    "elven_city": ["elfe", "elfique", "cite elfique", "ville elfique", "elfique", "feeri", "enchant", "fantasy"],
    "haunted_manor": ["maison hante", "hante", "fantome", "halloween", "horreur", "vampire", "manoir", "gothique"],
    "wizard_tower": ["mage", "sorci", "magicien", "magie", "alchimi", "tour"],
    "underwater_base": ["sous marin", "sous l eau", "aquatique", "atlantide", "dome"],
    "pirate_cove": ["pirate", "tresor", "galion", "corsaire", "crique"],
    "bridge": ["pont", "viaduc"],
    "mushroom_village": ["champignon", "schtroumpf", "gnome", "conte"],
    "village_walls": ["village", "muraille", "fortifier", "defense", "defendre"],
    "portal_shrine": ["nether", "portail", "enfer"],
    "watchtower": ["tour de guet", "guet", "vigie", "surveill", "pillard"],
    "dig_site": ["archeolog", "fouille", "ruine"],
    "ranch": ["ranch", "cheval", "chevaux", "ecurie", "betail", "elevage", "vache"],
    "observatory": ["observatoire", "etoile", "astronom", "telescope", "ciel"],
    "greenhouse": ["serre", "jardin", "botanique", "fleur"],
    "train_station": ["gare", "train", "rail", "chemin de fer", "metro"],
    "dam": ["barrage", "hydraulique", "lac"],
    "cliff_dwelling": ["troglodyte", "grotte", "caverne", "creuse dans"],
    "lumber_camp": ["bucheron", "scierie", "rondin"],
    "trial_gate": ["chambres des epreuves", "epreuve", "trial"],
    # The head word is listed twice so that it outweighs the moulin / champ / jardin of other builds.
    "bakery_village": ["boulanger", "boulanger", "boulangerie", "pain", "farine", "four a pain", "hameau", "meunier"],
    "medieval_town": ["ville", "cite", "bourg", "cite medieval", "ville medieval", "ville fortifie", "marche",
                      "auberge", "taverne", "eglise"],
    "cathedral": ["cathedrale", "basilique", "abbatiale", "eglise gothique", "grandiose", "monument"],
    "royal_palace": ["palais", "palais", "chateau de versailles", "versailles", "royal", "jardin a la francaise", "roi", "reine", "prince"],
    "colosseum": ["colisee", "arene", "amphitheatre", "gladiateur", "romain", "rome", "stade", "combat"],
    "harbor_town": ["ville portuaire", "port marchand", "grand port", "docks", "cite marchande", "entrepot"],
    "monastery": ["monastere", "abbaye", "moine", "cloitre", "couvent", "prieure"],
    "campsite": ["camp", "campement", "tente", "bivouac", "feu de camp", "camping"],
    "fishing_hut": ["cabane de peche", "cabane de pecheur", "peche a la ligne", "cabane au bord"],
    "chapel": ["chapelle", "oratoire", "petite eglise", "chapelle de campagne"],
    "forge": ["forge", "forgeron", "enclume", "atelier"],
    "bandstand": ["kiosque", "gazebo", "pergola", "belvedere"],
    "shepherd_hut": ["berger", "bergerie", "mouton", "laine", "brebis"],
    "tavern": ["auberge", "auberge", "auberge medievale", "taverne", "taverne", "auberge a colombages", "colombages", "encorbellement", "relais"],
    "library": ["bibliotheque", "grande bibliotheque", "livres", "salle de lecture", "archives"],
    "clock_tower": ["horloge", "horloge", "tour avec une horloge", "tour de l'horloge", "beffroi", "cuivre", "clocher a horloge"],
    "market_street": ["rue marchande", "boutiques", "magasins", "rue commercante", "marche", "echoppes"],
    "dragon_lair": ["dragon", "repaire du dragon", "statue de dragon", "tresor", "wyverne"],
    "apiary": ["ruche", "rucher", "abeilles", "miel", "apiculteur"],
    "fountain_garden": ["fontaine", "jardin a la francaise", "jardin a la fontaine", "parc", "jardin"],
    "floating_island": ["ile flottante", "ile volante", "ile dans le ciel", "ile celeste", "flottante"],
    "serpent_skeleton": ["squelette", "serpent", "fossile", "ossements", "os geant"],
}

STYLE_KEYWORDS: dict[str, list[str]] = {
    "medieval": ["medieval", "moyen age"], "nordic": ["nordique", "viking", "scandinav"],
    "alpine": ["alpin", "suisse"], "mountain": ["montagnard"],
    "desert": ["desert", "egypt", "arabe", "oriental"], "western": ["western", "cowboy", "far west"],
    "savanna": ["safari", "africain"], "tropical": ["tropical", "jungle", "exotique"],
    "bayou": ["bayou", "louisian"], "japanese": ["japon", "asiati", "zen"],
    "elven": ["elfe", "elfique", "feeri"], "gothic": ["gothique", "sombre", "vampire", "hante"],
    "pale": ["spectral", "pale"], "maritime": ["maritime"], "pirate": ["pirate"],
    "atlantis": ["atlante", "atlantide"], "ice": ["glace", "glaciaire"], "mushroom": ["champignon"],
}


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " " + re.sub(r"[^a-z0-9]+", " ", t).strip() + " "


def _hits(text: str, words: list[str]) -> int:
    """Weighted keyword hits. Long keywords match at the start of a word (so endings and
    plurals match); short ones (4 letters or less) must be the whole word, plural allowed,
    so that "pont" does not match "ponton" nor "port" match "portail"."""
    n = 0
    for w in words:
        if len(w) <= 4:
            found = re.search(rf" {re.escape(w)}(s|x|e|es)? ", text)
        else:
            found = f" {w}" in text
        if found:
            n += len(w.split())
    return n


def _quote(prompt: str) -> str:
    p = " ".join(prompt.split())
    return p if len(p) <= 80 else p[:77] + "…"


def match_prompt(a: Analysis, prompt: str) -> tuple[dict | None, str | None]:
    """Best catalogue build for a request, and a notice for the player if it was a compromise."""
    text = _norm(prompt)
    kw = {b.id: _hits(text, KEYWORDS.get(b.id, [])) for b in CATALOG}
    style_hits = {t: _hits(text, w) for t, w in STYLE_KEYWORDS.items()}
    style = max(style_hits, key=style_hits.get) if max(style_hits.values()) else None
    ranked = rank(a, require=False)
    asked = f"c'est ce que vous avez demandé : « {_quote(prompt)} »"
    notice = None

    wanted = max(kw, key=kw.get) if max(kw.values()) else None
    # Only builds matching the request at least as well as what was asked for: if a "base
    # sous-marine" cannot be placed, a "maison" (matched on "base") is not a better answer.
    candidates = [r for r in ranked if kw[r[1].id] > 0 and kw[r[1].id] >= kw.get(wanted, 0) / 2 + 0.5]
    if candidates:
        score, build, site, site_key = max(candidates, key=lambda r: kw[r[1].id] * 6 + r[0])
        if wanted and kw[wanted] > kw[build.id]:
            name = next(b.name for b in CATALOG if b.id == wanted)
            notice = f"« {name} » ne peut pas être placé ici (terrain inadapté à moins de ~100 blocs) : voici l'idée la plus proche de votre demande."
        reasons = [asked]
        fits = any(r[1].id == build.id for r in rank(a))
        if not fits:
            reasons.append("le terrain ne s'y prête pas parfaitement : l'emplacement proposé est le meilleur compromis")
    else:
        fitting = rank(a)
        if not fitting:
            return None, "Aucune idée ne peut être placée à cet endroit."
        score, build, site, site_key = fitting[0]
        reasons = []
        if wanted:
            name = next(b.name for b in CATALOG if b.id == wanted)
            notice = f"« {name} » ne peut pas être placé ici (terrain inadapté à moins de ~100 blocs) : voici la meilleure idée pour ce terrain."
        elif not style:
            notice = "Je n'ai pas reconnu de type de construction dans votre demande : voici la meilleure idée pour ce terrain."

    theme = None
    if style and style != default_theme(build, a, site):
        if not build.aquatic or style == "atlantis":
            theme = style
            reasons.append(f"en style {THEMES[style]['label']}, comme demandé")
    return card(a, build, site, site_key, score, theme=theme, extra_reasons=reasons, origin="prompt"), notice


# ---------------------------------------------------------------- Claude

SYSTEM = """Tu es un architecte Minecraft (Java 1.21) qui conseille des joueurs francophones.
On te donne le terrain réel autour d'un point de leur monde, calculé depuis la seed, et la demande du joueur.
Propose UN build original qui répond à la demande et tire parti de ce terrain : biome, relief, eau, structures proches.
Si la demande colle mal au terrain, adapte-la intelligemment et dis pourquoi dans les raisons.

- Écris en français et vouvoie le joueur.
- N'utilise que des blocs et objets qui existent en Java 1.21, avec leur identifiant exact (ex. minecraft:spruce_planks) et leur nom français en jeu.
- La palette donne un bloc par rôle. color est la couleur approximative du bloc, en #rrggbb.
- Les matériaux sont une estimation réaliste des quantités pour la taille annoncée : blocs de construction (group "construction") puis objets utiles (group "objets" : portes, vitres, lits, coffres…).
- Les étapes (4 à 6) sont concrètes, ordonnées, et citent les blocs de la palette.
- Choisis l'emplacement parmi ceux proposés dans le terrain.
- Décris aussi le build en parties (champ parts) : c'est l'aperçu 3D, et les blocs de construction
  seront comptés dessus ; donne quand même la liste des objets utiles (group "objets").
- Sois ambitieux et précis : tu peux utiliser n'importe quel bloc du jeu et poser des blocs un par un
  (parties blocks) pour les formes libres et les détails. Un build réussi a des volumes variés, de la
  profondeur sur les façades (piliers, encadrements, retraits), plusieurs matières qui se répondent et
  des détails soignés ; ne te limite pas à des boîtes coiffées d'un toit."""


claude_status = claude.status


def _sites(a: Analysis) -> dict[str, Site]:
    here = Site(x=a.x, z=a.z, y=a.y, note="à l'endroit indiqué", distance=0, direction="ici", biome=a.biome)
    return {"here": here, **{k: v for k, v in a.sites.items() if v}}


def _context(a: Analysis, sites: dict[str, Site]) -> dict:
    return {
        "point": {"x": a.x, "z": a.z, "y_approx": a.y},
        "biome": a.biome_label,
        "altitude": a.elevation_label,
        "relief": f"{a.relief_label} (dénivelé ≈ {a.relief} blocs autour)",
        "eau": a.water["label"],
        "biomes_voisins": [f"{b['label']} {b['share']} %" for b in a.nearby_biomes],
        "structures_proches": [f"{s.label} à {s.distance} blocs {world.vers(s.direction)}" for s in a.structures[:8]],
        "distance_au_spawn": a.spawn_distance,
        "emplacements": {k: {"description": s.note, "x": s.x, "z": s.z, "y_approx": s.y, "distance": s.distance,
                             "direction": s.direction} for k, s in sites.items()},
    }


def _schema(site_keys: list[str]) -> dict:
    def obj(props: dict) -> dict:
        return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}

    text_list = {"type": "array", "items": {"type": "string"}}
    return obj({
        "name": {"type": "string", "description": "Nom court du build"},
        "pitch": {"type": "string", "description": "Une phrase qui donne envie"},
        "style": {"type": "string", "description": "Style en un ou deux mots, ex. « médiéval », « steampunk »"},
        "site": {"type": "string", "enum": site_keys},
        "size": {"type": "string", "enum": ["petit", "moyen", "grand"]},
        "footprint": {"type": "string", "description": "Dimensions, ex. « 15 × 11 blocs, 12 de haut »"},
        "difficulty": {"type": "integer", "description": "De 1 (facile) à 5 (expert)"},
        "duration": {"type": "string", "description": "Temps de construction estimé, ex. « 3–4 h »"},
        "reasons": {**text_list, "description": "2 à 4 raisons pour lesquelles ce build convient à ce terrain"},
        "features": {**text_list, "description": "3 à 5 points forts"},
        "steps": {**text_list, "description": "4 à 6 étapes"},
        "tips": {**text_list, "description": "2 ou 3 conseils pratiques"},
        "palette": {"type": "array", "items": obj({
            "role": {"type": "string", "enum": list(ROLES)},
            "block_id": {"type": "string"}, "name": {"type": "string"}, "color": {"type": "string"},
        })},
        "parts": {"type": "array", "items": part_schema(),
                  "description": "Modèle 3D du build en parties simples (voir la documentation)"},
        "materials": {"type": "array", "items": obj({
            "block_id": {"type": "string"}, "name": {"type": "string"}, "color": {"type": "string"},
            "count": {"type": "integer"}, "group": {"type": "string", "enum": ["construction", "objets"]},
        })},
    })


IdeaError = claude.ClaudeError


def _ask_claude(a: Analysis, prompt: str, sites: dict[str, Site], effort: str) -> dict:
    user = ("Terrain :\n```json\n" + json.dumps(_context(a, sites), ensure_ascii=False, indent=1)
            + f"\n```\n\nDemande du joueur :\n<demande>{prompt}</demande>")
    return claude.ask_json(SYSTEM + "\n\nModèle 3D (champ parts), utilisé pour l'aperçu et pour compter les blocs :\n"
                           + parts_doc(), user, _schema(list(sites)), effort=effort)


_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_UNSTACKABLE = ("_bed", "boat", "minecart", "saddle", "_bucket", "spyglass", "brush", "flint_and_steel",
                "_sword", "_pickaxe", "_axe", "_shovel", "_hoe", "shears", "_helmet", "_chestplate")
_STACK16 = ("_sign", "_banner", "ender_pearl", "snowball", "egg", "honey_bottle", "bucket")


def _block_id(raw: str) -> str:
    bid = re.sub(r"[^a-z0-9_:]", "", re.sub(r"[\s-]+", "_", str(raw).lower().strip()))
    return bid if ":" in bid else f"minecraft:{bid}"


def _stack(bid: str) -> int:
    short = bid.split(":")[-1]
    if short in ITEMS:
        return ITEMS[short][2]
    if short.endswith(_UNSTACKABLE):
        return 1
    if short.endswith(_STACK16):
        return 16
    return 64


def _color(raw: str) -> str:
    return raw if _HEX.match(str(raw)) else "#8a8a8a"


def _claude_card(a: Analysis, data: dict, sites: dict[str, Site], prompt: str) -> dict:
    site = sites.get(data.get("site")) or sites["here"]
    order = list(ROLES)
    palette = sorted(
        ({"role": p["role"], "role_label": ROLES[p["role"]], "id": _block_id(p["block_id"]),
          "name": p["name"], "color": _color(p["color"])} for p in data["palette"] if p.get("role") in ROLES),
        key=lambda p: order.index(p["role"]),
    )
    objets = []
    for m in data["materials"]:
        if int(m["count"]) <= 0 or m.get("group") == "construction":
            continue
        bid = _block_id(m["block_id"])
        objets.append({"id": bid, "name": m["name"], "color": _color(m["color"]),
                       "count": int(m["count"]), "stack": _stack(bid), "group": "objets", "roles": [], "hint": ""})
    site_key = data.get("site") if data.get("site") in sites else "here"
    parts = [p for p in (normalize(q) for q in (data.get("parts") or [])[:MAX_PARTS]) if p]
    from .models import g_generic
    model = {"parts": parts or g_generic(),
             "rot": front_rotation(a, "", site_key in ("shore", "riverbank"), site.x, site.z),
             "anchor": "seabed" if site_key == "seabed" or (site_key == "here" and "underwater" in a.tags) else "ground",
             "level": True, "x": site.x, "z": site.z}
    counts = realize(a, model, palette, with_voxels=False)["counts"]
    materials = materials_from_counts(counts, palette, objets)
    digest = hashlib.sha1(f"{a.seed}:{a.x}:{a.z}:{prompt}".encode()).hexdigest()[:10]
    return {
        "id": f"claude-{digest}",
        "origin": "claude",
        "name": data["name"],
        "pitch": data["pitch"],
        "score": None,
        "reasons": data["reasons"][:5],
        "theme": {"id": "custom", "label": data["style"]},
        "palette": palette,
        "size": data["size"],
        "footprint": data["footprint"],
        "difficulty": min(5, max(1, int(data["difficulty"]))),
        "duration": data["duration"],
        "features": data["features"],
        "steps": data["steps"],
        "site": site_dict(site),
        "tips": data["tips"],
        "materials": materials,
        "model": model,
    }


_cache: OrderedDict = OrderedDict()
_cache_lock = threading.Lock()


def from_prompt(a: Analysis, prompt: str, effort: str = claude.DEFAULT_EFFORT) -> dict:
    """{"suggestion": card | None, "source": "claude" | "catalogue", "notice": str | None}"""
    prompt = prompt.strip()[:PROMPT_MAX]
    status = claude_status()
    if status["available"]:
        effort = claude.effort_level(effort)
        key = (a.seed, a.version, a.x, a.z, effort, " ".join(prompt.lower().split()))
        with _cache_lock:
            if key in _cache:
                _cache.move_to_end(key)
                return _cache[key]
        sites = _sites(a)
        try:
            data = _ask_claude(a, prompt, sites, effort)
            result = {"suggestion": _claude_card(a, data, sites, prompt), "source": "claude", "notice": None}
            with _cache_lock:
                _cache[key] = result
                while len(_cache) > 64:
                    _cache.popitem(last=False)
            return result
        except (IdeaError, ValueError, KeyError) as e:
            reason = str(e) if isinstance(e, IdeaError) else "réponse de Claude illisible"
            suggestion, notice = match_prompt(a, prompt)
            fallback = f"Claude n'a pas pu répondre ({reason})."
            return {"suggestion": suggestion, "source": "catalogue",
                    "notice": f"{fallback} {notice or 'Voici l’idée du catalogue la plus proche de votre demande.'}"}

    suggestion, notice = match_prompt(a, prompt)
    return {"suggestion": suggestion, "source": "catalogue", "notice": notice}

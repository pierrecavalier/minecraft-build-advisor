"""Change a build's 3D model from a comment (« ajoute une tour à gauche et un jardin derrière »).

With Claude configured, Claude rewrites the list of parts; otherwise (or if Claude fails)
the comment is read with keywords: each clause adds, removes or changes one kind of part.
"""

from __future__ import annotations

import json
import re

from . import claude
from .ideas import _norm
from .models import MAX_PARTS, P, _rotate, normalize, part_bounds, part_schema, parts_doc, part_top

SOLID = {"room", "tower", "pyramid", "mushroom", "box", "deck", "field", "pool", "ship", "well", "roof", "stairs"}
SIDE_WORDS = [  # local frame: the viewer faces the door (front = +z), so their left is -x
    ("gauche", (-1, 0), "à gauche"), ("droite", (1, 0), "à droite"),
    ("devant", (0, 1), "devant"), ("avant", (0, 1), "devant"), ("facade", (0, 1), "devant"),
    ("entree", (0, 1), "devant l'entrée"), ("derriere", (0, -1), "derrière"), ("arriere", (0, -1), "derrière"),
]
CARDINALS = [("nord", (0, -1)), ("sud", (0, 1)), ("est", (1, 0)), ("ouest", (-1, 0))]
SIDE_LABEL = {(-1, 0): "à gauche", (1, 0): "à droite", (0, 1): "devant", (0, -1): "derrière"}
REMOVE = ("enleve", "enlever", "retire", "retirer", "supprime", "supprimer", "sans ", "pas de", "vire ", "efface",
          "demolis", "detruis", "ote ", "oter ")
MODIFIERS = {"windows", "roof", "floor", "bigger"}
ADD = ("ajoute", "ajouter", "rajoute", "mets", "mettre", "met ", "construis", "place", "installe", "fais",
       "fait ", "cree", "veux", "voudrais", "aimerais", "avec")


# ---------------------------------------------------------------- helpers

def _has(text: str, words) -> bool:
    """Words match at the start of a word; a trailing space forces the end of the word."""
    return any(f" {w}" in text for w in words)


def _main(parts):
    best, area = None, -1
    for p in parts:
        if p["kind"] in ("room", "tower", "pyramid", "mushroom"):
            x0, z0, x1, z1 = part_bounds(p)
            a = (x1 - x0 + 1) * (z1 - z0 + 1) * (2 if p["y"] <= 0 else 1)
            if a > area:
                best, area = p, a
    return best


def _bbox(parts):
    boxes = [part_bounds(p) for p in parts if p["kind"] in SOLID] or [(-4, -4, 4, 4)]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def _beside(bb, side, w, d, gap=2):
    """North-west corner of a w×d rectangle next to the bounding box, on that side (or corner)."""
    x0, z0, x1, z1 = bb
    sx, sz = side
    x = x1 + gap + 1 if sx > 0 else x0 - gap - w if sx < 0 else (x0 + x1) // 2 - w // 2
    z = z1 + gap + 1 if sz > 0 else z0 - gap - d if sz < 0 else (z0 + z1) // 2 - d // 2
    return x, z


def _side(text, rot, default):
    """Side asked for, in the local frame, combining left/right with front/back (or cardinals)."""
    sx = sz = 0
    words = []
    for word, (vx, vz), label in SIDE_WORDS:
        if f" {word}" in text and ((vx and not sx) or (vz and not sz)):
            sx, sz = sx or vx, sz or vz
            words.append(label)
    for word, (wx, wz) in CARDINALS:
        if re.search(rf" (au|a l|vers l|vers le|cote|du|de l|coin|plein|nord|sud) {word} ", text):
            lx, lz = _rotate(wx, wz, (4 - rot) % 4)
            if (lx and not sx) or (lz and not sz):
                sx, sz = sx or lx, sz or lz
                words.append({"nord": "au nord", "sud": "au sud", "est": "à l'est", "ouest": "à l'ouest"}[word])
    if not (sx or sz):
        return default, SIDE_LABEL[default]
    return (sx, sz), " et ".join(words)


def _roof_of(parts, main):
    if not main:
        return None
    for p in parts:
        if p["kind"] == "roof" and p["x"] == main["x"] and p["z"] == main["z"] and p["w"] == main["w"]:
            return p
    return None


def _shift_above(parts, main, dy):
    """Move what stands on top of the main building (roof, chimney top…) by dy."""
    top = main["y"] + main["h"]
    mx0, mz0, mx1, mz1 = part_bounds(main)
    for p in parts:
        if p is main:
            continue
        x0, z0, x1, z1 = part_bounds(p)
        overlaps = x0 <= mx1 and x1 >= mx0 and z0 <= mz1 and z1 >= mz0
        if overlaps and p["y"] > top - 1:
            p["y"] += dy
        elif overlaps and p["kind"] == "box" and p["y"] + p["h"] > top:
            p["h"] = max(1, p["h"] + dy)  # a chimney grows with the house


def _theme_tree(theme):
    return {"japanese": "cherry", "desert": "palm", "tropical": "palm", "pirate": "palm", "savanna": "oak",
            "nordic": "spruce", "alpine": "spruce", "mountain": "spruce", "ice": "spruce"}.get(theme, "oak")


# ---------------------------------------------------------------- features

def f_tower(ctx, side, label):
    main = ctx["main"]
    bb = part_bounds(main) if main else ctx["bb"]
    left, back = side[0] < 0, side[1] < 0
    x, z = (bb[0] if left else bb[2]), (bb[1] if back else bb[3])
    big = _has(ctx["text"], ("donjon",))
    r = (2 if bb[2] - bb[0] < 9 else 3) + (1 if big else 0)
    h = (part_top(main) - main["y"] if main else 10) + (10 if big else 5)
    styles = [p["style"] for p in ctx["parts"] if p["kind"] == "tower"]
    style = "crenel+nodoor" if big or any("crenel" in s for s in styles) else "cone+nodoor"
    where = f"au coin {'arrière' if back else 'avant'} {'gauche' if left else 'droit'}"
    return [P("tower", "donjon" if big else "tour", x=x, z=z, r=r, h=min(60, h), style=style)], \
        f"{'un donjon' if big else 'une tour ronde'} {where}"


def f_floor(ctx, side, label, sign=1):
    main = ctx["main"]
    if not main:
        return None
    step = 5 if main["kind"] == "tower" else 4
    if sign < 0 and main["h"] - step < 3:
        return [], "impossible de baisser davantage le bâtiment principal"
    main["h"] = min(60, main["h"] + sign * step)
    _shift_above(ctx["parts"], main, sign * step)
    return [], ("un étage de plus" if sign > 0 else "un étage de moins") + f" ({step} blocs)"


def f_chimney(ctx, side, label):
    main = ctx["main"]
    if not main or main["kind"] != "room":
        return None
    x = main["x"] + main["w"] - 2 if side[0] > 0 else main["x"] + 1
    z = main["z"] + main["d"] // 2
    top = main["y"] + main["h"] + max(main["w"], main["d"]) // 2 + 4
    return [P("box", "cheminée", role="base", x=x, y=main["y"], z=z, w=1, h=top - main["y"], d=1)], "une cheminée"


def f_garden(ctx, side, label):
    flowers = _has(ctx["text"], ("fleur", "parterre", "massif", "rose"))
    w, d = (7, 3) if flowers else (7, 5)
    x, z = _beside(ctx["bb"], side, w, d)
    return [P("field", "parterre" if flowers else "potager", x=x, z=z, w=w, d=d,
              style="flowers" if flowers else "fence")], ("un parterre de fleurs " if flowers else "un potager clôturé ") + label


def f_pool(ctx, side, label):
    fountain = _has(ctx["text"], ("fontaine",))
    w, d = (5, 5) if fountain else (7, 5)
    x, z = _beside(ctx["bb"], side, w, d)
    out = [P("pool", "fontaine" if fountain else "bassin", x=x, z=z, w=w, d=d)]
    if fountain:
        out.append(P("box", "fontaine", role="deco", x=x + 2, y=0, z=z + 2, w=1, h=2, d=1))
    return out, ("une fontaine " if fountain else "un bassin ") + label


def f_well(ctx, side, label):
    x, z = _beside(ctx["bb"], side, 3, 3)
    return [P("well", "puits", x=x, z=z, w=3)], f"un puits {label}"


def f_balcony(ctx, side, label):
    main = ctx["main"]
    if not main or main["kind"] != "room":
        return None
    if main["h"] >= 7:
        return [P("deck", "balcon", x=main["x"], y=main["y"] + 4, z=main["z"] + main["d"], w=main["w"], d=2,
                  style="noposts")], "un balcon à l'étage"
    return [P("deck", "terrasse", x=main["x"], y=0, z=main["z"] + main["d"], w=main["w"], d=4)], "une terrasse devant"


def f_fence(ctx, side, label):
    if any(p["kind"] in ("fence", "enclosure") for p in ctx["parts"]):
        return [], "il y a déjà une clôture"
    x0, z0, x1, z1 = ctx["bb"]
    return [P("fence", "clôture", x=x0 - 3, z=z0 - 3, w=x1 - x0 + 7, d=z1 - z0 + 7)], "une clôture tout autour"


def f_wall(ctx, side, label):
    x0, z0, x1, z1 = ctx["bb"]
    return [P("enclosure", "muraille", x=x0 - 4, z=z0 - 4, w=x1 - x0 + 9, d=z1 - z0 + 9, h=6)], \
        "une muraille crénelée tout autour"


def f_lights(ctx, side, label):
    x0, z0, x1, z1 = ctx["bb"]
    return [P("lights", "lanternes", x=x0 - 2, z=z0 - 2, w=x1 - x0 + 5, d=z1 - z0 + 5)], "des lanternes tout autour"


def f_trees(ctx, side, label):
    t = ctx["text"]
    style = "spruce" if _has(t, ("sapin",)) else "palm" if _has(t, ("palmier",)) else \
        "cherry" if _has(t, ("cerisier",)) else _theme_tree(ctx["theme"])
    x0, z0, x1, z1 = ctx["bb"]
    spots = [(x0 - 4, z0 - 4), (x1 + 4, z0 - 4), (x0 - 4, z1 + 4), (x1 + 4, z1 + 4)]
    if side != (0, 1) or _has(t, ("gauche", "droite", "derriere", "nord", "sud", "est ", "ouest")):
        sx, sz = side
        spots = [(x, z) for x, z in spots if (sx == 0 or (x > x1) == (sx > 0)) and (sz == 0 or (z > z1) == (sz > 0))]
    return [P("tree", "arbre", x=x, z=z, h=6, r=3, style=style) for x, z in spots], \
        f"{len(spots)} arbre{'s' if len(spots) > 1 else ''}" + ("" if len(spots) == 4 else f" {label}")


def f_path(ctx, side, label):
    x0, z0, x1, z1 = ctx["bb"]
    main = ctx["main"]
    cx = main["x"] + main["w"] // 2 if main and main["kind"] == "room" else (x0 + x1) // 2
    front = main["z"] + main["d"] if main and main["kind"] == "room" else z1 + 1
    return [P("path", "chemin", x=cx - 1, z=front, w=3, d=max(4, z1 + 9 - front))], "un chemin depuis la porte"


def f_dock(ctx, side, label):
    x, z = _beside(ctx["bb"], side, 5, 12, gap=0)
    return [P("deck", "ponton", x=x, z=z, w=5, d=12)], f"un ponton {label}"


def f_annex(ctx, side, label):
    t = ctx["text"]
    words = ("grange", "ecurie", "etable", "atelier", "remise", "garage", "cabane", "abri", "forge", "dependance",
             "maison", "chapelle", "boutique", "auberge", "taverne")
    tag = next((w for w in words if f" {w}" in t), "annexe")
    tag = {"ecurie": "écurie", "etable": "étable", "dependance": "dépendance"}.get(tag, tag)
    big = tag in ("grange", "ecurie", "écurie", "auberge", "taverne", "maison")
    w, d, h = (9, 7, 4) if big else (7, 5, 3)
    x, z = _beside(ctx["bb"], side, w, d)
    out = [P("room", tag, x=x, z=z, w=w, d=d, h=h), P("roof", f"toit ({tag})", x=x, y=h + 1, z=z, w=w, d=d)]
    if tag in ("écurie", "étable"):
        out.append(P("fence", "enclos", x=x - 1, z=z + d + 1, w=w + 2, d=7))
    article = "une" if tag in ("grange", "écurie", "étable", "remise", "cabane", "forge", "dépendance", "maison",
                               "chapelle", "boutique", "auberge", "taverne", "annexe") else "un"
    return out, f"{article} {tag} {label}"


def f_greenhouse(ctx, side, label):
    x, z = _beside(ctx["bb"], side, 9, 7)
    return [P("room", "serre", x=x, z=z, w=9, d=7, h=4, style="glass"),
            P("roof", "verrière", role="glass", x=x, y=5, z=z, w=9, d=7),
            P("field", "cultures", x=x + 1, z=z + 1, w=7, d=5)], f"une serre {label}"


def f_flag(ctx, side, label):
    main = ctx["main"]
    if not main:
        return None
    x0, z0, x1, z1 = part_bounds(main)
    return [P("flag", "drapeau", x=(x0 + x1) // 2, y=part_top(main), z=(z0 + z1) // 2, h=6)], "un drapeau au sommet"


def f_roof_style(ctx, side, label):
    t = ctx["text"]
    main = ctx["main"]
    roof = _roof_of(ctx["parts"], main)
    if _has(t, ("plat",)):
        style, name = "flat", "un toit plat"
    elif _has(t, ("dome", "coupole")):
        style, name = "dome", "un toit en dôme"
    elif _has(t, ("crenea", "crenel")):
        style, name = "crenel", "des créneaux"
    elif _has(t, ("croupe", "quatre pans", "pyramid")):
        style, name = "hip", "un toit à quatre pans"
    elif _has(t, ("pagode", "recourb", "asiat", "japon")):
        style, name = "curved", "un toit recourbé de pagode"
    else:
        style, name = "steep", "un toit plus pentu"
    if main and main["kind"] == "tower":
        main["style"] = "+".join([s for s in main["style"].split("+") if s not in
                                  ("cone", "crenel", "flat", "dome", "lantern", "none")] +
                                 [{"steep": "cone", "hip": "cone", "curved": "cone"}.get(style, style)])
        return [], name
    if not roof:
        return None
    roof["style"] = style
    return [], name


def f_windows(ctx, side, label, remove=False):
    main = ctx["main"]
    if not main or main["kind"] not in ("room", "tower"):
        return None
    toks = [s for s in main["style"].split("+") if s and s not in ("many", "plain", "glass", "glassblock")]
    if remove:
        toks.append("plain")
        name = "fenêtres retirées du bâtiment principal"
    elif _has(ctx["text"], ("vitre", "verre", "baie")):
        toks.append("glass")
        name = "des murs vitrés"
    else:
        toks.append("many")
        name = "plus de fenêtres"
    main["style"] = "+".join(toks)
    return [], name


def f_bigger(ctx, side, label, sign=1):
    main = ctx["main"]
    if not main or main["kind"] not in ("room", "pyramid", "tower", "mushroom"):
        return None
    roof = _roof_of(ctx["parts"], main)
    if main["kind"] in ("tower", "mushroom"):
        main["r"] = max(2, main["r"] + sign)
    else:
        if sign < 0 and min(main["w"], main["d"]) <= 6:
            return [], "le bâtiment principal est déjà petit"
        for p in filter(None, (main, roof)):
            p["x"] -= 2 * sign
            p["z"] -= 2 * sign
            p["w"] += 4 * sign
            p["d"] += 4 * sign
        if roof and sign > 0:
            roof["y"] = main["y"] + main["h"] + 1
    return [], "un bâtiment principal plus grand" if sign > 0 else "un bâtiment principal plus petit"


def f_bridge(ctx, side, label):
    x, z = _beside(ctx["bb"], side, 3 if side[1] else 15, 15 if side[1] else 3, gap=0)
    return [P("deck", "pont", x=x, z=z, w=3 if side[1] else 15, d=15 if side[1] else 3)], f"un pont {label}"


def f_statue(ctx, side, label):
    x, z = _beside(ctx["bb"], side, 3, 3, gap=3)
    return [P("box", "socle", role="base", x=x, y=0, z=z, w=3, h=1, d=3),
            P("box", "statue", role="accent", x=x + 1, y=1, z=z + 1, w=1, h=4, d=1)], f"une statue {label}"


def f_arch(ctx, side, label):
    x0, z0, x1, z1 = ctx["bb"]
    torii = _has(ctx["text"], ("torii", "japon"))
    return [P("arch", "portique", x=(x0 + x1) // 2 - 3, z=z1 + 4, w=7, h=6, style="torii" if torii else "")], \
        "un portique devant l'entrée"


def f_ship(ctx, side, label):
    x0, z0, x1, z1 = ctx["bb"]
    return [P("ship", "navire", x=(x0 + x1) // 2 - 10, z=z1 + 10, w=21, d=7, style="float")], "un navire devant"


def f_windmill(ctx, side, label):
    x, z = _beside(ctx["bb"], side, 7, 7)
    return [P("tower", "moulin", x=x + 3, z=z + 3, r=2, h=10, style="cone"),
            P("blades", "ailes du moulin", x=x + 3, y=8, z=z + 6, r=5)], f"un moulin {label}"


def f_lighthouse(ctx, side, label):
    x, z = _beside(ctx["bb"], side, 7, 7)
    return [P("tower", "phare", x=x + 3, z=z + 3, r=3, h=18, style="lantern+striped")], f"un phare {label}"


def f_belfry(ctx, side, label):
    main = ctx["main"]
    x, z = _beside(ctx["bb"], side, 5, 5, gap=0)
    return [P("tower", "clocher", x=x + 2, z=z + 2, r=2, h=(main["h"] if main else 6) + 8, style="cone")], \
        f"un clocher {label}"


# (name, words that trigger it, words that find its parts for removal, builder, default side)
FEATURES = [
    ("windows", ("fenetre", "vitre", "baie", "en verre"), (), f_windows, (0, 1)),
    ("roof", ("toit", "toiture", "dome", "coupole", "crenea", "crenel"), ("toit",), f_roof_style, (0, 1)),
    ("floor", ("etage", "niveau", "plus haut", "plus haute", "surelev", "moins haut", "moins haute", "plus bas"),
     (), f_floor, (0, 1)),
    ("bigger", ("plus grand", "plus large", "agrandi", "plus petit", "plus etroit", "reduis", "retreci"), (),
     f_bigger, (0, 1)),
    ("chimney", ("cheminee",), ("cheminee",), f_chimney, (-1, 0)),
    ("belfry", ("clocher",), ("clocher",), f_belfry, (1, 0)),
    ("lighthouse", ("phare",), ("phare",), f_lighthouse, (1, 0)),
    ("windmill", ("moulin", "eolienne"), ("moulin", "ailes"), f_windmill, (1, 0)),
    ("tower", ("tour ", "tours ", "tourelle", "donjon"), ("tour ", "tourelle", "donjon"), f_tower, (1, 0)),
    ("greenhouse", ("serre",), ("serre", "verriere"), f_greenhouse, (-1, 0)),
    ("garden", ("jardin", "potager", "champ", "culture", "legume", "ble ", "fleur", "parterre", "massif"),
     ("potager", "champ", "jardin", "parterre", "massif", "culture"), f_garden, (-1, 0)),
    ("pool", ("bassin", "piscine", "fontaine", "etang", "mare "), ("bassin", "fontaine", "oasis"), f_pool, (1, 0)),
    ("well", ("puits",), ("puits",), f_well, (1, 0)),
    ("balcony", ("balcon", "terrasse", "veranda"), ("balcon", "terrasse", "veranda"), f_balcony, (0, 1)),
    ("wall", ("muraille", "rempart", "enceinte", "fortif"), ("muraille", "rempart"), f_wall, (0, 1)),
    ("fence", ("cloture", "barriere", "enclos", "palissade", "grille"), ("cloture", "enclos", "palissade", "grille"),
     f_fence, (0, 1)),
    ("lights", ("lanterne", "lampadaire", "eclairage", "lumiere", "lampe", "torche", "lampion"),
     ("lanterne", "balise"), f_lights, (0, 1)),
    ("trees", ("arbre", "foret", "verger", "sapin", "palmier", "cerisier"), ("arbre", "cerisier", "palmier", "sapin"),
     f_trees, (0, 1)),
    ("path", ("chemin ", "chemins", "allee", "sentier", "route"), ("chemin ", "allee", "rue "), f_path, (0, 1)),
    ("dock", ("ponton", "quai", "jetee", "embarcadere"), ("ponton", "quai"), f_dock, (0, 1)),
    ("bridge", ("pont ", "ponts", "passerelle"), ("pont ", "passerelle"), f_bridge, (0, 1)),
    ("annex", ("grange", "ecurie", "etable", "atelier", "remise", "garage", "cabane", "abri", "forge", "dependance",
               "annexe", "aile", "extension", "chapelle", "boutique", "auberge", "taverne", "maison"),
     ("annexe", "grange", "ecurie", "etable", "atelier", "remise", "garage", "cabane", "abri", "forge", "dependance",
      "chapelle", "boutique", "auberge", "taverne"), f_annex, (1, 0)),
    ("flag", ("drapeau", "banniere", "etendard"), ("drapeau",), f_flag, (0, 1)),
    ("statue", ("statue",), ("statue", "socle"), f_statue, (0, 1)),
    ("arch", ("portique", "arche", "torii", "portail"), ("portique", "torii", "arche"), f_arch, (0, 1)),
    ("ship", ("bateau", "navire", "galion"), ("navire",), f_ship, (0, 1)),
]

EXAMPLES = ("ajoute une tour à gauche", "un jardin derrière", "un étage de plus", "une cheminée",
            "des lanternes", "une clôture", "un toit plat", "enlève le chemin")


def keyword_edit(model: dict, comment: str, theme: str = "") -> tuple[dict, list[str], list[str]]:
    """(new model, what was done, clauses not understood)."""
    parts = [dict(p) for p in model["parts"]]
    rot = model.get("rot", 0)
    done, unknown = [], []
    intent = "add"
    for clause in re.split(r"[,;.!]| et | puis | ainsi que | aussi ", comment):
        text = _norm(clause)
        if not text.strip():
            continue
        if _has(text, REMOVE):
            intent = "remove"
        elif _has(text, ADD):
            intent = "add"
        modifier_down = _has(text, ("moins haut", "moins haute", "plus bas", "plus petit", "plus etroit", "reduis",
                                    "retreci", "enleve un etage", "retire un etage"))
        matches = [f for f in FEATURES if _has(text, f[1])]
        modifiers = [f for f in matches if f[0] in MODIFIERS]
        additive = [f for f in matches if f[0] not in MODIFIERS]
        # "une tour avec un toit pointu" adds a tower; "la tour plus haute" changes the building.
        if modifiers and (not additive or _has(text, ("plus ", "moins "))):
            feature = modifiers[0]
        else:
            feature = additive[0] if additive else None
        if not feature:
            unknown.append(clause.strip())
            continue
        name, _, tag_words, builder, default_side = feature
        side, label = _side(text, rot, default_side)
        ctx = {"parts": parts, "main": _main(parts), "bb": _bbox(parts), "text": text, "theme": theme}
        if intent == "remove" and name in ("windows",):
            res = f_windows(ctx, side, label, remove=True)
        elif name in ("floor", "bigger") and (modifier_down or intent == "remove"):
            res = builder(ctx, side, label, sign=-1)
        elif intent == "remove":
            words = tag_words or feature[1]
            before = len(parts)
            parts[:] = [p for p in parts if not _has(_norm(p["tag"]) + " ", words)]
            n = before - len(parts)
            done.append(f"retiré : {name_fr(name)} ({n} élément{'s' if n > 1 else ''})" if n else
                        f"rien à retirer pour « {clause.strip()} »")
            continue
        else:
            res = builder(ctx, side, label)
        if res is None:
            unknown.append(clause.strip())
            continue
        new_parts, what = res
        room = MAX_PARTS - len(parts)
        parts.extend(new_parts[:max(0, room)])
        if what.startswith(("il y a", "impossible", "le bâtiment")):
            done.append(what)
        else:
            done.append(("ajouté : " if new_parts else "modifié : ") + what)
    return {**model, "parts": parts}, done, unknown


def name_fr(name: str) -> str:
    return {"tower": "les tours", "chimney": "la cheminée", "garden": "le jardin", "pool": "le bassin",
            "well": "le puits", "balcony": "le balcon / la terrasse", "fence": "la clôture", "wall": "la muraille",
            "lights": "les lanternes", "trees": "les arbres", "path": "le chemin", "dock": "le ponton",
            "annex": "l'annexe", "greenhouse": "la serre", "flag": "le drapeau", "roof": "le toit",
            "statue": "la statue", "arch": "le portique", "ship": "le navire", "windmill": "le moulin",
            "lighthouse": "le phare", "belfry": "le clocher", "bridge": "le pont"}.get(name, name)


# ---------------------------------------------------------------- Claude

SYSTEM = """Tu modifies le modèle 3D d'un build Minecraft (Java 1.21) selon le commentaire d'un joueur francophone.
Le modèle est une liste de parties simples ; renvoie la liste complète mise à jour (les parties inchangées
recopiées telles quelles), en ne changeant que ce que le commentaire demande, de façon cohérente avec le reste :
une tour ajoutée touche le bâtiment, un étage ajouté remonte le toit, etc.
« À gauche » et « à droite » s'entendent face à la porte (gauche = -x, droite = +x, devant = +z, derrière = -z).
Dans changes, écris en français et en quelques mots ce que tu as fait (« ajouté : une tour ronde au coin avant gauche »).
Si la demande est impossible ou sans rapport avec la construction, renvoie le modèle inchangé et explique-le dans reply.

""" + parts_doc()


def claude_edit(model: dict, comment: str, context: dict, effort: str = claude.DEFAULT_EFFORT) -> tuple[dict, list[str], str]:
    schema = {
        "type": "object",
        "properties": {
            "parts": {"type": "array", "items": part_schema()},
            "changes": {"type": "array", "items": {"type": "string"}},
            "reply": {"type": "string", "description": "Une phrase pour le joueur"},
        },
        "required": ["parts", "changes", "reply"],
        "additionalProperties": False,
    }
    user = ("Build :\n```json\n" + json.dumps(context, ensure_ascii=False, indent=1) + "\n```\n\n"
            "Modèle actuel :\n```json\n" + json.dumps(model["parts"], ensure_ascii=False) + "\n```\n\n"
            f"Commentaire du joueur :\n<commentaire>{comment}</commentaire>")
    data = claude.ask_json(SYSTEM, user, schema, effort=effort)
    parts = [p for p in (normalize(q) for q in data["parts"][:MAX_PARTS]) if p]
    if not parts:
        raise claude.ClaudeError("Claude a renvoyé un modèle vide")
    return {**model, "parts": parts}, [str(c) for c in data["changes"]][:8], str(data["reply"])


def edit(model: dict, comment: str, context: dict, effort: str = claude.DEFAULT_EFFORT) -> dict:
    """{"model", "changes", "unknown", "source", "notice"}"""
    comment = " ".join(comment.split())[:400]
    if claude.status()["available"]:
        try:
            new, changes, reply = claude_edit(model, comment, context, effort)
            return {"model": new, "changes": changes, "unknown": [], "source": "claude", "notice": reply or None}
        except (claude.ClaudeError, KeyError, TypeError, ValueError) as e:
            reason = str(e) if isinstance(e, claude.ClaudeError) else "réponse de Claude illisible"
            new, done, unknown = keyword_edit(model, comment, context.get("theme", ""))
            return {"model": new, "changes": done, "unknown": unknown, "source": "mots-clés",
                    "notice": f"Claude n'a pas pu répondre ({reason}) : commentaire lu par mots-clés."}
    new, done, unknown = keyword_edit(model, comment, context.get("theme", ""))
    notice = None
    if not done:
        notice = ("Je n'ai pas compris ce commentaire. Essayez par exemple : « " + " », « ".join(EXAMPLES[:5]) + " ».")
    return {"model": new, "changes": done, "unknown": unknown, "source": "mots-clés", "notice": notice}

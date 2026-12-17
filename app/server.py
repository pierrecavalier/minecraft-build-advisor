"""HTTP server: serves the web page and the JSON API. Standard library only.

    python3 -m app.server            # http://127.0.0.1:8000
    PORT=9000 HOST=0.0.0.0 python3 -m app.server
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import traceback
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import world
from .analysis import analyze
from .biomes import biome_fr
from .edits import edit as edit_model
from .ideas import PROMPT_MAX, claude_status, from_prompt, surprise
from . import textures
from .models import ROLES, clean_model, materials_from_counts, realize
from .suggest import SIZES, suggest

# The page asks for the same point several times (suggestions, then each 3D preview).
cached_analyze = lru_cache(maxsize=32)(analyze)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
WORLD_LIMIT = 30_000_000


class BadRequest(ValueError):
    pass


def _int_param(q: dict, name: str) -> int:
    raw = (q.get(name) or [""])[0].strip()
    try:
        v = int(float(raw))
    except ValueError:
        raise BadRequest(f"La coordonnée {name.upper()} doit être un nombre.")
    if not -WORLD_LIMIT <= v <= WORLD_LIMIT:
        raise BadRequest(f"La coordonnée {name.upper()} doit être entre -30 000 000 et 30 000 000.")
    return v


def _location(q: dict):
    """Validate seed / version / x / z (parse_qs-style dict) and analyse the terrain there."""
    raw_seed = (q.get("seed") or [""])[0]
    if len(raw_seed) > 128:
        raise BadRequest("La seed est trop longue.")
    try:
        seed = world.parse_seed(raw_seed)
    except ValueError as e:
        raise BadRequest(str(e))
    version = (q.get("version") or [world.DEFAULT_VERSION])[0]
    if version not in world.VERSIONS:
        raise BadRequest(f"Version inconnue : {version}")
    x, z = _int_param(q, "x"), _int_param(q, "z")
    return raw_seed, cached_analyze(seed, version, x, z)


def api_suggest(q: dict) -> dict:
    raw_seed, a = _location(q)
    seed, version, x, z = a.seed, a.version, a.x, a.z
    area = a.area
    used = sorted(set(area.biomes))
    colors = world.biome_colors()
    return {
        "input": {"seed": raw_seed, "seed_value": str(seed), "version": version, "x": x, "z": z},
        "analysis": {
            "y": a.y,
            "biome": a.biome,
            "biome_label": a.biome_label,
            "relief": a.relief,
            "relief_label": a.relief_label,
            "elevation_label": a.elevation_label,
            "water": a.water,
            "nearby_biomes": a.nearby_biomes,
            "structures": [s.__dict__ for s in a.structures[:12]],
            "spawn": {"x": a.spawn[0], "z": a.spawn[1], "distance": a.spawn_distance},
            "tags": sorted(a.tags),
        },
        "map": {
            "x0": area.x0, "z0": area.z0, "size": area.size, "cell": 4,
            "biomes": area.biomes,
            "heights": [round(h, 1) for h in area.heights],
            "legend": {str(b): {"name": world.biome_name(a.mc, b), "label": biome_fr(world.biome_name(a.mc, b)),
                                "color": colors[b]} for b in used},
        },
        "suggestions": suggest(a, size=_size(q)),
    }


def _size(q: dict) -> str | None:
    """The page's size filter: petit, moyen, grand, or nothing for all sizes."""
    size = (q.get("size") or [""])[0]
    return size if size in SIZES else None


def api_surprise(q: dict) -> dict:
    _, a = _location(q)
    exclude = set(filter(None, (q.get("exclude") or [""])[0].split(",")))
    card = surprise(a, exclude, size=_size(q))
    if card is None:
        raise BadRequest("Aucune idée ne peut être placée à cet endroit.")
    return {"suggestion": card}


def api_idea(q: dict) -> dict:
    prompt = (q.get("prompt") or [""])[0].strip()
    if not prompt:
        raise BadRequest("Décrivez ce que vous aimeriez construire.")
    if len(prompt) > PROMPT_MAX:
        raise BadRequest(f"La demande est trop longue ({PROMPT_MAX} caractères au plus).")
    _, a = _location(q)
    result = from_prompt(a, prompt, (q.get("effort") or [""])[0])
    if result["suggestion"] is None:
        raise BadRequest(result["notice"] or "Aucune idée ne peut être placée à cet endroit.")
    return result


_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _text(v, n=80) -> str:
    return str(v or "")[:n]


def _clean_palette(rows) -> list[dict]:
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and r.get("role") in ROLES:
            out.append({"role": r["role"], "role_label": _text(r.get("role_label"), 40), "id": _text(r.get("id")),
                        "name": _text(r.get("name")), "color": r["color"] if _HEX.match(str(r.get("color"))) else "#999999"})
    return out


def _clean_extras(rows) -> list[dict]:
    out = []
    for r in (rows if isinstance(rows, list) else [])[:60]:
        if isinstance(r, dict) and r.get("group") != "construction":
            try:
                count, stack = max(0, int(r.get("count") or 0)), max(1, min(64, int(r.get("stack") or 64)))
            except (TypeError, ValueError):
                continue
            out.append({"id": _text(r.get("id")), "name": _text(r.get("name")), "count": count, "stack": stack,
                        "color": r["color"] if _HEX.match(str(r.get("color"))) else "#999999",
                        "group": "objets", "roles": [], "hint": ""})
    return out


def _built_blocks(materials) -> int:
    return sum(m["count"] for m in materials if m["group"] == "construction")


def api_build(body: dict) -> dict:
    """3D preview of a build (voxels on the terrain) and its block list, after an optional comment."""
    _, a = _location({k: [str(body.get(k, ""))] for k in ("seed", "x", "z", "version")})
    if not isinstance(body.get("model"), dict):
        raise BadRequest("Modèle manquant.")
    model = clean_model(body["model"])
    palette = _clean_palette(body.get("palette"))
    extras = _clean_extras(body.get("materials"))
    comment = _text(body.get("comment"), 400).strip()
    result = {"edit": None}
    if comment:
        before = _built_blocks(materials_from_counts(realize(a, model, palette, with_voxels=False)["counts"],
                                                     palette, []))
        context = {"nom": _text(body.get("name")), "description": _text(body.get("pitch"), 300),
                   "style": _text(body.get("theme_label"), 40), "theme": _text(body.get("theme"), 20),
                   "palette": {p["role"]: p["name"] for p in palette},
                   "terrain": {"biome": a.biome_label, "relief": a.relief_label, "eau": a.water["label"]}}
        res = edit_model(model, comment, context, str(body.get("effort") or ""))
        model = clean_model(res["model"])
        result["edit"] = {k: res[k] for k in ("changes", "unknown", "source", "notice")}
        result["edit"]["before"] = before
    r = realize(a, model, palette)
    materials = materials_from_counts(r["counts"], palette, extras)
    if result["edit"]:
        result["edit"]["after"] = _built_blocks(materials)
    result.update(model=model, materials=materials,
                  render={k: r[k] for k in ("origin", "materials", "voxels", "level", "bounds", "cuts")})
    return result


class Handler(BaseHTTPRequestHandler):
    server_version = "MCBuildAdvisor/1.0"

    def _send(self, status: int, body: bytes, ctype: str, cache: str = "no-store"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: dict):
        self._send(status, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _api(self, fn, q: dict):
        try:
            return self._json(200, fn(q))
        except BadRequest as e:
            return self._json(400, {"error": str(e)})
        except Exception:
            traceback.print_exc()
            return self._json(500, {"error": "Erreur interne du serveur."})

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api/meta":
            return self._json(200, {"versions": list(world.VERSIONS), "default_version": world.DEFAULT_VERSION,
                                    "claude": claude_status()})
        if url.path == "/api/suggest":
            return self._api(api_suggest, parse_qs(url.query))
        if url.path == "/api/surprise":
            return self._api(api_surprise, parse_qs(url.query))
        if url.path == "/api/textures":
            return self._json(200, textures.status())
        m = re.fullmatch(r"/tex/([a-z0-9_]{1,64})\.png", url.path)
        if m:
            data = textures.read(m.group(1))
            if data is None:
                return self._send(404, b"Not found", "text/plain; charset=utf-8", "max-age=3600")
            return self._send(200, data, "image/png", "max-age=86400")
        return self._static(url.path)

    def do_POST(self):
        url = urlparse(self.path)
        if url.path not in ("/api/idea", "/api/build"):
            return self._json(404, {"error": "Introuvable."})
        length = int(self.headers.get("Content-Length") or 0)
        if length > 131_072:
            return self._json(413, {"error": "Requête trop grosse."})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._json(400, {"error": "Corps JSON invalide."})
        if url.path == "/api/build":
            return self._api(api_build, body)
        return self._api(api_idea, {k: [str(v)] for k, v in body.items()})

    def _static(self, path: str):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (WEB_DIR / rel).resolve()
        if WEB_DIR not in target.parents or not target.is_file():
            return self._send(404, b"Not found", "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))


def main():
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"Minecraft Build Advisor sur http://{host}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

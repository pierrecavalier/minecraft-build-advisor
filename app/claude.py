"""Optional calls to Claude (official `anthropic` SDK), with structured JSON output.

The SDK is imported lazily so that the site runs with the standard library alone; every
failure becomes a ClaudeError with a French reason, and callers fall back to keywords.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

MODEL = "claude-opus-5-5"


class ClaudeError(Exception):
    pass


def status() -> dict:
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return {"available": False, "reason": "sdk"}
    # Same sources as the SDK's zero-argument client: environment, then the profiles that
    # `ant auth login` writes to <config_dir>/configs/*.json.
    env = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE",
           "ANTHROPIC_IDENTITY_TOKEN", "ANTHROPIC_IDENTITY_TOKEN_FILE")
    config_dir = Path(os.environ.get("ANTHROPIC_CONFIG_DIR") or Path.home() / ".config" / "anthropic")
    has_credentials = any(os.environ.get(k) for k in env) or any((config_dir / "configs").glob("*.json"))
    return {"available": has_credentials, "reason": None if has_credentials else "credentials"}


def ask_json(system: str, user: str, schema: dict, effort: str = "medium") -> dict:
    """One request whose answer is JSON matching `schema`."""
    import anthropic

    try:
        response = anthropic.Anthropic().with_options(timeout=180.0).beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            # If Claude declines, the request is replayed server-side on Anthropic's
            # recommended fallback model instead of coming back as a refusal.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            thinking={"type": "adaptive"},
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            system=system,
            messages=[{"role": "user", "content": user}],
        )
    except anthropic.AuthenticationError:
        raise ClaudeError("la clé ou la connexion Anthropic est refusée")
    except anthropic.RateLimitError:
        raise ClaudeError("trop de demandes à Claude pour le moment, réessayez dans un instant")
    except anthropic.APIStatusError as e:
        raise ClaudeError(f"Claude a répondu une erreur {e.status_code}")
    except anthropic.APIConnectionError:
        raise ClaudeError("impossible de joindre l'API Anthropic (réseau)")
    except TypeError as e:  # raised by the client when no credentials can be found
        if "authentication" in str(e).lower():
            raise ClaudeError("aucune clé ni connexion Anthropic n'est configurée")
        raise

    if response.stop_reason == "refusal":
        raise ClaudeError("Claude a décliné cette demande")
    if response.stop_reason == "max_tokens":
        raise ClaudeError("la réponse de Claude a été coupée")
    text = next((b.text for b in response.content if b.type == "text"), None)
    if not text:
        raise ClaudeError("réponse vide de Claude")
    try:
        return json.loads(text)
    except ValueError:
        raise ClaudeError("réponse de Claude illisible")

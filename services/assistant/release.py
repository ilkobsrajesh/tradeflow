"""Picks the prompt version for a request: an eval's explicit choice, else the flagd flag assistant-prompt, else the default."""
import os
import uuid
from pathlib import Path

import httpx

from telemetry import log

PROMPTS = {p.stem: p.read_text() for p in (Path(__file__).parent / "prompts").glob("*.md")}
DEFAULT = os.environ.get("PROMPT_VERSION", "v1.1")
assert DEFAULT in PROMPTS
flagd = httpx.Client(base_url=os.environ.get("FLAGD_URL", "http://flagd.tradeflow.svc.cluster.local:8016"), timeout=0.5)


def pick(requested=""):
    """Returns (version, reason). A flag problem never fails a request: the default is used."""
    if requested:
        return requested, "requested"
    try:
        # A random key per request, so the flag's percentage applies to requests, not to clients.
        r = flagd.post("/ofrep/v1/evaluate/flags/assistant-prompt", json={"context": {"targetingKey": str(uuid.uuid4())}})
        version = r.raise_for_status().json()["value"]
        if version in PROMPTS:
            return version, "flag"
        log.warning("flag names an unknown prompt", extra={"fields": {"prompt_version": str(version)}})
    except Exception as e:
        log.warning("flag not available", extra={"fields": {"error": type(e).__name__}})
    return DEFAULT, "default"

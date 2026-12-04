"""Resolve fund names written by users to AMFI scheme codes in our universe."""
from __future__ import annotations

import difflib
import re
from functools import lru_cache

from fundsense.db import query_df

STOP = {"fund", "direct", "plan", "growth", "option", "the", "mutual", "-", "scheme", "mf"}


def _key(name: str) -> str:
    words = re.findall(r"[a-z0-9&]+", name.lower())
    return " ".join(w for w in words if w not in STOP)


@lru_cache(maxsize=1)
def _schemes() -> list[dict]:
    return query_df("SELECT scheme_code, scheme_name, amc, category, benchmark FROM schemes").to_dict("records")


def clear_cache() -> None:
    _schemes.cache_clear()


def resolve(name: str, cutoff: float = 0.6) -> dict | None:
    if not name:
        return None
    schemes = _schemes()
    if str(name).isdigit():
        return next((s for s in schemes if s["scheme_code"] == int(name)), None)
    target = _key(name)
    keys = {_key(s["scheme_name"]): s for s in schemes}
    # exact containment first (e.g. "parag parikh flexi cap")
    contained = [s for k, s in keys.items() if target and target in k]
    if len(contained) == 1:
        return contained[0]
    if contained:
        return min(contained, key=lambda s: len(_key(s["scheme_name"])))
    best = difflib.get_close_matches(target, list(keys), n=1, cutoff=cutoff)
    return keys[best[0]] if best else None

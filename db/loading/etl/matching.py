"""Entity resolution for two sources that share no field.

Rules are deterministic on purpose: same inputs in any order must produce the
same clusters, or a rerun rewrites the table differently and the pipeline is
no longer idempotent.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from difflib import SequenceMatcher
from itertools import combinations
from typing import Any, Iterable, Sequence

THRESHOLD = 0.72


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def name_tokens(name: str | None) -> list[str]:
    return [t for t in re.split(r"[^0-9a-z]+", _fold(name or "")) if t]


def name_similarity(a: str | None, b: str | None) -> float:
    left, right = sorted(name_tokens(a)), sorted(name_tokens(b))
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, " ".join(left), " ".join(right)).ratio()


def email_local(email: str | None) -> str:
    return (email or "").split("@")[0]


def email_domain(email: str | None) -> str:
    parts = (email or "").split("@")
    return parts[-1] if len(parts) == 2 else ""


def score(a: dict[str, Any], b: dict[str, Any]) -> float:
    """0..1. Two strong signals, one fuzzy path, and one veto."""
    email_a, email_b = a.get("email"), b.get("email")
    if email_a and email_b and email_a == email_b:
        return 1.0

    phone_a, phone_b = a.get("phone"), b.get("phone")
    if phone_a and phone_b and phone_a == phone_b:
        return 0.95

    name = name_similarity(a.get("name"), b.get("name"))
    local = SequenceMatcher(
        None, email_local(email_a), email_local(email_b)
    ).ratio()
    base = 0.8 if name >= 0.92 else 0.6 * name + 0.3 * local

    # A veto: two different corporate domains are evidence of two humans, no
    # matter how alike the names are.
    if email_a and email_b and email_domain(email_a) != email_domain(email_b):
        base = min(base, 0.55)
    return round(base, 3)


def blocking_keys(record: dict[str, Any]) -> set[str]:
    """Cheap keys so we never compare all pairs. Blocking, not matching."""
    keys: set[str] = set()
    if record.get("email"):
        keys.add(f"domain:{email_domain(record['email'])}")
        keys.add(f"local:{email_local(record['email'])}")
    if record.get("phone"):
        keys.add(f"phone:{record['phone'][-9:]}")
    tokens = name_tokens(record.get("name"))
    if tokens:
        keys.add(f"token:{tokens[0]}")
        keys.add(f"token:{tokens[-1]}")
    return keys


def cluster(
    records: Sequence[dict[str, Any]], threshold: float = THRESHOLD
) -> list[list[dict[str, Any]]]:
    """Union-find over candidate pairs, so A~B and B~C yield one entity, and
    the result does not depend on input order."""
    ordered = sorted(records, key=lambda r: (r["source"], str(r["id"])))
    parent = list(range(len(ordered)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        root_i, root_j = find(i), find(j)
        if root_i != root_j:
            parent[max(root_i, root_j)] = min(root_i, root_j)

    blocks: dict[str, list[int]] = {}
    for index, record in enumerate(ordered):
        for key in blocking_keys(record):
            blocks.setdefault(key, []).append(index)

    for members in blocks.values():
        for i, j in combinations(members, 2):
            if find(i) != find(j) and score(ordered[i], ordered[j]) >= threshold:
                union(i, j)

    groups: dict[int, list[dict[str, Any]]] = {}
    for index, record in enumerate(ordered):
        groups.setdefault(find(index), []).append(record)
    return [groups[root] for root in sorted(groups)]


def entity_id(group: Iterable[dict[str, Any]]) -> str:
    """Deterministic given the members. It changes when membership changes,
    which is why the loader replaces the snapshot instead of appending."""
    parts = sorted(f"{r['source']}:{r['id']}" for r in group)
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]

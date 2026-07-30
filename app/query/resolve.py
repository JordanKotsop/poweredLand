"""LLM entity resolution: clusters registered proprietor names into
beneficial-ownership groups.

LLM trust boundary: `EntityResolver` never emits a number. Its only output is
strings drawn verbatim from the caller-supplied `names` (validated case-exact
against the reply) plus a qualitative `Confidence`. Any member the model
names that isn't in the input is dropped as a hallucination; any input name
the model omits becomes a `Confidence.LOW` singleton group. The Anthropic SDK
is imported only inside `EntityResolver.from_env()` — the rest of this module
(and every unit test) depends only on the injected `complete` callable.

Prompt-injection posture: proprietor names come from CCOD/OCOD, a registry
third parties can write into (a company can be named to read as an
instruction). Those names are interpolated into PROMPT_TEMPLATE, so the
model's reply must never be trusted as authority. Containment is structural
rather than filter-based: the reply may only yield strings that already
appear case-exact in the caller-supplied `names`, plus one of four
`Confidence` values, and it can never emit a number. A hostile name can
therefore mis-cluster a group, but cannot introduce an entity, a figure, or
an instruction into any downstream output.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass

from app.core.models import Confidence

PROMPT_TEMPLATE = """You are resolving registered land-owner names into beneficial ownership groups.

Cluster the proprietor names below into groups that likely share a beneficial owner
(e.g. SPVs, holdcos, and subsidiaries of the same parent). Only use evidence in the
names themselves (shared distinctive tokens, numbered SPV patterns, group suffixes).
Do not invent facts. Every input name must appear in exactly one group.

Return ONLY a JSON object, no prose:
{{"groups": [{{"group_name": "<representative name>", "members": ["<name>", ...],
  "confidence": "high" | "medium" | "low", "rationale": "<one sentence>"}}]}}

Proprietor names:
{names}
"""

_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)

_NOT_CLUSTERED = "not clustered by resolver"


class ResolutionError(RuntimeError):
    """Raised when the LLM reply can't be parsed into a valid resolution."""


@dataclass(frozen=True)
class ResolvedGroup:
    group_name: str
    members: tuple[str, ...]
    confidence: Confidence
    rationale: str


def _strip_fence(text: str) -> str:
    """Tolerate a ```json ... ``` fence around the reply; pass anything else through."""
    stripped = text.strip()
    match = _FENCE_RE.match(stripped)
    return match.group(1) if match else stripped


class EntityResolver:
    """Clusters proprietor names via an injected `complete` callable.

    `complete` takes the built prompt and returns the model's raw text reply.
    Injecting it (rather than owning an Anthropic client directly) keeps the
    parsing/validation logic testable without any live API calls; only
    `from_env()` wires up the real SDK.
    """

    def __init__(self, complete: Callable[[str], str]):
        self._complete = complete

    @classmethod
    def from_env(cls) -> "EntityResolver":
        """Build a resolver backed by the live Anthropic API.

        Reads `ANTHROPIC_API_KEY` (via the SDK's default env lookup) and the
        `RESOLVE_MODEL` env var (defaulting to the cheap Haiku-class model
        used for entity resolution per the routing rule in the spec).
        """
        import os

        import anthropic

        client = anthropic.Anthropic()
        model = os.environ.get("RESOLVE_MODEL", "claude-haiku-4-5")

        def complete(prompt: str) -> str:
            msg = client.messages.create(
                model=model,
                max_tokens=1024,
                messages=[{"role": "user", "content": prompt}],
            )
            return next((b.text for b in msg.content if b.type == "text"), "")

        return cls(complete=complete)

    def resolve(self, names: list[str]) -> list[ResolvedGroup]:
        if not names:
            return []

        prompt = PROMPT_TEMPLATE.format(names="\n".join(names))
        reply = self._complete(prompt)

        try:
            payload = json.loads(_strip_fence(reply))
        except json.JSONDecodeError as exc:
            raise ResolutionError(f"reply was not valid JSON: {exc}") from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("groups"), list):
            raise ResolutionError("reply JSON must be an object with a 'groups' list")

        input_names = set(names)
        seen: set[str] = set()
        groups: list[ResolvedGroup] = []

        for raw in payload["groups"]:
            if not isinstance(raw, dict):
                raise ResolutionError("each group must be a JSON object")
            try:
                group_name = raw["group_name"]
                members_raw = raw["members"]
                confidence_raw = raw["confidence"]
                rationale = raw["rationale"]
            except KeyError as exc:
                raise ResolutionError(f"group missing required field: {exc}") from exc

            if not isinstance(group_name, str) or not isinstance(rationale, str):
                raise ResolutionError("'group_name' and 'rationale' must be strings")
            if not isinstance(members_raw, list):
                raise ResolutionError("'members' must be a list")

            # `Confidence(x)` raises ValueError for every bad input, including
            # unhashable ones (Python's EnumMeta converts the internal TypeError),
            # so a TypeError arm here would be dead code.
            try:
                confidence = Confidence(confidence_raw)
            except ValueError as exc:
                raise ResolutionError(f"unknown confidence value: {confidence_raw!r}") from exc
            if confidence is Confidence.ABSENT:
                raise ResolutionError(
                    "resolver may not report ABSENT confidence for a group: ABSENT is "
                    "reserved for missing data, not for a low-confidence assertion"
                )

            # Hallucinated members (not in the caller-supplied names, case-exact) are
            # dropped rather than trusted, as are non-string entries (e.g. a nested
            # list/dict), which would otherwise raise `TypeError: unhashable type`
            # from the `in input_names` check. If nothing real survives, drop the
            # group too -- a group of zero real names carries no information.
            valid_members = tuple(
                m for m in members_raw if isinstance(m, str) and m in input_names
            )
            if not valid_members:
                continue

            seen.update(valid_members)
            groups.append(
                ResolvedGroup(
                    group_name=group_name,
                    members=valid_members,
                    confidence=confidence,
                    rationale=rationale,
                )
            )

        for name in names:
            if name not in seen:
                groups.append(
                    ResolvedGroup(
                        group_name=name,
                        members=(name,),
                        confidence=Confidence.LOW,
                        rationale=_NOT_CLUSTERED,
                    )
                )

        return groups

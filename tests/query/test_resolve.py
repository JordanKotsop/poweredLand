import json
import os

import pytest

from app.core.models import Confidence
from app.query.resolve import EntityResolver, ResolutionError


def fake(reply):
    return EntityResolver(complete=lambda prompt: reply)


def test_empty_input_no_call():
    calls = []
    r = EntityResolver(complete=lambda p: calls.append(p) or "")
    assert r.resolve([]) == []
    assert calls == []


def test_clusters_parse_and_map_confidence():
    reply = json.dumps({"groups": [{
        "group_name": "Alpha Group",
        "members": ["ALPHA WIND 1 LTD", "ALPHA WIND 2 LTD"],
        "confidence": "high",
        "rationale": "numbered SPVs sharing the ALPHA WIND stem",
    }]})
    groups = fake(reply).resolve(["ALPHA WIND 1 LTD", "ALPHA WIND 2 LTD"])
    assert groups[0].confidence is Confidence.HIGH
    assert set(groups[0].members) == {"ALPHA WIND 1 LTD", "ALPHA WIND 2 LTD"}


def test_fenced_json_block_tolerated():
    reply = '```json\n{"groups": [{"group_name": "X", "members": ["X LTD"], "confidence": "low", "rationale": "r"}]}\n```'
    assert fake(reply).resolve(["X LTD"])[0].group_name == "X"


def test_omitted_names_become_low_singletons():
    reply = json.dumps({"groups": [{"group_name": "X", "members": ["X LTD"],
                                    "confidence": "medium", "rationale": "r"}]})
    groups = fake(reply).resolve(["X LTD", "ORPHAN LTD"])
    orphan = next(g for g in groups if "ORPHAN LTD" in g.members)
    assert orphan.confidence is Confidence.LOW


def test_hallucinated_members_dropped():
    reply = json.dumps({"groups": [{"group_name": "X", "members": ["X LTD", "MADE UP LTD"],
                                    "confidence": "high", "rationale": "r"}]})
    groups = fake(reply).resolve(["X LTD"])
    assert all("MADE UP LTD" not in g.members for g in groups)


def test_unhashable_member_entries_are_dropped_not_crashing():
    reply = json.dumps({"groups": [{"group_name": "X", "members": ["X LTD", ["nested"]],
                                    "confidence": "high", "rationale": "r"}]})
    groups = fake(reply).resolve(["X LTD"])
    assert any("X LTD" in g.members for g in groups)


def test_garbage_reply_raises():
    with pytest.raises(ResolutionError):
        fake("I think they are related companies.").resolve(["X LTD"])


def test_bad_confidence_raises():
    reply = json.dumps({"groups": [{"group_name": "X", "members": ["X LTD"],
                                    "confidence": "certain", "rationale": "r"}]})
    with pytest.raises(ResolutionError):
        fake(reply).resolve(["X LTD"])


def test_absent_confidence_is_rejected():
    """ABSENT means "no data". A group the model asserted into existence cannot
    simultaneously have absent confidence -- per spec §11, ABSENT is reserved
    for missing layers, not for low-quality assertions."""
    reply = json.dumps({"groups": [{
        "group_name": "ALPHA GROUP", "members": ["ALPHA LTD"],
        "confidence": "absent", "rationale": "unsure",
    }]})
    resolver = EntityResolver(complete=lambda _: reply)
    with pytest.raises(ResolutionError, match="ABSENT"):
        resolver.resolve(["ALPHA LTD"])


@pytest.mark.llm
def test_live_resolution_clusters_obvious_spvs():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.skip("no ANTHROPIC_API_KEY")
    r = EntityResolver.from_env()
    groups = r.resolve(["GREENFIELD ENERGY 1 LIMITED", "GREENFIELD ENERGY 2 LIMITED",
                        "UNRELATED BAKERY LTD"])
    joined = next(g for g in groups if "GREENFIELD ENERGY 1 LIMITED" in g.members)
    assert "GREENFIELD ENERGY 2 LIMITED" in joined.members
    assert all("UNRELATED BAKERY LTD" not in g.members or len(g.members) == 1 for g in groups)

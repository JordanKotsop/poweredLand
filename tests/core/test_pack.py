from app.core.models import Confidence
from app.core.pack import LAYERS, CapabilityRegistry, LayerCapability


def test_capability_registry_defaults_unknown_layer_to_absent():
    reg = CapabilityRegistry()
    cap = reg.get("fibre")
    assert cap.available is False
    assert cap.confidence is Confidence.ABSENT


def test_capability_registry_returns_registered_layer():
    reg = CapabilityRegistry(
        layers={"grid": LayerCapability(available=True, confidence=Confidence.MEDIUM)}
    )
    assert reg.get("grid").available is True


def test_canonical_layer_names():
    assert LAYERS == (
        "land", "ownership", "grid", "queue", "generation", "fibre", "constraints",
    )

import pytest

from evaluate import THRESHOLDS, evaluate


def passes(release):
    _, metrics = evaluate(release)
    return all(metrics[k] >= v for k, v in THRESHOLDS.items())


def test_candidate_passes_gate():
    assert passes("1.1.0")


@pytest.mark.parametrize("release", ["1.0.0", "1.2.0"])
def test_weak_releases_are_blocked(release):
    assert not passes(release)
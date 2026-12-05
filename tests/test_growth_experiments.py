from types import SimpleNamespace
from apps.platform_admin.growth_experiments import analyze


def test_experiment_requires_closed_and_sufficient_sample():
    exp=SimpleNamespace(control_n=1000,variant_n=1000,control_success=100,variant_success=180,min_per_arm=100,status="running")
    assert analyze(exp)["p_value"] is None
    exp.status="closed"
    assert analyze(exp)["conclusion"]=="variant"
    exp.min_per_arm=2000
    assert analyze(exp)["conclusion"]=="insufficient"


def test_empty_and_degenerate_counts_are_not_significant():
    exp=SimpleNamespace(control_n=0,variant_n=100,control_success=0,variant_success=0,min_per_arm=1,status="closed")
    assert analyze(exp)["difference"] is None
    exp.control_n=100
    assert analyze(exp)["p_value"] is None


def test_relative_lift_is_descriptive():
    exp=SimpleNamespace(control_n=100,variant_n=100,control_success=10,variant_success=15,min_per_arm=100,status="running")
    assert analyze(exp)["relative_lift"] == 50
    assert analyze(exp)["p_value"] is None

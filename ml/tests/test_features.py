"""Tests for ml.features."""

from ml.features import FEATURE_NAMES, features


def test_identical_functions_zero_diff():
    src = """
def add(a, b):
    return a + b
"""
    f = features(src, src)
    assert list(f.keys()) == FEATURE_NAMES
    for name in FEATURE_NAMES:
        if name == "size_ratio":
            assert f[name] == 1.0
        else:
            assert f[name] == 0, f"{name} expected 0, got {f[name]}"


def test_ignores_docstrings_and_annotations():
    old = '''
def scale(x: int, factor: float = 2.0) -> float:
    """Old docstring."""
    y: float = x * factor
    return y
'''
    new = '''
def scale(x, factor=2.0):
    """Completely different docstring explaining more stuff."""
    y = x * factor
    return y
'''
    f = features(old, new)
    for name in FEATURE_NAMES:
        if name == "size_ratio":
            assert f[name] == 1.0
        else:
            assert f[name] == 0, f"{name} expected 0, got {f[name]}"


def test_ignores_annotation_only_statement():
    old = """
def f(x):
    y: int
    y = x + 1
    return y
"""
    new = """
def f(x):
    y = x + 1
    return y
"""
    f = features(old, new)
    assert f["lines_changed"] == 0
    assert f["changed_ast_nodes"] == 0
    assert f["size_ratio"] == 1.0


def test_constant_operator_comparison_changes():
    old = """
def check(x):
    if x < 10:
        return x + 1
    return x
"""
    new = """
def check(x):
    if x <= 20:
        return x * 1
    return x
"""
    f = features(old, new)
    assert f["constants_changed"] == 2  # 10 removed, 20 added
    assert f["operators_changed"] == 2  # Add removed, Mult added
    assert f["comparisons_changed"] == 2  # Lt removed, LtE added
    assert f["control_flow_changed"] == 2  # If header changed
    assert f["return_changed"] == 1
    assert f["change_reaches_return"] == 1
    assert f["lines_changed"] > 0
    assert f["changed_ast_nodes"] > 0


def test_calls_added_and_removed():
    old = """
def norm(s):
    return s.strip()
"""
    new = """
def norm(s):
    return len(s.lower())
"""
    f = features(old, new)
    assert f["calls_removed"] == 1  # s.strip
    assert f["calls_added"] == 2  # len, s.lower
    assert f["return_changed"] == 1
    assert f["change_reaches_return"] == 1


def test_change_does_not_reach_return():
    old = """
def compute(x):
    unused = x + 1
    return x * 2
"""
    new = """
def compute(x):
    unused = x + 99
    return x * 2
"""
    f = features(old, new)
    assert f["constants_changed"] == 2
    assert f["return_changed"] == 0
    assert f["change_reaches_return"] == 0


def test_change_reaches_return_via_dependency_chain():
    old = """
def compute(x):
    a = x + 1
    b = a * 2
    return b
"""
    new = """
def compute(x):
    a = x + 5
    b = a * 2
    return b
"""
    f = features(old, new)
    assert f["return_changed"] == 0
    assert f["change_reaches_return"] == 1


def test_module_constant_change_reaches_return():
    old = """
RATE = 0.18

def tax(amount):
    return amount * RATE
"""
    new = """
RATE = 0.20

def tax(amount):
    return amount * RATE
"""
    f = features(old, new)
    assert f["constants_changed"] == 2
    assert f["change_reaches_return"] == 1


def test_control_flow_change_taints_return():
    old = """
def pick(x):
    res = 0
    if x > 0:
        res = 1
    return res
"""
    new = """
def pick(x):
    res = 0
    if x >= 0:
        res = 1
    return res
"""
    f = features(old, new)
    assert f["comparisons_changed"] == 2
    assert f["control_flow_changed"] == 2
    assert f["change_reaches_return"] == 1


def test_size_ratio_and_determinism():
    old = """
def f(x):
    return x
"""
    new = """
def f(x):
    y = x + 1
    z = y * 2
    return z
"""
    f1 = features(old, new)
    f2 = features(old, new)
    assert f1 == f2
    assert f1["size_ratio"] > 1.0

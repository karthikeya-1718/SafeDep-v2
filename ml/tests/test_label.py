"""Tests for ml.label."""

from ml.label import label_pair


def test_identical_function_unchanged():
    src = """
def add(a, b):
    return a + b
"""
    res = label_pair(src, src, "add", [{"args": [1, 2]}, {"args": [-3, 5]}])
    assert res is not None
    assert res["changed"] == 0
    assert res["n_diff"] == 0
    assert res["n_old_ok"] == 2


def test_value_change_detected():
    old = "def inc(x):\n    return x + 1\n"
    new = "def inc(x):\n    return x + 2\n"
    res = label_pair(old, new, "inc", [{"args": [0]}, {"args": [5]}])
    assert res is not None
    assert res["changed"] == 1
    assert res["n_diff"] == 2


def test_type_change_detected_int_vs_float():
    old = "def f(x):\n    return x\n"
    new = "def f(x):\n    return float(x)\n"
    res = label_pair(old, new, "f", [{"args": [1]}])
    assert res is not None
    assert res["changed"] == 1


def test_type_change_detected_int_vs_bool():
    old = "def f(x):\n    return 1 if x else 0\n"
    new = "def f(x):\n    return bool(x)\n"
    res = label_pair(old, new, "f", [{"args": [5]}])
    assert res is not None
    assert res["changed"] == 1


def test_exception_type_change_detected():
    old = "def div(a, b):\n    return a / b\n"
    new = """
def div(a, b):
    if b == 0:
        raise ValueError("zero")
    return a / b
"""
    res = label_pair(old, new, "div", [{"args": [4, 2]}, {"args": [4, 0]}])
    assert res is not None
    assert res["changed"] == 1
    assert res["n_old_ok"] == 1
    assert res["n_diff"] == 1


def test_mutated_argument_change_detected():
    old = """
def push(items, x):
    items.append(x)
    return None
"""
    new = """
def push(items, x):
    items.append(x)
    items.append(x)
    return None
"""
    res = label_pair(old, new, "push", [{"args": [[1], 2]}])
    assert res is not None
    assert res["changed"] == 1


def test_skip_when_old_never_returns_normally():
    old = """
def boom(x):
    raise RuntimeError("nope")
"""
    new = """
def boom(x):
    return x
"""
    res = label_pair(old, new, "boom", [{"args": [1]}, {"args": [2]}])
    assert res is None


def test_skip_when_old_times_out():
    old = """
def spin(x):
    while True:
        pass
"""
    new = "def spin(x):\n    return x\n"
    res = label_pair(old, new, "spin", [{"args": [1]}], timeout=0.5)
    assert res is None


def test_new_timeout_counts_as_changed():
    old = "def spin(x):\n    return x\n"
    new = """
def spin(x):
    while True:
        pass
"""
    res = label_pair(old, new, "spin", [{"args": [1]}], timeout=0.5)
    assert res is not None
    assert res["changed"] == 1


def test_equivalent_nan_unchanged():
    old = "def f(x):\n    return float('nan')\n"
    new = "def f(x):\n    return float('nan')\n"
    res = label_pair(old, new, "f", [{"args": [1]}])
    assert res is not None
    assert res["changed"] == 0


def test_kwarg_mutation_and_value_detected():
    old = """
def tag(d=None):
    d["k"] = 1
    return 0
"""
    new = """
def tag(d=None):
    d["k"] = 2
    return 0
"""
    res = label_pair(old, new, "tag", [{"args": [], "kwargs": {"d": {}}}])
    assert res is not None
    assert res["changed"] == 1


def test_module_constant_supported():
    old = """
RATE = 0.18

def tax(x):
    return round(x * RATE, 2)
"""
    new = """
RATE = 18 / 100

def tax(x):
    return round(x * RATE, 2)
"""
    res = label_pair(old, new, "tax", [{"args": [100]}, {"args": [50]}])
    assert res is not None
    assert res["changed"] == 0

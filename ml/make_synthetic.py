"""Generate synthetic labeled function-body diff dataset.

All labels come strictly from running old and new code via ml.label.label_pair.
"""

from __future__ import annotations

import ast
import copy
import csv
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from ml.features import FEATURE_NAMES, features
from ml.label import label_pair

# 50 small pure-Python seed functions spanning math, strings, lists, dicts,
# branches, and loops. Each entry carries boundary-hitting inputs.
SEEDS: list[dict[str, Any]] = [
    # --- Math (10) ---
    {
        "seed_id": "math_apply_tax",
        "func_name": "apply_tax",
        "src": (
            "def apply_tax(amount, rate):\n"
            "    if amount <= 0:\n"
            "        return 0.0\n"
            "    else:\n"
            "        tax = amount * rate\n"
            "        total = amount + tax\n"
            "        return round(total, 2)\n"
        ),
        "inputs": [[0, 0.18], [-5, 0.18], [100, 0.18], [49.99, 0.05], [200, 0.0]],
    },
    {
        "seed_id": "math_clamp",
        "func_name": "clamp",
        "src": (
            "def clamp(x, lo, hi):\n"
            "    if x < lo:\n"
            "        return lo\n"
            "    if x > hi:\n"
            "        return hi\n"
            "    else:\n"
            "        return x\n"
        ),
        "inputs": [[-5, 0, 10], [0, 0, 10], [5, 0, 10], [10, 0, 10], [15, 0, 10]],
    },
    {
        "seed_id": "math_safe_div",
        "func_name": "safe_div",
        "src": (
            "def safe_div(a, b):\n"
            "    if b == 0:\n"
            "        return 0.0\n"
            "    else:\n"
            "        res = a / b\n"
            "        return round(res, 4)\n"
        ),
        "inputs": [[10, 2], [10, 0], [0, 5], [-7, 2], [1, 3]],
    },
    {
        "seed_id": "math_compound_interest",
        "func_name": "compound_interest",
        "src": (
            "def compound_interest(principal, rate, years):\n"
            "    total = principal\n"
            "    for _ in range(years):\n"
            "        gain = total * rate\n"
            "        total = total + gain\n"
            "    return round(total, 2)\n"
        ),
        "inputs": [[1000, 0.05, 0], [1000, 0.05, 1], [1000, 0.1, 3], [0, 0.05, 5], [500, 0.0, 2]],
    },
    {
        "seed_id": "math_discount_price",
        "func_name": "discount_price",
        "src": (
            "def discount_price(price, pct):\n"
            "    if pct > 100:\n"
            "        pct = 100\n"
            "    if pct < 0:\n"
            "        pct = 0\n"
            "    cut = price * pct / 100\n"
            "    final = price - cut\n"
            "    return round(final, 2)\n"
        ),
        "inputs": [[100, 0], [100, 10], [100, 100], [100, 150], [100, -20], [50, 25]],
    },
    {
        "seed_id": "math_celsius_to_fahrenheit",
        "func_name": "celsius_to_fahrenheit",
        "src": (
            "def celsius_to_fahrenheit(c):\n"
            "    scaled = c * 9 / 5\n"
            "    f = scaled + 32\n"
            "    return round(f, 2)\n"
        ),
        "inputs": [[0], [100], [-40], [37], [-273.15]],
    },
    {
        "seed_id": "math_abs_diff",
        "func_name": "abs_diff",
        "src": (
            "def abs_diff(a, b):\n"
            "    if a >= b:\n"
            "        d = a - b\n"
            "        return d\n"
            "    else:\n"
            "        d = b - a\n"
            "        return d\n"
        ),
        "inputs": [[5, 3], [3, 5], [4, 4], [-2, 6], [-5, -1]],
    },
    {
        "seed_id": "math_is_leap_year",
        "func_name": "is_leap_year",
        "src": (
            "def is_leap_year(year):\n"
            "    if year % 400 == 0:\n"
            "        return True\n"
            "    if year % 100 == 0:\n"
            "        return False\n"
            "    if year % 4 == 0:\n"
            "        return True\n"
            "    else:\n"
            "        return False\n"
        ),
        "inputs": [[1900], [2000], [2024], [2023], [1600], [2100]],
    },
    {
        "seed_id": "math_triangle_area",
        "func_name": "triangle_area",
        "src": (
            "def triangle_area(base, height):\n"
            "    if base <= 0 or height <= 0:\n"
            "        return 0.0\n"
            "    else:\n"
            "        prod = base * height\n"
            "        area = prod * 0.5\n"
            "        return area\n"
        ),
        "inputs": [[0, 5], [4, 0], [-2, 5], [3, 4], [10, 2.5]],
    },
    {
        "seed_id": "math_round_to_step",
        "func_name": "round_to_step",
        "src": (
            "def round_to_step(x, step):\n"
            "    if step <= 0:\n"
            "        return x\n"
            "    else:\n"
            "        q = round(x / step)\n"
            "        return q * step\n"
        ),
        "inputs": [[12, 5], [13, 5], [0, 5], [7, 0], [-3, 2]],
    },
    # --- Strings (9) ---
    {
        "seed_id": "str_slugify",
        "func_name": "slugify",
        "src": (
            "def slugify(text):\n"
            "    cleaned = text.strip().lower()\n"
            "    replaced = cleaned.replace(' ', '-')\n"
            "    return replaced.replace('_', '-')\n"
        ),
        "inputs": [[""], ["  Hello World  "], ["foo_bar baz"], ["A  B"], ["already-slug"]],
    },
    {
        "seed_id": "str_truncate",
        "func_name": "truncate",
        "src": (
            "def truncate(text, limit):\n"
            "    if limit <= 0:\n"
            "        return ''\n"
            "    if len(text) <= limit:\n"
            "        return text\n"
            "    else:\n"
            "        head = text[:limit]\n"
            "        return head + '...'\n"
        ),
        "inputs": [["hello", 0], ["hello", 5], ["hello world", 5], ["", 3], ["ab", 1]],
    },
    {
        "seed_id": "str_count_vowels",
        "func_name": "count_vowels",
        "src": (
            "def count_vowels(text):\n"
            "    vowels = 'aeiou'\n"
            "    total = 0\n"
            "    for ch in text.lower():\n"
            "        if ch in vowels:\n"
            "            total += 1\n"
            "    return total\n"
        ),
        "inputs": [[""], ["xyz"], ["AEIOU"], ["Hello World"], ["bcdfg"]],
    },
    {
        "seed_id": "str_capitalize_words",
        "func_name": "capitalize_words",
        "src": (
            "def capitalize_words(text):\n"
            "    parts = text.split()\n"
            "    out = []\n"
            "    for word in parts:\n"
            "        out.append(word.capitalize())\n"
            "    return ' '.join(out)\n"
        ),
        "inputs": [[""], ["hello world"], ["  a  b  "], ["PYTHON"], ["one"]],
    },
    {
        "seed_id": "str_mask_email",
        "func_name": "mask_email",
        "src": (
            "def mask_email(email):\n"
            "    idx = email.find('@')\n"
            "    if idx <= 1:\n"
            "        return email\n"
            "    else:\n"
            "        prefix = email[0]\n"
            "        domain = email[idx:]\n"
            "        return prefix + '***' + domain\n"
        ),
        "inputs": [["a@b.com"], ["alice@example.com"], ["no-at"], ["ab@c.io"], [""]],
    },
    {
        "seed_id": "str_is_palindrome",
        "func_name": "is_palindrome",
        "src": (
            "def is_palindrome(text):\n"
            "    norm = text.lower().replace(' ', '')\n"
            "    rev = norm[::-1]\n"
            "    if norm == rev:\n"
            "        return True\n"
            "    else:\n"
            "        return False\n"
        ),
        "inputs": [[""], ["a"], ["racecar"], ["Race Car"], ["hello"]],
    },
    {
        "seed_id": "str_pad_left",
        "func_name": "pad_left",
        "src": (
            "def pad_left(text, width, ch):\n"
            "    gap = width - len(text)\n"
            "    if gap <= 0:\n"
            "        return text\n"
            "    else:\n"
            "        pad = ch * gap\n"
            "        return pad + text\n"
        ),
        "inputs": [["42", 5, "0"], ["12345", 5, "0"], ["123456", 3, "0"], ["", 2, "*"]],
    },
    {
        "seed_id": "str_strip_prefix_if",
        "func_name": "strip_prefix_if",
        "src": (
            "def strip_prefix_if(text, prefix):\n"
            "    if len(prefix) == 0:\n"
            "        return text\n"
            "    if text.startswith(prefix):\n"
            "        n = len(prefix)\n"
            "        return text[n:]\n"
            "    else:\n"
            "        return text\n"
        ),
        "inputs": [["unhappy", "un"], ["happy", "un"], ["abc", ""], ["", "a"], ["prepre", "pre"]],
    },
    {
        "seed_id": "str_extract_digits",
        "func_name": "extract_digits",
        "src": (
            "def extract_digits(text):\n"
            "    out = []\n"
            "    for ch in text:\n"
            "        if ch.isdigit():\n"
            "            out.append(ch)\n"
            "    return ''.join(out)\n"
        ),
        "inputs": [[""], ["abc"], ["a1b2c3"], ["007"], ["12-34"]],
    },
    # --- Lists (9) ---
    {
        "seed_id": "list_sum_positives",
        "func_name": "sum_positives",
        "src": (
            "def sum_positives(nums):\n"
            "    total = 0\n"
            "    for x in nums:\n"
            "        if x > 0:\n"
            "            total += x\n"
            "    return total\n"
        ),
        "inputs": [[[]], [[-1, -2, 0]], [[1, -2, 3, 0, 5]], [[4]], [[0, 0]]],
    },
    {
        "seed_id": "list_moving_average",
        "func_name": "moving_average",
        "src": (
            "def moving_average(vals, win):\n"
            "    if win <= 0 or win > len(vals):\n"
            "        return []\n"
            "    out = []\n"
            "    for i in range(len(vals) - win + 1):\n"
            "        slice_sum = sum(vals[i:i + win])\n"
            "        out.append(round(slice_sum / win, 2))\n"
            "    return out\n"
        ),
        "inputs": [[[], 2], [[1, 2, 3], 0], [[1, 2, 3], 4], [[1, 2, 3, 4], 2], [[5, 5, 5], 3]],
    },
    {
        "seed_id": "list_dedupe_preserve",
        "func_name": "dedupe_preserve",
        "src": (
            "def dedupe_preserve(items):\n"
            "    seen = set()\n"
            "    out = []\n"
            "    for x in items:\n"
            "        if x not in seen:\n"
            "            seen.add(x)\n"
            "            out.append(x)\n"
            "    return out\n"
        ),
        "inputs": [[[]], [[1, 1, 1]], [[1, 2, 1, 3, 2]], [["a", "b", "a"]], [[5]]],
    },
    {
        "seed_id": "list_chunk_list",
        "func_name": "chunk_list",
        "src": (
            "def chunk_list(items, size):\n"
            "    if size <= 0:\n"
            "        return []\n"
            "    out = []\n"
            "    for i in range(0, len(items), size):\n"
            "        out.append(items[i:i + size])\n"
            "    return out\n"
        ),
        "inputs": [[[], 2], [[1, 2, 3], 0], [[1, 2, 3, 4], 2], [[1, 2, 3, 4, 5], 2], [[1, 2], 5]],
    },
    {
        "seed_id": "list_flatten_one",
        "func_name": "flatten_one",
        "src": (
            "def flatten_one(nested):\n"
            "    out = []\n"
            "    for sub in nested:\n"
            "        for x in sub:\n"
            "            out.append(x)\n"
            "    return out\n"
        ),
        "inputs": [[[]], [[[], []]], [[[1, 2], [3]]], [[[1], [], [2, 3]]]],
    },
    {
        "seed_id": "list_find_max_index",
        "func_name": "find_max_index",
        "src": (
            "def find_max_index(nums):\n"
            "    if len(nums) == 0:\n"
            "        return -1\n"
            "    best_idx = 0\n"
            "    best_val = nums[0]\n"
            "    for i in range(1, len(nums)):\n"
            "        if nums[i] > best_val:\n"
            "            best_val = nums[i]\n"
            "            best_idx = i\n"
            "    return best_idx\n"
        ),
        "inputs": [[[]], [[7]], [[1, 5, 3]], [[5, 5, 2]], [[-10, -2, -5]]],
    },
    {
        "seed_id": "list_rotate_left",
        "func_name": "rotate_left",
        "src": (
            "def rotate_left(items, k):\n"
            "    n = len(items)\n"
            "    if n == 0:\n"
            "        return []\n"
            "    shift = k % n\n"
            "    return items[shift:] + items[:shift]\n"
        ),
        "inputs": [[[], 2], [[1, 2, 3], 0], [[1, 2, 3], 1], [[1, 2, 3], 4], [[1, 2, 3, 4], -1]],
    },
    {
        "seed_id": "list_count_above",
        "func_name": "count_above",
        "src": (
            "def count_above(nums, threshold):\n"
            "    count = 0\n"
            "    for x in nums:\n"
            "        if x > threshold:\n"
            "            count += 1\n"
            "    return count\n"
        ),
        "inputs": [[[], 0], [[1, 2, 3], 2], [[2, 2, 2], 2], [[-1, 0, 1], 0], [[10], 5]],
    },
    {
        "seed_id": "list_running_total",
        "func_name": "running_total",
        "src": (
            "def running_total(nums):\n"
            "    acc = 0\n"
            "    out = []\n"
            "    for x in nums:\n"
            "        acc = acc + x\n"
            "        out.append(acc)\n"
            "    return out\n"
        ),
        "inputs": [[[]], [[5]], [[1, 2, 3]], [[-1, 1, -1, 2]], [[0, 0]]],
    },
    # --- Dicts (8) ---
    {
        "seed_id": "dict_merge_sum",
        "func_name": "merge_sum",
        "src": (
            "def merge_sum(d1, d2):\n"
            "    out = dict(d1)\n"
            "    for k, v in d2.items():\n"
            "        if k in out:\n"
            "            out[k] = out[k] + v\n"
            "        else:\n"
            "            out[k] = v\n"
            "    return out\n"
        ),
        "inputs": [[{}, {}], [{"a": 1}, {"b": 2}], [{"a": 1}, {"a": 3, "b": 2}], [{"x": 0}, {"x": 0}]],
    },
    {
        "seed_id": "dict_invert_dict",
        "func_name": "invert_dict",
        "src": (
            "def invert_dict(d):\n"
            "    out = {}\n"
            "    for k, v in d.items():\n"
            "        out[v] = k\n"
            "    return out\n"
        ),
        "inputs": [[{}], [{"a": 1}], [{"a": 1, "b": 2}], [{"x": "y", "z": "w"}]],
    },
    {
        "seed_id": "dict_filter_by_min",
        "func_name": "filter_by_min",
        "src": (
            "def filter_by_min(d, min_val):\n"
            "    out = {}\n"
            "    for k, v in d.items():\n"
            "        if v >= min_val:\n"
            "            out[k] = v\n"
            "    return out\n"
        ),
        "inputs": [[{}, 1], [{"a": 1, "b": 2, "c": 3}, 2], [{"a": 0, "b": -1}, 0], [{"x": 5}, 10]],
    },
    {
        "seed_id": "dict_count_freq",
        "func_name": "count_freq",
        "src": (
            "def count_freq(items):\n"
            "    freq = {}\n"
            "    for x in items:\n"
            "        if x in freq:\n"
            "            freq[x] = freq[x] + 1\n"
            "        else:\n"
            "            freq[x] = 1\n"
            "    return freq\n"
        ),
        "inputs": [[[]], [["a"]], [["a", "b", "a", "c", "a"]], [[1, 1, 2, 2]]],
    },
    {
        "seed_id": "dict_pick_keys",
        "func_name": "pick_keys",
        "src": (
            "def pick_keys(d, keys):\n"
            "    out = {}\n"
            "    for k in keys:\n"
            "        if k in d:\n"
            "            out[k] = d[k]\n"
            "    return out\n"
        ),
        "inputs": [[{}, ["a"]], [{"a": 1, "b": 2}, ["a", "c"]], [{"a": 1}, []], [{"x": 0, "y": 1}, ["x", "y"]]],
    },
    {
        "seed_id": "dict_rename_key",
        "func_name": "rename_key",
        "src": (
            "def rename_key(d, old_k, new_k):\n"
            "    out = dict(d)\n"
            "    if old_k in out:\n"
            "        val = out.pop(old_k)\n"
            "        out[new_k] = val\n"
            "    return out\n"
        ),
        "inputs": [[{}, "a", "b"], [{"a": 1, "c": 2}, "a", "b"], [{"c": 2}, "a", "b"], [{"a": 1}, "a", "a"]],
    },
    {
        "seed_id": "dict_default_get",
        "func_name": "default_get",
        "src": (
            "def default_get(d, key, default):\n"
            "    if key in d:\n"
            "        return d[key]\n"
            "    else:\n"
            "        return default\n"
        ),
        "inputs": [[{}, "a", 0], [{"a": 5}, "a", 0], [{"a": None}, "a", 9], [{"a": 1}, "b", -1]],
    },
    {
        "seed_id": "dict_normalize_scores",
        "func_name": "normalize_scores",
        "src": (
            "def normalize_scores(d):\n"
            "    total = sum(d.values())\n"
            "    if total == 0:\n"
            "        return {}\n"
            "    out = {}\n"
            "    for k, v in d.items():\n"
            "        out[k] = round(v / total, 4)\n"
            "    return out\n"
        ),
        "inputs": [[{}], [{"a": 0, "b": 0}], [{"a": 1, "b": 3}], [{"x": 10}]],
    },
    # --- Branches (7) ---
    {
        "seed_id": "br_grade_letter",
        "func_name": "grade_letter",
        "src": (
            "def grade_letter(score):\n"
            "    if score >= 90:\n"
            "        return 'A'\n"
            "    elif score >= 80:\n"
            "        return 'B'\n"
            "    elif score >= 70:\n"
            "        return 'C'\n"
            "    elif score >= 60:\n"
            "        return 'D'\n"
            "    else:\n"
            "        return 'F'\n"
        ),
        "inputs": [[100], [90], [89], [80], [70], [60], [59], [0]],
    },
    {
        "seed_id": "br_shipping_fee",
        "func_name": "shipping_fee",
        "src": (
            "def shipping_fee(weight, subtotal):\n"
            "    if subtotal >= 100:\n"
            "        return 0\n"
            "    if weight <= 1:\n"
            "        return 5\n"
            "    elif weight <= 5:\n"
            "        return 10\n"
            "    else:\n"
            "        extra = weight - 5\n"
            "        return 10 + extra * 2\n"
        ),
        "inputs": [[10, 100], [1, 50], [3, 50], [5, 99], [7, 20], [0, 10]],
    },
    {
        "seed_id": "br_compare_versions",
        "func_name": "compare_versions",
        "src": (
            "def compare_versions(a, b):\n"
            "    if a < b:\n"
            "        return -1\n"
            "    elif a > b:\n"
            "        return 1\n"
            "    else:\n"
            "        return 0\n"
        ),
        "inputs": [[1, 2], [2, 1], [3, 3], [0, -1], [-5, -2]],
    },
    {
        "seed_id": "br_bmi_category",
        "func_name": "bmi_category",
        "src": (
            "def bmi_category(weight, height):\n"
            "    if height <= 0:\n"
            "        return 'invalid'\n"
            "    bmi = weight / (height * height)\n"
            "    if bmi < 18.5:\n"
            "        return 'under'\n"
            "    elif bmi < 25:\n"
            "        return 'normal'\n"
            "    elif bmi < 30:\n"
            "        return 'over'\n"
            "    else:\n"
            "        return 'obese'\n"
        ),
        "inputs": [[70, 0], [50, 1.8], [70, 1.75], [85, 1.75], [100, 1.75]],
    },
    {
        "seed_id": "br_ticket_price",
        "func_name": "ticket_price",
        "src": (
            "def ticket_price(age, is_member):\n"
            "    if age < 12:\n"
            "        base = 8\n"
            "    elif age >= 65:\n"
            "        base = 10\n"
            "    else:\n"
            "        base = 15\n"
            "    if is_member:\n"
            "        return base - 2\n"
            "    else:\n"
            "        return base\n"
        ),
        "inputs": [[5, False], [11, True], [12, False], [30, True], [65, False], [70, True]],
    },
    {
        "seed_id": "br_sign_bucket",
        "func_name": "sign_bucket",
        "src": (
            "def sign_bucket(x):\n"
            "    if x < 0:\n"
            "        return 'neg'\n"
            "    if x == 0:\n"
            "        return 'zero'\n"
            "    else:\n"
            "        return 'pos'\n"
        ),
        "inputs": [[-10], [-1], [0], [1], [100]],
    },
    {
        "seed_id": "br_safe_index",
        "func_name": "safe_index",
        "src": (
            "def safe_index(items, idx):\n"
            "    n = len(items)\n"
            "    if n == 0:\n"
            "        return None\n"
            "    if idx < 0:\n"
            "        idx = n + idx\n"
            "    if 0 <= idx < n:\n"
            "        return items[idx]\n"
            "    else:\n"
            "        return None\n"
        ),
        "inputs": [[[], 0], [[10, 20, 30], 0], [[10, 20, 30], -1], [[10, 20, 30], 3], [[10, 20], -3]],
    },
    # --- Loops (7) ---
    {
        "seed_id": "loop_factorial",
        "func_name": "factorial",
        "src": (
            "def factorial(n):\n"
            "    if n < 0:\n"
            "        return -1\n"
            "    acc = 1\n"
            "    for i in range(2, n + 1):\n"
            "        acc = acc * i\n"
            "    return acc\n"
        ),
        "inputs": [[-1], [0], [1], [2], [5], [7]],
    },
    {
        "seed_id": "loop_fib",
        "func_name": "fib",
        "src": (
            "def fib(n):\n"
            "    if n <= 0:\n"
            "        return 0\n"
            "    a = 0\n"
            "    b = 1\n"
            "    for _ in range(n - 1):\n"
            "        nxt = a + b\n"
            "        a = b\n"
            "        b = nxt\n"
            "    return b\n"
        ),
        "inputs": [[0], [1], [2], [5], [8], [10]],
    },
    {
        "seed_id": "loop_gcd",
        "func_name": "gcd",
        "src": (
            "def gcd(a, b):\n"
            "    x = abs(a)\n"
            "    y = abs(b)\n"
            "    while y != 0:\n"
            "        rem = x % y\n"
            "        x = y\n"
            "        y = rem\n"
            "    return x\n"
        ),
        "inputs": [[12, 8], [7, 13], [0, 5], [5, 0], [-24, 18], [0, 0]],
    },
    {
        "seed_id": "loop_collatz_steps",
        "func_name": "collatz_steps",
        "src": (
            "def collatz_steps(n):\n"
            "    if n <= 0:\n"
            "        return -1\n"
            "    steps = 0\n"
            "    while n != 1:\n"
            "        if n % 2 == 0:\n"
            "            n = n // 2\n"
            "        else:\n"
            "            n = 3 * n + 1\n"
            "        steps += 1\n"
            "    return steps\n"
        ),
        "inputs": [[0], [-3], [1], [2], [3], [6]],
    },
    {
        "seed_id": "loop_find_first_even",
        "func_name": "find_first_even",
        "src": (
            "def find_first_even(nums):\n"
            "    for x in nums:\n"
            "        if x % 2 == 0:\n"
            "            return x\n"
            "    return None\n"
        ),
        "inputs": [[[]], [[1, 3, 5]], [[1, 4, 6]], [[0, 1]], [[-3, -2, 1]]],
    },
    {
        "seed_id": "loop_dot_product",
        "func_name": "dot_product",
        "src": (
            "def dot_product(a, b):\n"
            "    n = min(len(a), len(b))\n"
            "    total = 0\n"
            "    for i in range(n):\n"
            "        total += a[i] * b[i]\n"
            "    return total\n"
        ),
        "inputs": [[[], []], [[1, 2], [3, 4]], [[1, 2, 3], [4, 5]], [[-1, 2], [3, -4]]],
    },
    {
        "seed_id": "loop_power_int",
        "func_name": "power_int",
        "src": (
            "def power_int(base, exp):\n"
            "    if exp < 0:\n"
            "        return 0\n"
            "    res = 1\n"
            "    for _ in range(exp):\n"
            "        res = res * base\n"
            "    return res\n"
        ),
        "inputs": [[2, 0], [2, 3], [5, 1], [-2, 3], [3, -1], [0, 2]],
    },
]


def _unparse(tree: ast.Module) -> str:
    ast.fix_missing_locations(tree)
    return ast.unparse(tree) + "\n"


def _get_func(tree: ast.Module) -> ast.FunctionDef:
    return tree.body[0]  # type: ignore[return-value]


def _collect_local_vars(fn: ast.FunctionDef) -> list[str]:
    params = {a.arg for a in fn.args.args}
    assigned: list[str] = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            if n.id not in params and n.id != "_" and n.id not in assigned:
                assigned.append(n.id)
    return assigned


def _collect_scope_vars(fn: ast.FunctionDef) -> list[str]:
    names: list[str] = [a.arg for a in fn.args.args]
    for v in _collect_local_vars(fn):
        if v not in names:
            names.append(v)
    return names


# --- Behavior-preserving candidate mutators ---

def _mut_rename_local(src: str, rng: random.Random) -> str | None:
    tree = ast.parse(src)
    fn = _get_func(tree)
    locals_ = _collect_local_vars(fn)
    if not locals_:
        return None
    target = rng.choice(locals_)
    new_name = f"{target}_val"
    if new_name in _collect_scope_vars(fn):
        return None
    for n in ast.walk(fn):
        if isinstance(n, ast.Name) and n.id == target:
            n.id = new_name
    return _unparse(tree)


def _mut_add_unused_temp(src: str, rng: random.Random) -> str | None:
    tree = ast.parse(src)
    fn = _get_func(tree)
    stmt = rng.choice(
        [
            "_tmp_check = 0",
            "_tmp_flag = 1 + 0",
            "_tmp_tag = 'ok'",
            "_tmp_n = len([])",
        ]
    )
    fn.body.insert(0, ast.parse(stmt).body[0])
    return _unparse(tree)


def _mut_passthrough_return(src: str, rng: random.Random) -> str | None:
    tree = ast.parse(src)
    fn = _get_func(tree)
    rets: list[tuple[list[ast.stmt], int, ast.Return]] = []
    for n in ast.walk(tree):
        for attr in ("body", "orelse"):
            blk = getattr(n, attr, None)
            if isinstance(blk, list):
                for idx, st in enumerate(blk):
                    if isinstance(st, ast.Return) and st.value is not None:
                        rets.append((blk, idx, st))
    if not rets:
        return None
    blk, idx, ret = rng.choice(rets)
    tmp_name = "_ret_val"
    assign = ast.Assign(
        targets=[ast.Name(id=tmp_name, ctx=ast.Store())],
        value=ret.value,
    )
    new_ret = ast.Return(value=ast.Name(id=tmp_name, ctx=ast.Load()))
    blk[idx : idx + 1] = [assign, new_ret]
    return _unparse(tree)


def _mut_const_equiv(src: str, rng: random.Random) -> str | None:
    """Rewrite a numeric or string constant without changing its value."""
    tree = ast.parse(src)
    candidates: list[tuple[ast.AST, str, int | None, ast.Constant]] = []

    def _visit(parent: ast.AST):
        for field, val in ast.iter_fields(parent):
            if isinstance(val, list):
                for i, item in enumerate(val):
                    if isinstance(item, ast.Constant):
                        if (isinstance(item.value, (int, float)) and not isinstance(item.value, bool)) or (
                            isinstance(item.value, str) and len(item.value) >= 2
                        ):
                            candidates.append((parent, field, i, item))
                    elif isinstance(item, ast.AST):
                        _visit(item)
            elif isinstance(val, ast.Constant):
                if (isinstance(val.value, (int, float)) and not isinstance(val.value, bool)) or (
                    isinstance(val.value, str) and len(val.value) >= 2
                ):
                    candidates.append((parent, field, None, val))
            elif isinstance(val, ast.AST):
                _visit(val)

    _visit(tree)
    if not candidates:
        return None
    parent, field, idx, node = rng.choice(candidates)
    v = node.value
    repl: ast.expr
    if isinstance(v, float):
        # e.g. 0.18 -> 18 / 100
        scaled = round(v * 100)
        if abs(scaled / 100 - v) < 1e-12:
            repl = ast.BinOp(
                left=ast.Constant(value=scaled),
                op=ast.Div(),
                right=ast.Constant(value=100),
            )
        else:
            repl = ast.BinOp(left=ast.Constant(value=v), op=ast.Add(), right=ast.Constant(value=0.0))
    elif isinstance(v, int):
        if v == 0:
            repl = ast.BinOp(left=ast.Constant(value=1), op=ast.Sub(), right=ast.Constant(value=1))
        elif v > 0 and v % 2 == 0:
            repl = ast.BinOp(left=ast.Constant(value=v * 2), op=ast.FloorDiv(), right=ast.Constant(value=2))
        else:
            repl = ast.BinOp(left=ast.Constant(value=v), op=ast.Add(), right=ast.Constant(value=0))
    elif isinstance(v, str):
        mid = len(v) // 2
        repl = ast.BinOp(
            left=ast.Constant(value=v[:mid]),
            op=ast.Add(),
            right=ast.Constant(value=v[mid:]),
        )
    else:
        return None

    if idx is not None:
        getattr(parent, field)[idx] = repl
    else:
        setattr(parent, field, repl)
    return _unparse(tree)


def _mut_equiv_op(src: str, rng: random.Random) -> str | None:
    """Equivalent operator/comparison rewrites."""
    tree = ast.parse(src)
    targets: list[tuple[str, ast.AST]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub)):
            targets.append(("binop", n))
        elif isinstance(n, ast.Compare) and len(n.ops) == 1 and isinstance(n.ops[0], (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq)):
            targets.append(("cmp", n))
    if not targets:
        return None
    kind, node = rng.choice(targets)
    if kind == "binop":
        assert isinstance(node, ast.BinOp)
        if isinstance(node.op, ast.Add):
            node.op = ast.Sub()
            node.right = ast.UnaryOp(op=ast.USub(), operand=node.right)
        else:
            node.op = ast.Add()
            node.right = ast.UnaryOp(op=ast.USub(), operand=node.right)
    else:
        assert isinstance(node, ast.Compare)
        flip = {
            ast.Lt: ast.Gt,
            ast.LtE: ast.GtE,
            ast.Gt: ast.Lt,
            ast.GtE: ast.LtE,
            ast.Eq: ast.Eq,
            ast.NotEq: ast.NotEq,
        }
        old_op_t = type(node.ops[0])
        if old_op_t in (ast.Eq, ast.NotEq):
            # Rewrite == as not (!=) or vice versa
            new_cmp = ast.Compare(
                left=node.left,
                ops=[ast.NotEq() if old_op_t is ast.Eq else ast.Eq()],
                comparators=node.comparators,
            )
            parent_map = {child: p for p in ast.walk(tree) for child in ast.iter_child_nodes(p)}
            parent = parent_map.get(node)
            if parent is None:
                return None
            for field, val in ast.iter_fields(parent):
                if val is node:
                    setattr(parent, field, ast.UnaryOp(op=ast.Not(), operand=new_cmp))
                    return _unparse(tree)
            return None
        node.ops[0] = flip[old_op_t]()
        node.left, node.comparators[0] = node.comparators[0], node.left
    return _unparse(tree)


def _mut_invert_if_else(src: str, rng: random.Random) -> str | None:
    """Invert an if/else condition and swap its branches."""
    tree = ast.parse(src)
    ifs = [n for n in ast.walk(tree) if isinstance(n, ast.If) and n.orelse]
    if not ifs:
        return None
    node = rng.choice(ifs)
    node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
    node.body, node.orelse = node.orelse, node.body
    return _unparse(tree)


def _mut_loop_to_comp(src: str, rng: random.Random) -> str | None:
    """Convert simple `out = []; for x in it: [if c:] out.append(expr)` to a list comprehension."""
    tree = ast.parse(src)
    matches: list[tuple[list[ast.stmt], int, str, ast.For, ast.expr, list[ast.expr]]] = []
    for n in ast.walk(tree):
        for attr in ("body", "orelse"):
            blk = getattr(n, attr, None)
            if not isinstance(blk, list):
                continue
            for i in range(len(blk) - 1):
                s1, s2 = blk[i], blk[i + 1]
                if (
                    isinstance(s1, ast.Assign)
                    and len(s1.targets) == 1
                    and isinstance(s1.targets[0], ast.Name)
                    and isinstance(s1.value, ast.List)
                    and not s1.value.elts
                    and isinstance(s2, ast.For)
                    and not s2.orelse
                ):
                    target_name = s1.targets[0].id
                    # Case 1: direct append
                    if (
                        len(s2.body) == 1
                        and isinstance(s2.body[0], ast.Expr)
                        and isinstance(s2.body[0].value, ast.Call)
                        and isinstance(s2.body[0].value.func, ast.Attribute)
                        and isinstance(s2.body[0].value.func.value, ast.Name)
                        and s2.body[0].value.func.value.id == target_name
                        and s2.body[0].value.func.attr == "append"
                        and len(s2.body[0].value.args) == 1
                    ):
                        matches.append((blk, i, target_name, s2, s2.body[0].value.args[0], []))
                    # Case 2: single if-guarded append
                    elif (
                        len(s2.body) == 1
                        and isinstance(s2.body[0], ast.If)
                        and not s2.body[0].orelse
                        and len(s2.body[0].body) == 1
                        and isinstance(s2.body[0].body[0], ast.Expr)
                        and isinstance(s2.body[0].body[0].value, ast.Call)
                        and isinstance(s2.body[0].body[0].value.func, ast.Attribute)
                        and isinstance(s2.body[0].body[0].value.func.value, ast.Name)
                        and s2.body[0].body[0].value.func.value.id == target_name
                        and s2.body[0].body[0].value.func.attr == "append"
                        and len(s2.body[0].body[0].value.args) == 1
                    ):
                        matches.append(
                            (
                                blk,
                                i,
                                target_name,
                                s2,
                                s2.body[0].body[0].value.args[0],
                                [s2.body[0].test],
                            )
                        )
    if not matches:
        return None
    blk, i, target_name, for_node, elt, ifs = rng.choice(matches)
    comp = ast.ListComp(
        elt=elt,
        generators=[
            ast.comprehension(
                target=for_node.target,
                iter=for_node.iter,
                ifs=ifs,
                is_async=0,
            )
        ],
    )
    blk[i : i + 2] = [
        ast.Assign(targets=[ast.Name(id=target_name, ctx=ast.Store())], value=comp)
    ]
    return _unparse(tree)


def _mut_augassign_toggle(src: str, rng: random.Random) -> str | None:
    """Convert `x += y` -> `x = x + y` or `x = x + y` -> `x += y`."""
    tree = ast.parse(src)
    targets: list[tuple[list[ast.stmt], int, str]] = []
    for n in ast.walk(tree):
        for attr in ("body", "orelse"):
            blk = getattr(n, attr, None)
            if not isinstance(blk, list):
                continue
            for i, st in enumerate(blk):
                if isinstance(st, ast.AugAssign) and isinstance(st.target, ast.Name):
                    targets.append((blk, i, "aug_to_assign"))
                elif (
                    isinstance(st, ast.Assign)
                    and len(st.targets) == 1
                    and isinstance(st.targets[0], ast.Name)
                    and isinstance(st.value, ast.BinOp)
                    and isinstance(st.value.left, ast.Name)
                    and st.value.left.id == st.targets[0].id
                    and isinstance(st.value.op, (ast.Add, ast.Sub, ast.Mult))
                ):
                    targets.append((blk, i, "assign_to_aug"))
    if not targets:
        return None
    blk, i, mode = rng.choice(targets)
    st = blk[i]
    if mode == "aug_to_assign":
        assert isinstance(st, ast.AugAssign) and isinstance(st.target, ast.Name)
        blk[i] = ast.Assign(
            targets=[copy.deepcopy(st.target)],
            value=ast.BinOp(
                left=ast.Name(id=st.target.id, ctx=ast.Load()),
                op=st.op,
                right=st.value,
            ),
        )
    else:
        assert isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Name)
        assert isinstance(st.value, ast.BinOp)
        blk[i] = ast.AugAssign(
            target=copy.deepcopy(st.targets[0]),
            op=st.value.op,
            value=st.value.right,
        )
    return _unparse(tree)


def _mut_wrap_if_true(src: str, rng: random.Random) -> str | None:
    """Wrap the body (or last statement) in `if True:` to perturb control flow."""
    tree = ast.parse(src)
    fn = _get_func(tree)
    wrapped = ast.If(test=ast.Constant(value=True), body=fn.body, orelse=[])
    fn.body = [wrapped]
    return _unparse(tree)


def _mut_dead_branch_const(src: str, rng: random.Random) -> str | None:
    """Add an unreachable `if False:` branch with a constant/op change."""
    tree = ast.parse(src)
    fn = _get_func(tree)
    val = rng.choice([1, 2, 42, -5])
    op = rng.choice([ast.Add(), ast.Mult()])
    dead = ast.If(
        test=ast.Constant(value=False),
        body=[
            ast.Return(
                value=ast.BinOp(
                    left=ast.Constant(value=val),
                    op=op,
                    right=ast.Constant(value=3),
                )
            )
        ],
        orelse=[],
    )
    fn.body.insert(0, dead)
    return _unparse(tree)


# --- Behavior-changing candidate mutators ---

def _mut_tweak_const(src: str, rng: random.Random) -> str | None:
    tree = ast.parse(src)
    consts = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant)
        and (
            (isinstance(n.value, (int, float)) and not isinstance(n.value, bool))
            or isinstance(n.value, str)
        )
    ]
    if not consts:
        return None
    n = rng.choice(consts)
    if isinstance(n.value, float):
        n.value = round(n.value + rng.choice([-0.1, 0.1, 0.5]), 4)
    elif isinstance(n.value, int):
        n.value = n.value + rng.choice([-1, 1, 2])
    else:
        n.value = n.value + "x"
    return _unparse(tree)


def _mut_flip_binop(src: str, rng: random.Random) -> str | None:
    tree = ast.parse(src)
    ops = [
        n
        for n in ast.walk(tree)
        if isinstance(n, (ast.BinOp, ast.AugAssign))
        and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod))
    ]
    if not ops:
        return None
    node = rng.choice(ops)
    swaps = {
        ast.Add: ast.Sub,
        ast.Sub: ast.Add,
        ast.Mult: ast.Add,
        ast.Div: ast.FloorDiv,
        ast.FloorDiv: ast.Div,
        ast.Mod: ast.FloorDiv,
    }
    node.op = swaps[type(node.op)]()
    return _unparse(tree)


def _mut_flip_cmp(src: str, rng: random.Random) -> str | None:
    tree = ast.parse(src)
    cmps = [
        (n, i)
        for n in ast.walk(tree)
        if isinstance(n, ast.Compare)
        for i, op in enumerate(n.ops)
        if isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq, ast.In, ast.NotIn))
    ]
    if not cmps:
        return None
    node, i = rng.choice(cmps)
    swaps = {
        ast.Lt: ast.LtE,
        ast.LtE: ast.Lt,
        ast.Gt: ast.GtE,
        ast.GtE: ast.Gt,
        ast.Eq: ast.NotEq,
        ast.NotEq: ast.Eq,
        ast.In: ast.NotIn,
        ast.NotIn: ast.In,
    }
    node.ops[i] = swaps[type(node.ops[i])]()
    return _unparse(tree)


def _mut_swap_args_or_operands(src: str, rng: random.Random) -> str | None:
    """Swap call args or binary operands WITHOUT changing constants or operators."""
    tree = ast.parse(src)
    choices: list[tuple[str, ast.AST]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and len(n.args) >= 2:
            if ast.dump(n.args[0]) != ast.dump(n.args[1]):
                choices.append(("call", n))
        elif isinstance(n, ast.BinOp) and isinstance(
            n.op, (ast.Sub, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
        ):
            if ast.dump(n.left) != ast.dump(n.right):
                choices.append(("binop", n))
    if not choices:
        return None
    kind, node = rng.choice(choices)
    if kind == "call":
        assert isinstance(node, ast.Call)
        node.args[0], node.args[1] = node.args[1], node.args[0]
    else:
        assert isinstance(node, ast.BinOp)
        node.left, node.right = node.right, node.left
    return _unparse(tree)


def _mut_diff_var(src: str, rng: random.Random) -> str | None:
    """Replace a loaded variable with a different variable in scope (no const/op change)."""
    tree = ast.parse(src)
    fn = _get_func(tree)
    scope = _collect_scope_vars(fn)
    if len(scope) < 2:
        return None
    loads = [
        n
        for n in ast.walk(fn)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in scope
    ]
    if not loads:
        return None
    rng.shuffle(loads)
    for node in loads:
        alts = [v for v in scope if v != node.id]
        if alts:
            node.id = rng.choice(alts)
            return _unparse(tree)
    return None


def _mut_reorder_dependent(src: str, rng: random.Random) -> str | None:
    """Swap two consecutive statements inside a block (no const/op change)."""
    tree = ast.parse(src)
    pairs: list[tuple[list[ast.stmt], int]] = []
    for n in ast.walk(tree):
        for attr in ("body", "orelse"):
            blk = getattr(n, attr, None)
            if isinstance(blk, list) and len(blk) >= 2:
                for i in range(len(blk) - 1):
                    if ast.dump(blk[i]) != ast.dump(blk[i + 1]):
                        pairs.append((blk, i))
    if not pairs:
        return None
    blk, i = rng.choice(pairs)
    blk[i], blk[i + 1] = blk[i + 1], blk[i]
    return _unparse(tree)


def _mut_swap_if_else_bodies(src: str, rng: random.Random) -> str | None:
    """Swap if/else bodies WITHOUT inverting the condition (no const/op change)."""
    tree = ast.parse(src)
    ifs = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.If)
        and n.orelse
        and ast.dump(ast.Module(body=n.body, type_ignores=[]))
        != ast.dump(ast.Module(body=n.orelse, type_ignores=[]))
    ]
    if not ifs:
        return None
    node = rng.choice(ifs)
    node.body, node.orelse = node.orelse, node.body
    return _unparse(tree)


def _mut_swap_if_stmt_with_next(src: str, rng: random.Random) -> str | None:
    """Drop an early guard/if statement (no const/op change in remaining code)."""
    tree = ast.parse(src)
    blks: list[tuple[list[ast.stmt], int]] = []
    for n in ast.walk(tree):
        for attr in ("body", "orelse"):
            blk = getattr(n, attr, None)
            if isinstance(blk, list) and len(blk) >= 2:
                for i, st in enumerate(blk):
                    if isinstance(st, ast.If):
                        blks.append((blk, i))
    if not blks:
        return None
    blk, i = rng.choice(blks)
    del blk[i]
    return _unparse(tree)


def _mut_slice_shift(src: str, rng: random.Random) -> str | None:
    """Swap slice bounds or reverse step (no const change if swapping lower/upper)."""
    tree = ast.parse(src)
    slices = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Slice) and (n.lower is not None or n.upper is not None)
    ]
    if not slices:
        return None
    sl = rng.choice(slices)
    sl.lower, sl.upper = sl.upper, sl.lower
    return _unparse(tree)


PRESERVING_MUTATORS = [
    ("rename_local", _mut_rename_local),
    ("unused_temp", _mut_add_unused_temp),
    ("passthrough_return", _mut_passthrough_return),
    ("const_equiv", _mut_const_equiv),
    ("equiv_op", _mut_equiv_op),
    ("invert_if_else", _mut_invert_if_else),
    ("loop_to_comp", _mut_loop_to_comp),
    ("augassign_toggle", _mut_augassign_toggle),
    ("wrap_if_true", _mut_wrap_if_true),
    ("dead_branch_const", _mut_dead_branch_const),
]

CHANGING_MUTATORS = [
    ("tweak_const", _mut_tweak_const),
    ("flip_binop", _mut_flip_binop),
    ("flip_cmp", _mut_flip_cmp),
    ("swap_args_or_operands", _mut_swap_args_or_operands),
    ("diff_var", _mut_diff_var),
    ("reorder_dependent", _mut_reorder_dependent),
    ("swap_if_else_bodies", _mut_swap_if_else_bodies),
    ("drop_if", _mut_swap_if_stmt_with_next),
    ("swap_slice_bounds", _mut_slice_shift),
]


def _apply_unique(
    seed_entry: dict[str, Any],
    kind: str,
    fn,
    rng: random.Random,
    seen: set[tuple[str, str]],
    max_tries: int = 4,
) -> dict[str, Any] | None:
    old_src = seed_entry["src"]
    for _ in range(max_tries):
        try:
            new_src = fn(old_src, rng)
        except Exception:
            continue
        if not new_src or new_src.strip() == old_src.strip():
            continue
        try:
            ast.parse(new_src)
        except SyntaxError:
            continue
        key = (old_src, new_src)
        if key in seen:
            continue
        seen.add(key)
        return {
            "seed_id": seed_entry["seed_id"],
            "func_name": seed_entry["func_name"],
            "mutation_kind": kind,
            "old_src": old_src,
            "new_src": new_src,
            "inputs": seed_entry["inputs"],
        }
    return None


def generate_candidates(seed: int = 42) -> list[dict[str, Any]]:
    """Deterministically generate unique mutated function pairs across all SEEDS."""
    rng = random.Random(seed)
    seen: set[tuple[str, str]] = set()
    candidates: list[dict[str, Any]] = []

    for s in SEEDS:
        # Apply every preserving mutator once per seed where applicable.
        for kind, fn in PRESERVING_MUTATORS:
            cand = _apply_unique(s, kind, fn, rng, seen)
            if cand is not None:
                candidates.append(cand)
        # Apply a second pass of const_equiv & equiv_op for richer overlap.
        for kind, fn in [
            ("const_equiv", _mut_const_equiv),
            ("equiv_op", _mut_equiv_op),
            ("passthrough_return", _mut_passthrough_return),
        ]:
            cand = _apply_unique(s, kind, fn, rng, seen)
            if cand is not None:
                candidates.append(cand)

        # Apply every changing mutator once per seed where applicable.
        for kind, fn in CHANGING_MUTATORS:
            cand = _apply_unique(s, kind, fn, rng, seen)
            if cand is not None:
                candidates.append(cand)
        # Extra pass on no-const/no-op changing mutators so they are well represented.
        for kind, fn in [
            ("diff_var", _mut_diff_var),
            ("swap_args_or_operands", _mut_swap_args_or_operands),
            ("reorder_dependent", _mut_reorder_dependent),
            ("tweak_const", _mut_tweak_const),
        ]:
            cand = _apply_unique(s, kind, fn, rng, seen)
            if cand is not None:
                candidates.append(cand)

    return candidates


def _label_one(cand: dict[str, Any], timeout: float) -> dict[str, Any] | None:
    res = label_pair(
        cand["old_src"],
        cand["new_src"],
        cand["func_name"],
        cand["inputs"],
        timeout=timeout,
    )
    if res is None:
        return None
    feats = features(cand["old_src"], cand["new_src"])
    return {
        "seed_id": cand["seed_id"],
        "func_name": cand["func_name"],
        "mutation_kind": cand["mutation_kind"],
        **feats,
        "changed": res["changed"],
        "reason": res["reason"],
    }


def generate_synthetic_csv(
    out_path: str | Path,
    seed: int = 42,
    timeout: float = 2.0,
    max_workers: int = 8,
) -> list[dict[str, Any]]:
    """Build and write the labeled synthetic dataset CSV."""
    candidates = generate_candidates(seed=seed)
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        results = list(pool.map(lambda c: _label_one(c, timeout), candidates))
    rows = [r for r in results if r is not None]

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["seed_id", "func_name", "mutation_kind", *FEATURE_NAMES, "changed", "reason"]
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return rows


if __name__ == "__main__":
    dest = Path(__file__).resolve().parent / "data" / "synthetic.csv"
    data = generate_synthetic_csv(dest)
    n1 = sum(int(r["changed"]) for r in data)
    n0 = len(data) - n1
    print(f"Wrote {len(data)} rows to {dest} (changed={n1}, unchanged={n0})")

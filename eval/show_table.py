import re
from pathlib import Path

text = (Path(__file__).parent / "results" / "summary.md").read_text(encoding="utf-8-sig")
total = next(l for l in text.splitlines() if l.startswith("| total |"))
cells = [c.strip() for c in total.strip("|").split("|")]
pairs = cells[1]
det, sig_fix, rem, over = [tuple(map(int, re.match(r"(\d+)/(\d+)", c).groups())) for c in cells[2:6]]
latency = re.search(r"Median latency per pair: ([\d.]+)s", text).group(1)
ai = re.search(r"LLM fallbacks: (\d+)", text).group(1)


def score(n, d):
    return f"{n}/{d}", f"{round(100 * n / d)}%"


rows = [
    ("Signature changes detected", *score(det[0] - rem[0], det[1] - rem[1])),
    ("Signature changes repaired", *score(*sig_fix)),
    ("Removed functions flagged for a person", *score(*rem)),
    ("All breaking calls detected", *score(*det)),
    ("Safe calls wrongly edited", *score(*over)),
    ("Median time per library pair", latency + " s", "-"),
    ("AI calls used", ai, "-"),
]
line = "+" + "-" * 42 + "+" + "-" * 11 + "+" + "-" * 12 + "+"
print(f"\nSafeDep evaluation on {pairs} real PyPI version pairs")
print(line)
print(f"| {'Metric':<40} | {'Count':<9} | {'Percentage':<10} |")
print(line)
for name, count, percent in rows:
    print(f"| {name:<40} | {count:<9} | {percent:<10} |")
    print(line)

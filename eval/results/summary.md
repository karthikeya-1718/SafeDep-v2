# PyPI Pre-Repair Evaluation Summary

| Group | Pairs | Detection recall | Sig Fixed | Rem Flagged | Over-repair |
| --- | --- | --- | --- | --- | --- |
| original | 7 | 10/12 (83.3%) | 2/4 (50.0%) | 7/8 (87.5%) | 0/7 (0.0%) |
| new | 16 | 13/23 (56.5%) | 2/5 (40.0%) | 9/18 (50.0%) | 0/13 (0.0%) |
| total | 23 | 23/35 (65.7%) | 4/9 (44.4%) | 16/26 (61.5%) | 0/20 (0.0%) |

Median latency per pair: 0.877s | LLM fallbacks: 0

| Pair | Group | Exit | Detected | Sig Fixed | Rem Flagged | Over-repair | Latency |
| --- | --- | --- | --- | --- | --- | --- | --- |
| click_8_0_to_8_1 | original | 0 | 1/1 | 0/0 | 1/1 | 0/1 | 0.693s |
| werkzeug_2_0_to_2_1 | original | 0 | 2/2 | 1/1 | 1/1 | 0/1 | 1.367s |
| werkzeug_2_3_to_3_0 | original | 0 | 2/2 | 1/1 | 1/1 | 0/1 | 1.326s |
| jinja2_3_0_to_3_1 | original | 0 | 2/2 | 0/0 | 2/2 | 0/1 | 1.168s |
| flask_2_0_to_2_1 | original | 0 | 2/2 | 0/1 | 1/1 | 0/1 | 0.613s |
| flask_2_2_to_3_0 | original | 0 | 1/2 | 0/1 | 1/1 | 0/1 | 0.551s |
| urllib3_1_26_to_2_0 | original | 0 | 0/1 | 0/0 | 0/1 | 0/1 | 0.666s |
| click_7_1_to_8_0 | new | 0 | 0/1 | 0/0 | 0/1 | 0/1 | 0.562s |
| jinja2_2_11_to_3_0 | new | 0 | 1/2 | 1/1 | 0/1 | 0/1 | 0.877s |
| flask_1_1_to_2_0 | new | 0 | 2/2 | 0/0 | 2/2 | 0/1 | 0.537s |
| httpx_0_23_to_0_24 | new | 0 | 0/1 | 0/0 | 0/1 | 0/1 | 0.318s |
| starlette_0_27_to_0_36 | new | 0 | 1/1 | 0/0 | 1/1 | 0/1 | 0.819s |
| packaging_21_3_to_23_2 | new | 0 | 0/1 | 0/1 | 0/0 | 0/1 | 0.388s |
| attrs_21_4_to_23_2 | new | 0 | 0/1 | 0/0 | 0/1 | 0/1 | 0.329s |
| urllib3_1_25_to_1_26 | new | 0 | 0/1 | 0/0 | 0/1 | 0/1 | 0.691s |
| werkzeug_1_0_to_2_0 | new | 0 | 0/1 | 0/0 | 0/1 | 0/1 | 1.19s |
| werkzeug_2_1_to_2_2 | new | 0 | 2/2 | 1/1 | 1/1 | 0/1 | 1.24s |
| werkzeug_2_2_to_2_3 | new | 0 | 2/2 | 0/0 | 2/2 | 0/0 | 3.471s |
| flask_2_1_to_2_2 | new | 0 | 2/2 | 0/1 | 1/1 | 0/0 | 2.197s |
| httpx_0_24_to_0_27 | new | 0 | 0/2 | 0/0 | 0/2 | 0/0 | 1.128s |
| packaging_20_9_to_21_3 | new | 0 | 0/1 | 0/0 | 0/1 | 0/1 | 1.393s |
| more_itertools_8_14_to_10_2 | new | 0 | 1/1 | 0/0 | 1/1 | 0/1 | 1.47s |
| rich_10_16_to_13_7 | new | 0 | 2/2 | 0/1 | 1/1 | 0/1 | 4.768s |

# PyPI Pre-Repair Evaluation Summary

| Group | Pairs | Detection recall | Sig Fixed | Rem Flagged | Over-repair |
| --- | --- | --- | --- | --- | --- |
| original | 7 | 10/12 (83.3%) | 2/4 (50.0%) | 7/8 (87.5%) | 0/7 (0.0%) |
| new | 7 | 4/9 (44.4%) | 1/2 (50.0%) | 3/7 (42.9%) | 0/7 (0.0%) |
| total | 14 | 14/21 (66.7%) | 3/6 (50.0%) | 10/15 (66.7%) | 0/14 (0.0%) |

Median latency per pair: 0.418s | LLM fallbacks: 0

| Pair | Group | Exit | Detected | Sig Fixed | Rem Flagged | Over-repair | Latency |
| --- | --- | --- | --- | --- | --- | --- | --- |
| click_8_0_to_8_1 | original | 0 | 1/1 | 0/0 | 1/1 | 0/1 | 0.463s |
| werkzeug_2_0_to_2_1 | original | 0 | 2/2 | 1/1 | 1/1 | 0/1 | 0.826s |
| werkzeug_2_3_to_3_0 | original | 0 | 2/2 | 1/1 | 1/1 | 0/1 | 0.77s |
| jinja2_3_0_to_3_1 | original | 0 | 2/2 | 0/0 | 2/2 | 0/1 | 0.645s |
| flask_2_0_to_2_1 | original | 0 | 2/2 | 0/1 | 1/1 | 0/1 | 0.379s |
| flask_2_2_to_3_0 | original | 0 | 1/2 | 0/1 | 1/1 | 0/1 | 0.364s |
| urllib3_1_26_to_2_0 | original | 0 | 0/1 | 0/0 | 0/1 | 0/1 | 0.439s |
| click_7_1_to_8_0 | new | 0 | 0/1 | 0/0 | 0/1 | 0/1 | 0.397s |
| jinja2_2_11_to_3_0 | new | 0 | 1/2 | 1/1 | 0/1 | 0/1 | 0.63s |
| flask_1_1_to_2_0 | new | 0 | 2/2 | 0/0 | 2/2 | 0/1 | 0.385s |
| httpx_0_23_to_0_24 | new | 0 | 0/1 | 0/0 | 0/1 | 0/1 | 0.223s |
| starlette_0_27_to_0_36 | new | 0 | 1/1 | 0/0 | 1/1 | 0/1 | 0.448s |
| packaging_21_3_to_23_2 | new | 0 | 0/1 | 0/1 | 0/0 | 0/1 | 0.266s |
| attrs_21_4_to_23_2 | new | 0 | 0/1 | 0/0 | 0/1 | 0/1 | 0.208s |

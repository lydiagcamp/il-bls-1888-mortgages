# ====================================================================================================
# Step 3. GPT recommendations for the review cases
# ====================================================================================================
#
# For each review case, GPT-5.2 (through OpenRouter) gets the same evidence that show(k) prints, plus the
# other checks on those cells, and recommends "keep" or "correct" with a value. It never sees the
# decisions in decisions.csv.
#
# The answers go to data/generated/gpt_recommendations.csv, one row per case. A case already in that file is
# never sent again, so a rerun never changes a recommendation. Then gpt_recommendation, gpt_value and agree
# are filled in data/filled_by_hand/decisions.csv (the decision and value columns are never touched).
#
# Run: python 3_gpt_recommend.py   (needs OPENROUTER_API_KEY in the environment). Rerun it after I
# edit decisions.csv to update agree; with every case already answered, it sends nothing.

import contextlib
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
import requests

from bls_checks import *

MODEL = "openai/gpt-5.2"
GPT_FILE = GENERATED / "gpt_recommendations.csv"

RULES = """You are checking a transcription of county mortgage tables in the Illinois Bureau of Labor
Statistics, Fifth Biennial Report (1888). The transcription holds the numbers exactly as printed. A Python
script runs arithmetic checks on every printed number and has flagged a check that fails. Decide whether one
printed number should be corrected, and to what, or whether the printed numbers should be kept.

Rules:
1. Keep the printed value by default. Change a number only when the evidence supports it.
2. Correct only when the checks pin down the value. A comparison table (XIX-XXI) and the State column come
   from the same worksheet and count as one source. The State column is supporting evidence only: a value
   that is right by its own row is preferred even when the State total backs the printed value.
3. A correction has to be a plausible misprint: one digit changed (most often 3/8, 2/3, 7/8/9) or two
   neighboring digits swapped. A digit added or dropped, or a larger change, needs stronger evidence.
4. When a term or rate does not fit its row, find which number is wrong. If an input is the misprint,
   correct the input. If the inputs pass every other check, the term or rate is the misprint. Keep the
   printed value if another check supports it, if the implied value is outside the range printed for other
   counties, or if the gap is rounding-sized (under 0.5% of the value, or under twice the tolerance).
5. When the checks disagree, keep the printed value.

Check definitions: existing No. = No. x term (/12 for chattels, term in months); whole acres = acres x term;
term = principal in force / amount recorded; rate = 2 x interest / principal for lands and lots.

You may recommend correcting any one cell named in the evidence, not only the proposed one.
Answer with JSON only: {"recommendation": "keep" or "correct", "column": the column name of the cell to
correct (blank for keep), "value": the corrected value as printed digits (blank for keep), "reason": one
sentence}."""


def evidence(i):
    """The text GPT sees for case i: show(i), then every check on the cells involved."""
    text = io.StringIO()
    with contextlib.redirect_stdout(text):
        show(i)
    case = queue.loc[i]
    year, county = int(case["year"]), case["county"]
    involved = {cell for c in checks if c["year"] == year and c["county"] == county and passes(c) is False
                for cell in c["cells"]}
    lines = ["", "All checks on these cells:"]
    for c in checks:
        if c["year"] == year and c["county"] == county and involved & set(c["cells"]):
            result = passes(c)
            if result is None:
                continue
            gap, tol = evaluate(c)
            cells = ", ".join(f"{cell[2]} {printed[cell]}" for cell in c["cells"])
            lines.append(f"  - {'passes' if result else 'FAILS'}: {c['name']}: off by {gap:,.4g} "
                         f"(allowed {tol:.2g})   [{cells}]")
    return text.getvalue() + "\n".join(lines)


def ask(i):
    """Send case i to GPT and return its answer as a dict."""
    response = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"},
        json={"model": MODEL, "response_format": {"type": "json_object"},
              "messages": [{"role": "system", "content": RULES}, {"role": "user", "content": evidence(i)}]},
        timeout=300)
    response.raise_for_status()
    answer = json.loads(response.json()["choices"][0]["message"]["content"])
    return {"k": str(i), "model": MODEL,
            "recommendation": str(answer.get("recommendation", "")).strip().lower(),
            "column": str(answer.get("column", "") or "").strip(),
            "value": str(answer.get("value", "") or "").replace(",", "").strip(),
            "reason": str(answer.get("reason", "")).strip()}


def run():
    """Ask GPT about every review case not yet in gpt_recommendations.csv, then fill decisions.csv."""
    gpt = (pd.read_csv(GPT_FILE, dtype=str, keep_default_na=False) if GPT_FILE.exists()
           else pd.DataFrame(columns=["k", "model", "recommendation", "column", "value", "reason"]))
    todo = [i for i in review_cases if str(i) not in set(gpt["k"])]
    with ThreadPoolExecutor(max_workers=6) as pool:  # six cases at a time
        for future in as_completed([pool.submit(ask, i) for i in todo]):
            gpt = pd.concat([gpt, pd.DataFrame([future.result()])], ignore_index=True)
            gpt = gpt.sort_values("k", key=lambda k: k.astype(int))
            gpt.to_csv(GPT_FILE, index=False)  # saved after every answer
            print("asked", future.result()["k"])

    # A decisions row gets "correct" only if GPT corrects that row's cell (k = "35b" uses case 35's answer).
    # GPT names cells loosely: the file column ("term"), the panel variable ("lots_term_yrs"), or the
    # table kind plus the column ("lands_existing_n"). All three count as that row's cell.
    decisions = pd.read_csv(DECISIONS, dtype=str, keep_default_na=False)
    by_k = gpt.set_index("k")
    for j, r in decisions.iterrows():
        answer = by_k.loc[r["k"].rstrip("abcdefgh")]
        kind = r["variable"].split("_")[0]  # lands, lots, chattel, ...
        names = {r["column"], r["variable"], f"{kind}_{r['column']}"}
        said = answer["column"]
        same_cell = answer["recommendation"] == "correct" and (said in names or r["variable"] in said)
        decisions.loc[j, "gpt_recommendation"] = "correct" if same_cell else "keep"
        decisions.loc[j, "gpt_value"] = answer["value"] if same_cell else ""
        if r["decision"]:  # agree = same decision and, for a correction, the same value
            mine = number(r["value"] or r["proposed"]) if r["decision"] == "correct" else None
            theirs = number(answer["value"]) if same_cell else None
            same = r["decision"] == decisions.loc[j, "gpt_recommendation"] and mine == theirs
            decisions.loc[j, "agree"] = "yes" if same else "no"
    decisions.to_csv(DECISIONS, index=False)
    print(len(gpt), "GPT answers;", (decisions["gpt_recommendation"] == "correct").sum(), "of",
          len(decisions), "rows recommended for correction")


if __name__ == "__main__":
    run()

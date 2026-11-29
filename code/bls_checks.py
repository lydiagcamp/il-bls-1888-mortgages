"""The machinery behind the numbered steps in this folder (see README.md).

Reads the IL BLS transcription files (numbers exactly as printed in the Fifth Biennial Report, 1888), builds every
internal check the Report allows, searches for plausible misprints and proposes a decision for each county-year with
a failing check, following the rules in DECISION_RULES.md.

Importing this file does all of that. The steps then use it: 1_spot_check.ipynb draws the spot-check sample,
2_find_errors.ipynb counts the candidate errors and writes decisions.csv, 3_gpt_recommend.py adds GPT's
recommendations, and 4_build_values.ipynb builds the final values and the list of the Report's footnotes.
Nothing here writes a file.
"""


# ====================================================================================================
# Step 0. Find the files
# ====================================================================================================
#
# Everything is found relative to this file, so it works no matter where it is run from. The transcriptions are in
# data/transcriptions/ (the public repo) or, inside the debt_mobilization project, in its data folder.

import csv  # reading and writing .csv files
import re  # searching text (for page numbers in the file headers)
from pathlib import Path  # locating files

import pandas as pd  # tables (like a data frame in R)

OUT = Path(__file__).resolve().parents[1]  # the folder above code/
TRANS = OUT / "data/transcriptions"  # the printed numbers
if not TRANS.exists():
    TRANS = OUT.parents[2] / "data/1_raw/impersonality/transcriptions"
HAND = OUT / "data/filled_by_hand"  # files filled in by hand: decisions.csv, spot_check_sample.csv, the county lists
GENERATED = OUT / "data/generated"  # files the code writes: GPT answers, the final values, the footnotes


# ====================================================================================================
# Step 1. Read the printed numbers
# ====================================================================================================
#
# Each transcription file is one printed table, typed in exactly as printed: one row per county, columns separated
# by |, lines starting with # are reading notes. The dictionaries below say which file holds which table.
#
# Tables IX (1880) and XV (1870) print seven S-county names one row off (rule R7). relabel maps each printed
# name to the true county, and is applied to those two tables only.

# The three main tables per year: lands, lots (town property) and chattels
MAIN = {
    (1887, "lands"): "table01_lands_1887.txt",
    (1887, "lots"): "table02_lots_1887.txt",
    (1887, "chattel"): "table03_chattels_1887.txt",
    (1880, "lands"): "table07_lands_1880.txt",
    (1880, "lots"): "table08_lots_1880.txt",
    (1880, "chattel"): "table09_chattels_1880.txt",
    (1870, "lands"): "table13_lands_1870.txt",
    (1870, "lots"): "table14_lots_1870.txt",
    (1870, "chattel"): "table15_chattels_1870.txt",
}
# The average term and rate columns of the same tables (typed into separate files)
TERM_RATE = {key: name.replace(".txt", "_term_rate.txt") for key, name in MAIN.items()}
ACRES = {1887: "table01_lands_1887_acres.txt", 1880: "table07_lands_1880_acres.txt", 1870: "table13_lands_1870_acres.txt"}
CLASSES = {1887: "table06_chattel_class_1887.txt", 1880: "table12_chattel_class_1880.txt", 1870: "table18_chattel_class_1870.txt"}
LOANS = {1887: "table05_loans_deferred_1887.txt", 1880: "table11_loans_deferred_1880.txt", 1870: "table17_loans_deferred_1870.txt"}
COMPARE = {"lands": "table19_lands_compare.txt", "lots": "table20_lots_compare.txt", "chattel": "table21_chattels_compare.txt"}
OUTSTATE = {1887: "table23_outstate_1887.txt", 1880: "table23_outstate_1880.txt", 1870: "table23_outstate_1870.txt"}

SHIFTED = {"table09_chattels_1880.txt", "table15_chattels_1870.txt",
           "table09_chattels_1880_term_rate.txt", "table15_chattels_1870_term_rate.txt"}
NOT_NUMBERS = {"src", "flag", "note"}  # text columns in the term/rate files

relabel = {}
with open(HAND / "s_county_relabel.csv") as f:
    for row in csv.DictReader(f):
        relabel[row["printed_label"]] = row["true_county"]

with open(HAND / "counties.csv") as f:
    COUNTIES = [row["county"] for row in csv.DictReader(f)]


# printed is one big dictionary. Its key is a cell: (file, county, column). Its value is the text exactly as
# printed ("949758", ".0690", or "" for a blank cell). The printed State row of each table goes into state.

printed = {}  # (file, county, column) -> text as printed
state = {}  # (file, column) -> text of the printed State row
page = {}  # file -> page reference from the file's first line, e.g. "pp. lx-lxi (PDF 67-68)"


def read_file(name):
    """Read one transcription file into `printed` and `state`."""
    lines = (TRANS / name).read_text().splitlines()
    first_note = lines[0]
    found = re.search(r"pp?\. [^)]*\)", first_note)  # "pp. lx-lxi (PDF 67-68)"
    page[name] = found.group(0) if found else ""
    lines = [line for line in lines if line.strip() and not line.startswith("#")]
    header = [h.strip() for h in lines[0].split("|")]
    for line in lines[1:]:
        parts = [p.strip() for p in line.split("|")]
        row = dict(zip(header, parts))
        county = row.pop("county")
        if name in SHIFTED:
            county = relabel.get(county, county)  # rule R7
        for column, text in row.items():
            if column in NOT_NUMBERS:
                continue
            if county == "The State":
                state[(name, column)] = text
            else:
                printed[(name, county, column)] = text


all_files = (list(MAIN.values()) + list(TERM_RATE.values()) + list(ACRES.values()) + list(CLASSES.values())
             + list(LOANS.values()) + list(COMPARE.values()) + list(OUTSTATE.values()))
for name in all_files:
    read_file(name)


def number(text):
    """Turn printed text into a number: '949758' -> 949758.0, '.08' -> 0.08, '' -> None."""
    if text is None or text == "":
        return None
    return float(text)


def decimals(text):
    """How many digits are printed after the decimal point: '.0690' -> 4, '2.9' -> 1, '949758' -> 0."""
    if "." not in text:
        return 0
    return len(text.split(".")[1])


# ====================================================================================================
# Step 2. The checks
# ====================================================================================================
#
# A check is one equation the printed numbers should satisfy. There are three kinds:
#
# | kind | equation | tolerance |
# |---|---|---|
# | sum | left cells add up to right cells | exact (0.5) |
# | times | left ≈ a × b × factor (e.g. existing No. ≈ No. × term) | the rounding of the printed term |
# | ratio | left ≈ a / b × factor (e.g. term ≈ principal / amount) | 1.5 units of the last printed digit |
#
# The source of a check says what the evidence is: row (other cells in the same printed row), table (a
# different printed table), or derived (a term, rate or in-force figure computed by the Report). Two checks only
# count as *independent* evidence if they use different cells.
#
# Each check is stored as a dictionary, so you can print one and read it (checks[0]).

checks = []  # every check, one dictionary each


def add_check(kind, source, name, year, county, left, right=None, a=None, b=None, factor=1, loose=0):
    """Store one check. `left`/`right` are lists of cells (sum checks); `a`/`b` are single cells.
    `loose` widens the tolerance by that share of the left value, where the Report itself is loose."""
    checks.append({"id": len(checks), "kind": kind, "source": source, "name": name, "year": year,
                   "county": county, "left": left, "right": right or [], "a": a, "b": b, "factor": factor,
                   "loose": loose})


for county in COUNTIES:
    for (year, kind_of_debt), f in MAIN.items():
        tr = TERM_RATE[(year, kind_of_debt)]
        months = 12 if kind_of_debt == "chattel" else 1  # chattel terms are printed in months
        # 1. principal + interest = total in force
        add_check("sum", "row", f"{kind_of_debt}: principal + interest = total", year, county,
                  left=[(f, county, "existing_principal"), (f, county, "existing_interest")],
                  right=[(f, county, "existing_total")])
        # 2. existing No. = No. recorded x average term
        add_check("times", "derived", f"{kind_of_debt}: existing No. = No. x term", year, county,
                  left=[(f, county, "existing_n")], a=(f, county, "n"), b=(tr, county, "term"), factor=1 / months,
                  loose=0.02 if kind_of_debt == "chattel" else 0)  # the Report's chattel counts are often off by 1-2
        # 3. average term = principal / amount recorded
        add_check("ratio", "derived", f"{kind_of_debt}: term = principal / amount", year, county,
                  left=[(tr, county, "term")], a=(f, county, "existing_principal"), b=(f, county, "amount"),
                  factor=months)
        # 4. average rate = interest / principal (x 2 for lands and lots; the x 2 reproduces nearly every printed rate)
        add_check("ratio", "derived", f"{kind_of_debt}: rate = interest / principal", year, county,
                  left=[(tr, county, "rate")], a=(f, county, "existing_interest"), b=(f, county, "existing_principal"),
                  factor=1 if kind_of_debt == "chattel" else 2)

    for year in [1887, 1880, 1870]:
        # 5. chattel classes add up to the class-table total, and that total = the main chattel table
        c = CLASSES[year]
        main = MAIN[(year, "chattel")]
        classes = ["ls", "hh", "me", "ma", "gr", "ga", "pi", "mi"]
        for unit, main_col in [("n", "n"), ("a", "amount")]:
            add_check("sum", "row", f"chattel classes ({unit}) add up to the class total", year, county,
                      left=[(c, county, f"{x}_{unit}") for x in classes], right=[(c, county, f"tot_{unit}")])
            add_check("sum", "table", f"chattel class total ({unit}) = main chattel table", year, county,
                      left=[(c, county, f"tot_{unit}")], right=[(main, county, main_col)])
        # 6. lands loans + deferred payments = lands principal + interest
        land = MAIN[(year, "lands")]
        add_check("sum", "table", "lands: loans + deferred = principal + interest", year, county,
                  left=[(LOANS[year], county, "lands_loans"), (LOANS[year], county, "lands_deferred")],
                  right=[(land, county, "existing_principal"), (land, county, "existing_interest")])
        # 7. whole number of acres = acres x average term
        add_check("times", "derived", "lands: whole acres = acres x term", year, county,
                  left=[(ACRES[year], county, "whole_acres")], a=(ACRES[year], county, "acres"),
                  b=(TERM_RATE[(year, "lands")], county, "term"))

    # 8. comparison tables XIX-XXI repeat existing No. and principal
    for kind_of_debt, f in COMPARE.items():
        for suffix, year in [("70", 1870), ("80", 1880), ("87", 1887)]:
            if (f, county, "n" + suffix) not in printed:
                continue
            main = MAIN[(year, kind_of_debt)]
            add_check("sum", "table", f"{kind_of_debt}: existing No. = Table {f[5:7]}", year, county,
                      left=[(main, county, "existing_n")], right=[(f, county, "n" + suffix)])
            add_check("sum", "table", f"{kind_of_debt}: principal = Table {f[5:7]}", year, county,
                      left=[(main, county, "existing_principal")], right=[(f, county, "amt" + suffix)])

    # 9. out-of-state 1887: in force = recorded x term
    o = OUTSTATE[1887]
    for rec, force in [("n", "f_n"), ("amount", "f_amt"), ("acres", "f_ac"), ("lots", "f_lots")]:
        add_check("times", "derived", f"out-of-state: in force {rec} = recorded x term", 1887, county,
                  left=[(o, county, force)], a=(o, county, rec), b=(o, county, "term"))


# evaluate works out one check. It returns the gap (how far the equation is off) and the tolerance (how
# far off it may be from rounding alone). values holds any trial changes; a cell not in values keeps its printed
# value. A check that needs a blank cell, or divides by zero, is skipped (returns None).

def value_of(cell, values):
    """The number in a cell: the trial value if there is one, else the printed value."""
    if cell in values:
        return number(values[cell])
    return number(printed.get(cell))


def text_of(cell, values):
    if cell in values:
        return values[cell]
    return printed.get(cell, "")


def evaluate(check, values={}):
    """Return (gap, tolerance) for one check, or None if it cannot be computed."""
    left = [value_of(cell, values) for cell in check["left"]]
    if None in left:
        return None
    if check["kind"] == "sum":
        right = [value_of(cell, values) for cell in check["right"]]
        if None in right:
            return None
        return sum(left) - sum(right), 0.5
    a, b = value_of(check["a"], values), value_of(check["b"], values)
    if a is None or b is None or b == 0 or a == 0:
        return None
    f = check["factor"]
    if check["kind"] == "times":  # left = a x b x factor; b (a term) is rounded
        # allow 1 unit of the term's last printed digit (not just the half unit of rounding): the Report's own
        # arithmetic is often slightly off. More than 1 unit would hide real misprints (Whiteside 1880 acres).
        half_unit = 1.0 * 10 ** -decimals(text_of(check["b"], values))
        loose = 1 + check["loose"] * abs(left[0]) if check["loose"] else 0
        return left[0] - a * b * f, 0.5 + abs(a) * half_unit * f + loose + 1e-9
    if check["kind"] == "ratio":  # left = a / b x factor; left (a term or rate) is rounded
        # allow 1.5 units of the last printed digit: the Report's own arithmetic is often 1 unit off
        allowed = 1.5 * 10 ** -decimals(text_of(check["left"][0], values))
        implied = a / b * f
        return left[0] - implied, allowed + abs(implied) * (0.5 / abs(a) + 0.5 / abs(b)) + 1e-9


def passes(check, values={}):
    """True if the check holds, False if it fails, None if it cannot be computed."""
    result = evaluate(check, values)
    if result is None:
        return None
    gap, tolerance = result
    return abs(gap) <= tolerance


# Which checks use which cell (so a trial change only re-runs the checks it touches)
checks_using = {}
for check in checks:
    cells = check["left"] + check["right"] + [c for c in [check["a"], check["b"]] if c]
    check["cells"] = cells
    for cell in cells:
        checks_using.setdefault(cell, []).append(check)

failed = [c for c in checks if passes(c) is False]


# Column checks. Each county column should add up to the printed State row. A column gap does not say *which*
# county is wrong, so it is not a check on any one cell. It is used as supporting evidence: a proposed fix that
# closes the gap (or moves it toward zero) is supported by the State total.

column_gap = {}  # (file, column) -> county sum minus printed State
for (name, column), text in state.items():
    if text == "" or column in ("term", "rate") or column.startswith("f_"):
        continue  # the State term/rate and the in-force State row are not county sums
    cells = [(name, county, column) for county in COUNTIES]
    total = sum(number(printed[c]) or 0 for c in cells)
    column_gap[(name, column)] = total - number(text)

open_columns = {k: v for k, v in column_gap.items() if v != 0}


def column_effect(cell, new_text):
    """Does changing this cell move its column toward the State total? 'ties', 'closer', 'farther' or ''."""
    key = (cell[0], cell[2])
    if key not in column_gap:
        return ""
    old = column_gap[key]
    new = old + number(new_text) - (number(printed[cell]) or 0)
    if new == 0:
        return "ties"
    if abs(new) < abs(old):
        return "closer"
    return "farther"

# Could be A reason that the calculations are wrong, but not the only one


# ====================================================================================================
# Step 3. Plausible misprints (rule R3)
# ====================================================================================================
#
# For a printed number, misprints lists the values it could have been meant to be, and how:
#
# - one digit changed (3 ↔ 8 is the most common),
# - two neighboring digits swapped,
# - the same digit changed everywhere it appears (Kankakee 52,524 for 32,324),
# - a digit dropped or added (Carroll 33 for 330).
#
# Only the first two can be proposed automatically; the others always go to review.

AUTO_KINDS = {"one digit", "swapped"}


def misprints(text):
    """Return {candidate text: how it differs} for one printed number."""
    found = {}
    if text == "" or text is None:
        return found
    digit_positions = [i for i, ch in enumerate(text) if ch.isdigit()]
    for i in digit_positions:  # one digit changed
        for d in "0123456789":
            if d != text[i]:
                found[text[:i] + d + text[i + 1:]] = "one digit"
    for i in digit_positions:  # two neighboring digits swapped
        j = i + 1
        if j in digit_positions and text[i] != text[j]:
            found.setdefault(text[:i] + text[j] + text[i] + text[j + 1:], "swapped")
    for d in set(text) - {"."}:  # the same digit changed everywhere
        if text.count(d) >= 2:
            for e in "0123456789":
                if e != d:
                    found.setdefault(text.replace(d, e), "same digit throughout")
    for i in range(len(text) + 1):  # a digit added
        for d in "0123456789":
            found.setdefault(text[:i] + d + text[i:], "digit added or dropped")
    for i in digit_positions:  # a digit dropped
        found.setdefault(text[:i] + text[i + 1:], "digit added or dropped")
    # drop impossible numbers ("0123", "", ".")
    good = {}
    for cand, how in found.items():
        if cand in ("", ".") or cand == text:
            continue
        if "." not in cand and len(cand) > 1 and cand[0] == "0":
            continue
        good[cand] = how
    return good


# ====================================================================================================
# Step 4. Propose a decision for each problem (rules R2-R5)
# ====================================================================================================
#
# A problem is one county-year with at least one failing check. propose works through it in two parts.
#
# Part A, misprints (R2 + R3). Repeat until nothing more can be fixed:
#
# 1. collect every cell used by a failing check;
# 2. try every plausible misprint of every such cell;
# 3. keep a trial value only if it fixes at least one failing check and breaks none that passed;
# 4. count its support: the failing checks it fixes, plus one if the State column ties or gets closer;
# 5. apply the best-supported fix (a column that *ties* beats one that only gets closer).
#
# The fix is auto if it has support from at least two sources, is a one-digit or swapped change, no other fix
# is as good, and no earlier step for the county-year went to review (a later fix may depend on that guess).
# Otherwise it goes to review, with the other options listed.
#
# Part B, a term or rate that still does not fit (R4). A printed term or rate is replaced by the value implied
# by its own row (auto) when:
#
# - the cells it is computed from are verified (every other check on them holds), so the term or rate itself is
#   the misprint;
# - no other check supports the printed value (e.g. No. × term fits the printed term but not the implied one,
#   as for Bond and Cass 1880);
# - the implied value is plausible: inside the range printed for the other counties (Henderson 1887's implied
#   rate of .0293 is not);
# - the gap is not rounding-sized: at least 0.5% of the value and twice the tolerance (Williamson 1870,
#   LaSalle 1880 and Jasper 1887 are smaller, so they go to review, where the usual call is to keep the printed value).
#
# Anything else goes to review, and so does every check that nothing explains (R4 "unexplained", R5 conflicts,
# R6 footnotes).

def verified(cell, values, skip):
    """True if every check on this cell, other than `skip`, holds (and at least one can be computed)."""
    results = [passes(c, values) for c in checks_using.get(cell, []) if c is not skip]
    results = [r for r in results if r is not None]
    return len(results) > 0 and all(results)


def column_range(cell):
    """Smallest and largest value printed in this cell's column (all counties)."""
    found = [number(printed[(cell[0], county, cell[2])]) for county in COUNTIES]
    found = [x for x in found if x is not None]
    return min(found), max(found)


def describe(option):
    return f"{option['cell'][2]} {option['printed']} -> {option['proposed']} ({option['how']}; support {option['support']})"


def try_misprints(cells, values):
    """Part A: every plausible misprint of these cells, with what it fixes and what it breaks."""
    options = []
    for cell in cells:
        for cand, how in misprints(printed.get(cell, "")).items():
            trial = dict(values)
            trial[cell] = cand
            fixed, broken = [], []
            for c in checks_using.get(cell, []):
                before, after = passes(c, values), passes(c, trial)
                if before is False and after is True:
                    fixed.append(c)
                if before is True and after is False:
                    broken.append(c)
            if not fixed:
                continue
            # a term or rate whose only fix is its own ratio is handled by Part B instead
            if cell[2] in ("term", "rate") and len(fixed) == 1 and fixed[0]["kind"] == "ratio":
                continue
            column = column_effect(cell, cand)
            # the comparison tables (XIX-XXI) share the State-total worksheet, so when one of them is fixed,
            # the State column agreeing is not a second, independent source
            shares_worksheet = any(c["source"] == "table" for c in fixed)
            support = len(fixed) + (1 if column in ("ties", "closer") and not shares_worksheet else 0)
            options.append({"cell": cell, "printed": printed[cell], "proposed": cand, "how": how,
                            "fixes": [c["name"] for c in fixed], "breaks": [c["name"] for c in broken],
                            "column": column, "support": support})
    return options


def propose(year, county):
    """Search for the decisions the rules make for one county-year. Returns a list of steps (dictionaries)."""
    my_checks = [c for c in checks if c["year"] == year and c["county"] == county]
    values = {}  # fixes accepted so far
    steps = []

    # Part A: misprints
    while True:
        failing = [c for c in my_checks if passes(c, values) is False]
        cells = sorted({cell for c in failing for cell in c["cells"] if cell not in values})
        options = [o for o in try_misprints(cells, values) if not o["breaks"]]
        if not options:
            break
        options.sort(key=lambda o: (-o["support"], o["column"] != "ties", o["how"] not in AUTO_KINDS))
        best = options[0]
        as_good = [o for o in options[1:] if o["support"] == best["support"]
                   and (o["column"] == "ties") == (best["column"] == "ties")]
        # other options to show a reviewer: the best one for each other cell first, then the rest
        others = options[1:]
        first_per_cell = [o for i, o in enumerate(others) if o["cell"] not in [x["cell"] for x in others[:i]]]
        others = first_per_cell + [o for o in others if o not in first_per_cell]
        best["alternatives"] = [describe(o) for o in others[:6]]
        # automatic only if clear-cut, and only if no earlier step for this county-year was a review guess
        clear = (best["support"] >= 2 and best["how"] in AUTO_KINDS and not as_good
                 and all(step["status"] == "auto" for step in steps))
        best["status"] = "auto" if clear else "review"
        best["rule"] = "R2" if clear else ""
        steps.append(best)
        values[best["cell"]] = best["proposed"]

    # Part B: a term or rate that still does not fit its row
    for c in my_checks:
        if c["kind"] != "ratio" or passes(c, values) is not False:
            continue
        target = c["left"][0]
        implied = value_of(c["a"], values) / value_of(c["b"], values) * c["factor"]
        implied_text = f"{implied:.{max(decimals(printed[target]), 3)}f}"
        trial = dict(values)
        trial[target] = implied_text
        others = [x for x in checks_using[target] if x is not c]
        # a check supports the printed value if it holds with the printed value but not with the implied one,
        # judged both with and without the extra slack for chattel counts
        supports_printed = sorted({x["name"] for x in others + [dict(x, loose=0) for x in others]
                                   if passes(x, values) is True and passes(x, trial) is False})
        supports_implied = [x["name"] for x in others if passes(x, values) is False and passes(x, trial) is True]
        low, high = column_range(target)
        inputs_ok = verified(c["a"], values, skip=c) and verified(c["b"], values, skip=c)
        plausible = low <= implied <= high
        gap, tol = evaluate(c, values)
        reasons = []
        small_gap = abs(gap) < 0.005 * implied or abs(gap) < 2 * tol
        if small_gap:
            reasons.append(f"small gap ({abs(gap) / implied:.2%} of the value): often rounding, usually keep printed")
        if not inputs_ok:
            reasons.append("an input cell fails another check")
        if supports_printed:
            reasons.append("the printed value is supported by: " + "; ".join(supports_printed))
        if not plausible:
            reasons.append(f"implied {implied:.4f} is outside the printed range {low}-{high}")
        steps.append({"cell": target, "printed": printed[target], "proposed": implied_text,
                      "how": "implied by its row", "fixes": [c["name"]] + supports_implied, "breaks": [],
                      "column": "", "support": 1 + len(supports_implied), "alternatives": reasons,
                      "status": "review" if reasons else "auto", "rule": "" if reasons else "R4",
                      "small_gap": small_gap, "check": c["name"]})
        if not reasons and any(step["status"] == "review" for step in steps[:-1]):
            steps[-1].update(status="review", rule="")
            steps[-1]["alternatives"].append("depends on an earlier review decision in this county-year")
        if not reasons:
            values[target] = implied_text

    # Checks still failing: nothing plausible explains them. List the fixes that would conflict with another check.
    already_cases = {step.get("check") for step in steps}
    for c in my_checks:
        if passes(c, values) is False and c["name"] not in already_cases:
            gap, tol = evaluate(c, values)
            conflicts = [o for o in try_misprints(c["cells"], values) if c["name"] in o["fixes"]]
            conflicts.sort(key=lambda o: (-o["support"], o["how"] not in AUTO_KINDS))
            steps.append({"cell": None, "status": "review", "rule": "", "unexplained": c["name"],
                          "gap": round(gap, 4), "cells_used": c["cells"],
                          "alternatives": [describe(o) + " but breaks " + "; ".join(o["breaks"])
                                           for o in conflicts[:4]]})
    return steps


problems = sorted({(c["year"], c["county"]) for c in failed})
proposals = []  # one row per proposed step
for year, county in problems:
    for i, step in enumerate(propose(year, county)):
        step = dict(step)
        step["year"], step["county"] = year, county
        proposals.append(step)

queue = pd.DataFrame(proposals)


# ====================================================================================================
# Step 5. Which printed cells feed the panel?
# ====================================================================================================
#
# panel_cell translates a panel variable (a column of il_bls_values.csv) into the printed cell it comes from. Cells that
# feed no panel variable (interest, totals, other chattel classes, comparison tables, in-force columns) are still
# checked, since they help locate misprints, but a misprint there does not change the panel.

CLASS_COLUMNS = {"livestock_flow_n": "ls_n", "livestock_flow_amt": "ls_a", "growing_crops_flow_n": "gr_n",
                 "growing_crops_flow_amt": "gr_a", "garnered_crops_flow_n": "ga_n", "garnered_crops_flow_amt": "ga_a"}
OUTSTATE_COLUMNS = {"outstate_realestate_flow_n": "n", "outstate_realestate_flow_amt": "amount",
                    "outstate_lands_flow_acres": "acres", "outstate_lots_flow_lots": "lots"}
ACRES_COLUMNS = {"lands_flow_acres": "acres", "lands_extrap_acres": "whole_acres"}
LOANS_COLUMNS = {"lands_loans_amt": "lands_loans", "lands_deferred_amt": "lands_deferred"}
MAIN_COLUMNS = {"flow_n": "n", "flow_amt": "amount", "extrap_n": "existing_n", "extrap_amt": "existing_principal"}


def panel_cell(variable, year, county):
    """The printed cell behind one panel variable, e.g. ('lands_extrap_amt', 1887, 'Jersey')."""
    for kind_of_debt in ["lands", "lots", "chattel"]:
        for ending, column in MAIN_COLUMNS.items():
            if variable == f"{kind_of_debt}_{ending}":
                return (MAIN[(year, kind_of_debt)], county, column)
        if variable.startswith(f"{kind_of_debt}_term"):
            return (TERM_RATE[(year, kind_of_debt)], county, "term")
        if variable == f"{kind_of_debt}_rate":
            return (TERM_RATE[(year, kind_of_debt)], county, "rate")
    if variable in CLASS_COLUMNS:
        return (CLASSES[year], county, CLASS_COLUMNS[variable])
    if variable in OUTSTATE_COLUMNS:
        return (OUTSTATE[year], county, OUTSTATE_COLUMNS[variable])
    if variable in ACRES_COLUMNS:
        return (ACRES[year], county, ACRES_COLUMNS[variable])
    if variable in LOANS_COLUMNS:
        return (LOANS[year], county, LOANS_COLUMNS[variable])
    raise ValueError("unknown panel variable: " + variable)


PANEL_VARIABLES = ([f"{k}_{e}" for k in ["lands", "lots", "chattel"] for e in MAIN_COLUMNS]
                   + ["lands_term_yrs", "lots_term_yrs", "chattel_term_mo", "lands_rate", "lots_rate", "chattel_rate"]
                   + list(CLASS_COLUMNS) + list(OUTSTATE_COLUMNS) + list(ACRES_COLUMNS) + list(LOANS_COLUMNS))
cell_to_variable = {}
for variable in PANEL_VARIABLES:
    for year in [1887, 1880, 1870]:
        for county in COUNTIES:
            cell_to_variable[panel_cell(variable, year, county)] = variable

year_of_file = {}
for d in [MAIN, TERM_RATE]:
    for (year, _), name in d.items():
        year_of_file[name] = year
for d in [ACRES, CLASSES, LOANS, OUTSTATE]:
    for year, name in d.items():
        year_of_file[name] = year


# ====================================================================================================
# Step 6. The candidate errors
# ====================================================================================================
#
# A cell is checked if at least one check on it can be computed, so a misprint there would be caught. The candidate
# errors are the cells where the search proposes a fix. Rounding-sized term/rate gaps (usually kept as printed) and
# checks that no plausible misprint explains are not counted. The cases that matter for the panel are the candidate
# errors in panel cells (93 cases, since 2 cells come up twice): auto ones are corrected without review, review
# ones go to decisions.csv.

nonblank = [cell for cell, text in printed.items() if text != ""]
panel_cells = [c for c in nonblank if c in cell_to_variable]
checked = {cell for check in checks if passes(check) is not None for cell in check["cells"]}
flagged = {cell for check in failed for cell in check["cells"]}
found = {row["cell"] for row in proposals if row.get("cell") and not row.get("small_gap")}
unexplained = [row for row in proposals if not row.get("cell")]

is_panel = queue["cell"].apply(lambda c: isinstance(c, tuple) and c in cell_to_variable)
not_rounding = ~queue["small_gap"].eq(True)  # rounding-sized term/rate gaps are not counted
panel_cases = list(queue.index[is_panel & not_rounding])
auto_cases = [i for i in panel_cases if queue.loc[i, "status"] == "auto"]
review_cases = [i for i in panel_cases if queue.loc[i, "status"] == "review"]
DECISIONS = HAND / "decisions.csv"


def read_decisions():
    """Read decisions.csv. Returns the table and final_value: cell -> corrected text, from the auto cases and the
    rows I marked correct (value blank = proposed). Cells not in final_value keep their printed value."""
    decisions = pd.read_csv(DECISIONS, dtype=str, keep_default_na=False)
    decisions["decision"] = decisions["decision"].str.strip().str.lower()
    bad = decisions[~decisions["decision"].isin(["", "correct", "keep"])]
    assert bad.empty, f"decision must be 'correct', 'keep' or blank; see k = {list(bad['k'])}"
    missing = {case_key(i) for i in review_cases} - set(decisions["case_id"])
    if missing:
        print("Warning: review cases not in decisions.csv:", sorted(missing))

    final_value = {queue.loc[i, "cell"]: queue.loc[i, "proposed"] for i in auto_cases}
    corrections = decisions[decisions["decision"] == "correct"]
    twice = corrections[corrections.duplicated(["file", "county", "column"], keep=False)]
    if not twice.empty:
        print("Warning: the same cell is corrected in two rows (the last one counts): k =", list(twice["k"]))
    for _, r in corrections.iterrows():
        value = (r["value"].strip() or r["proposed"]).replace(",", "").replace("$", "")
        final_value[(r["file"], r["county"], r["column"])] = value
    return decisions, final_value


def case_key(i):
    """A name for case i that stays the same when the queue is rebuilt: year, county and the cell."""
    case = queue.loc[i]
    return f"{int(case['year'])} {case['county']} " + "|".join(case["cell"])


def pdf_page(name, county):
    """PDF page(s) of a county row. Table XXIII has Adams-Menard on one page and Mercer-Woodford on another."""
    if name in OUTSTATE.values():
        first = re.findall(r"PDF (\d+)", open(TRANS / name).readline())
        return "PDF " + (first[0] if county <= "Menard" else first[1])
    return page[name].split("(")[-1].rstrip(")")  # e.g. "PDF 67-68"; counties run in alphabetical order


def failing_checks(year, county):
    """The checks that fail on the printed values in one county-year, in words."""
    lines = []
    for c in checks:
        if c["year"] == year and c["county"] == county and passes(c) is False:
            gap, tol = evaluate(c)
            lines.append(f"{c['name']}: off by {gap:,.4g} (allowed {tol:.2g})")
    return "; ".join(lines)


def show(i):
    """Print case i in plain words."""
    case = queue.loc[i]
    year, county = int(case["year"]), case["county"]
    print(f"Case {i} of {len(queue) - 1}: {county} {year}   (status: {case['status']})")
    print()
    print("Checks that fail on the printed values:")
    for c in checks:
        if c["year"] == year and c["county"] == county and passes(c) is False:
            gap, tol = evaluate(c)
            cells = ", ".join(f"{cell[2]} {printed[cell]}" for cell in c["cells"])
            print(f"  - {c['name']}: off by {gap:,.4g} (allowed {tol:.2g})   [{cells}]")
    print()
    if isinstance(case.get("cell"), tuple):
        cell = case["cell"]
        in_panel = cell_to_variable.get(cell, "not in the panel")
        print(f"Proposed fix: {cell[0]}, column '{cell[2]}' ({in_panel})")
        print(f"  printed {case['printed']}  ->  {case['proposed']}   ({case['how']})")
        print(f"  fixes: {'; '.join(case['fixes'])}")
        print(f"  State column: {case['column'] or 'no State total'}")
        for line in case["alternatives"]:
            print("  note:" if case["how"] == "implied by its row" else "  also possible:", line)
        print(f"  page: {pdf_page(cell[0], county)}")
    else:
        print("No plausible misprint explains this check:", case["unexplained"])
        print("  cells:", ", ".join(f"{cell[0]} {cell[2]} = {printed[cell]}" for cell in case["cells_used"]))
        for line in case["alternatives"]:
            print("  possible fix:", line)
        print("  page:", page[case["cells_used"][0][0]])


# ====================================================================================================
# Extra numbers
# ====================================================================================================
#
# Not needed for the 91; 2_find_errors.ipynb shows them at the end.

def error_rate_table():
    """Misprint rates for all printed cells and for panel cells, with the upper bound and unseen misprints."""
    rows = []
    for label, cells in [("all printed cells", nonblank),
                         ("cells that feed the panel", [c for c in nonblank if c in cell_to_variable])]:
        cells = set(cells)
        n_checked = len(cells & checked)
        n_found = len(cells & found)
        n_unexplained = sum(1 for row in unexplained if set(row["cells_used"]) & cells)
        rate = n_found / n_checked
        rows.append({"cells": label, "N": len(cells), "checked": n_checked,
                     "checked %": round(100 * n_checked / len(cells), 1),
                     "flagged": len(cells & flagged), "misprints found": n_found,
                     "misprint % (of checked)": round(100 * rate, 2), "unexplained": n_unexplained,
                     "upper bound %": round(100 * (n_found + n_unexplained) / n_checked, 2),
                     "expected unseen misprints": round(rate * (len(cells) - n_checked), 1)})
    return pd.DataFrame(rows)


def table_kind(cell):
    name = cell[0]
    if name in TERM_RATE.values():
        return "term and rate"
    for kind_of_debt in ["lands", "lots", "chattel"]:
        if name in [MAIN[(y, kind_of_debt)] for y in [1887, 1880, 1870]]:
            return kind_of_debt + " (main table)"
    if name in CLASSES.values():
        return "chattel classes"
    if name in ACRES.values():
        return "acres"
    if name in LOANS.values():
        return "loans vs deferred"
    return "out-of-state"


def rates_by_table():
    """Misprint rates by kind of table (panel cells only)."""
    by_kind = []
    for kind in sorted({table_kind(c) for c in panel_cells}):
        cells = {c for c in panel_cells if table_kind(c) == kind}
        by_kind.append({"table": kind, "N": len(cells), "checked %": round(100 * len(cells & checked) / len(cells), 1),
                        "misprints found": len(cells & found),
                        "misprint %": round(100 * len(cells & found) / max(len(cells & checked), 1), 2)})
    return pd.DataFrame(by_kind)


# ====================================================================================================
# Step 7. The Report's own footnotes
# ====================================================================================================
#
# The Report footnotes some county rows: records destroyed by fire, figures estimated from another year, single
# large mortgages. The transcription files record each one in a header line such as
#     # Footnote a (Cook, LaSalle; printed "Cook (1875)"): "Records of 1870 destroyed by fire." Figures are for 1875.
# footnotes() turns these lines into one row per county and year. report_text is the footnote as printed (the quoted
# part) and note is what the transcriber added. Only the main tables, the chattel classes and Table XXIII are read;
# the acres, term/rate and comparison files repeat the same footnotes.

FOOTNOTE = re.compile(r"""^# Footnote ([a-z]) \((.*?)\): (["'])(.*?)\3\s*(.*)$""")


def footnotes():
    """One row per footnoted county and year: year, county, table, footnote, report_text, note."""
    rows = []
    for name in list(MAIN.values()) + list(CLASSES.values()) + list(OUTSTATE.values()):
        lines = (TRANS / name).read_text().splitlines()
        table = re.search(r"Table ([IVXL]+)", lines[0]).group(1)
        for line in lines:
            found = FOOTNOTE.match(line)
            if not found:
                continue
            letter, who, _, report_text, note = found.groups()
            for part in who.split(";"):  # "Cook, LaSalle; printed ..." or "Pope 1870; Pulaski 1870, 1880, 1887"
                names = [w.strip() for w in re.sub(r"[\d,\s]+$", "", part.strip()).split(",")]
                years = [int(y) for y in re.findall(r"\b1[89]\d\d\b", part)] or [year_of_file[name]]
                for county in names:
                    if county == "State total":
                        county = "The State"
                    elif county not in COUNTIES:
                        continue  # e.g. 'printed "Cook (1875)"'
                    if year_of_file[name] in years:
                        rows.append({"year": year_of_file[name], "county": county, "table": table,
                                     "footnote": letter, "report_text": report_text,
                                     "note": note.strip().replace("-> 0.", "Entered as 0.")})
    order = {county: i for i, county in enumerate(COUNTIES + ["The State"])}
    rows = pd.DataFrame(rows)  # sorted by year and county; within them, in the order the tables are printed
    return rows.sort_values(["year", "county"], key=lambda c: c.map(order) if c.name == "county" else c,
                            kind="stable").reset_index(drop=True)

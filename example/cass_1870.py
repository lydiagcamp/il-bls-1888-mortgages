"""One misprint, start to finish: Cass County, 1870 (Table XIII, Mortgages on Lands).

Runs the same code as the main steps (code/bls_checks.py) on this one county-year and prints what it does.
Run it from the repository folder:

    python example/cass_1870.py
"""

import csv
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "code"))
import bls_checks as b  # noqa: E402  (reads every transcription and builds every check)

YEAR, COUNTY = 1870, "Cass"
ACRES_FILE = "table13_lands_1870_acres.txt"
TERM_FILE = "table13_lands_1870_term_rate.txt"
LANDS_FILE = "table13_lands_1870.txt"

# 1. Input: the numbers as printed (as typed into data/transcriptions/)
acres = b.printed[(ACRES_FILE, COUNTY, "acres")]
term = b.printed[(TERM_FILE, COUNTY, "term")]
whole = b.printed[(ACRES_FILE, COUNTY, "whole_acres")]
amount = b.printed[(LANDS_FILE, COUNTY, "amount")]
principal = b.printed[(LANDS_FILE, COUNTY, "existing_principal")]
print("1. INPUT (as printed)")
print(f"   acres recorded in 1870 ...... {acres}")
print(f"   average term (years) ........ {term}")
print(f"   whole number of acres ....... {whole}")

# 2. Operation: every check on this county-year
mine = [c for c in b.checks if c["year"] == YEAR and c["county"] == COUNTY]
failed = [c for c in mine if b.passes(c) is False]
print(f"\n2. CHECKS: {len(mine)} checks use Cass 1870 numbers; {len(failed)} fails")
for c in failed:
    gap, tolerance = b.evaluate(c)
    print(f"   FAILS: {c['name']}")
    print(f"          {acres} x {term} = {float(acres) * float(term):,.1f}, but the Report prints {int(whole):,}")
    print(f"          off by {gap:.1f} acres (rounding alone allows {tolerance:.1f})")

# The term is not the problem: its own check (term = principal / amount) passes
term_check = next(c for c in mine if c["name"] == "lands: term = principal / amount")
print(f"   passes: {term_check['name']}: {int(principal):,} / {int(amount):,} = "
      f"{float(principal) / float(amount):.3f}  (printed {term})")

# 3. Search for a plausible misprint in the cells of the failing check
print("\n3. SEARCH: try every one-digit change, swap, etc. in acres, term and whole acres;")
print("   keep a change only if it fixes the failing check and breaks nothing else")
for step in b.propose(YEAR, COUNTY):
    print(f"   proposal: whole acres {int(step['printed']):,} -> {int(step['proposed']):,} ({step['how']})")
    print(f"   support: {step['support']} check(s); State column total: {step['column']}")
    print(f"   status: {step['status']}  (auto-correction needs at least 2 independent sources)")

gap = b.column_gap[(ACRES_FILE, "whole_acres")]
print(f"   note: the county column adds up to the printed State total {'exactly' if gap == 0 else f'with a gap of {gap}'},")
print("         so the State total was added up from the wrong 21,853 and argues for keeping it")

# 4. Decision (by hand) and output
with open(REPO / "data/filled_by_hand/decisions.csv") as f:
    row = next(r for r in csv.DictReader(f)
               if r["year"] == str(YEAR) and r["county"] == COUNTY and r["variable"] == "lands_extrap_acres")
with open(REPO / "data/generated/il_bls_values.csv") as f:
    final = next(r for r in csv.DictReader(f) if r["county"] == COUNTY and r["year"] == str(YEAR))
print("\n4. DECISION AND OUTPUT")
print(f"   GPT-5.2 recommended: {row['gpt_recommendation']} to {row['gpt_value']}")
print(f"   author's decision:   {row['decision']}")
print(f"   final value in data/generated/il_bls_values.csv: lands_extrap_acres = {int(final['lands_extrap_acres']):,}")

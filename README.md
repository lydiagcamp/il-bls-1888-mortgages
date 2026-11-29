# Illinois mortgage statistics, 1870–1887: transcription and misprint checks

The Illinois Bureau of Labor Statistics, *Fifth Biennial Report* (1888), prints county tables of the real estate and
chattel mortgages recorded in 1870, 1880 and 1887, for all 102 Illinois counties. These tables were transcribed
exactly as printed (`transcriptions/`). The Report prints many of its numbers more than once and in ways that must
agree: rows that add up, counts × average terms, averages computed from totals, comparison tables, State totals.
This folder uses those checks to find misprints. Clear-cut ones are corrected automatically, and the rest were
decided by a person, against the scan, with an LLM's recommendation. Every final value can be rebuilt from the
transcriptions and the decisions in `filled_by_hand/decisions.csv`.

The rules for every decision are in [`DECISION_RULES.md`](DECISION_RULES.md).

## Authorship and use of AI

- **Design.** The author designed the research, the checks and the decision rules.
- **Transcriptions.** The tables were transcribed with an LLM (Claude Opus 5.5, Anthropic), which read the figures from
  high-resolution page images. The author checked a random sample of 100 cells against the scan (step 1).
- **Code.** Most of the code was written with Claude Code (Claude Opus 5.5, Anthropic), following the author's
  instructions. The author reviewed the code and its output.
- **Decisions.** Everything a person filled in is the author's. This includes every `decision` and `value` in
  `filled_by_hand/decisions.csv`, made against the scan, and every reading in `filled_by_hand/spot_check_sample.csv`.
- **GPT.** GPT-5.2 (OpenAI) only made recommendations. Its answers are kept in separate columns, and the final call
  on each case was the author's.

## The steps

| Step | File | What it does | Writes |
|---|---|---|---|
| 1 | `1_spot_check.ipynb` | Draws 100 random panel cells to read against the scan | `filled_by_hand/spot_check_sample.csv` |
| 2 | `2_find_errors.ipynb` | Runs every check, finds the candidate errors, corrects the clear-cut ones and lists the rest for review | `filled_by_hand/decisions.csv` |
| 3 | `3_gpt_recommend.py` | Asks GPT-5.2 for a recommendation (keep or correct, and to what) on each review case | `generated/gpt_recommendations.csv`, and the GPT columns of `decisions.csv` |
| 4 | `4_build_values.ipynb` | Builds the final values from the printed numbers and the decisions, and lists the Report's footnotes | `generated/il_bls_values.csv`, `generated/footnotes.csv` |

`bls_checks.py` holds the machinery every step uses: reading the files, the checks, the misprint search and the
proposed decisions. Each part is explained in comments there.

## The files

- `transcriptions/`: one file per printed table, typed in exactly as printed. The first lines give the Report's
  page; lines starting with `#` are reading notes, footnotes and checks.
- `report/illinoisbls.pdf`: the scan of the Report (HathiTrust, digitized by Google, public domain:
  <https://hdl.handle.net/2027/mdp.39015005666956>).
- `filled_by_hand/`: what a person filled in. No step overwrites it.
  - `decisions.csv`: for each review case, `decision` (`correct` or `keep`) and `value` (blank = the proposed
    value). The evidence, the PDF page and GPT's recommendation are in the other columns. This is the only file of
    decisions: no final value differs from the printed one unless an `auto` case or a `correct` row here changes it.
  - `spot_check_sample.csv`: for each sampled cell, `your_reading` (`TRUE`/`FALSE`, or what the scan shows) and
    `comment`. `printed_row` is the row label to read on the page.
  - `counties.csv`: the 102 counties, in the Report's order.
  - `s_county_relabel.csv`: the S-county label shift in Tables IX and XV (rule R7).
- `generated/`: what the code writes. It can be rebuilt by running the steps again.
  - `il_bls_values.csv`: the final values, one row per county and year.
  - `footnotes.csv`: the Report's own footnotes (fires, estimated counties, single large mortgages), one row per
    county, year and table.
  - `gpt_recommendations.csv`: GPT's answer and reason for each review case.

## Results (November 29, 2026)

- **Spot check.** All 100 randomly sampled panel cells match the scan. For Saline 1870 (Table XV), the value is
  printed on the row labeled "St. Clair" (the S-county label shift, rule R7), which the build corrects.
- **Checked cells.** 8,903 of the 9,722 panel cells (91.6%) are covered by at least one check.
- **Candidate errors.** There are 91 candidate errors, which is 1.02% of the checked cells.
- **Corrected automatically (35).**
  - 29 are a single wrong digit or two swapped digits, with at least two independent sources agreeing on the fix.
  - 6 are a term or rate that does not fit its own row while every input passes its other checks.
- **Reviewed by hand (56).**
  - 31 were corrected and 25 kept as printed.
  - The decision followed GPT's recommendation for 37 of the 56 (66%).
- **Comparison with an earlier version corrected by hand.** 9,766 of 9,792 panel cells are identical (99.73%).
  Both correct the same 43 cells, always to the same value; 22 cells are corrected only here and 4 only by hand.

## How to run

You need Python 3 with `pandas`, `requests` and `jupyter` (`pip install -r requirements.txt`). Run the steps from
this folder:

```
jupyter nbconvert --to notebook --execute --inplace 1_spot_check.ipynb
jupyter nbconvert --to notebook --execute --inplace 2_find_errors.ipynb
python 3_gpt_recommend.py
jupyter nbconvert --to notebook --execute --inplace 4_build_values.ipynb
```

Every step can be rerun safely:

- The files in `filled_by_hand/` are never overwritten.
- Step 3 sends GPT only the cases it has not answered yet. A model's answers can change from one request to the
  next, so the saved answers are the record. With every case answered, step 3 makes no requests, and only then
  does it run without an `OPENROUTER_API_KEY`.

This folder is part of a larger research project, where the transcriptions and the scan sit in the project's data
folder and `code/00_run_all.R` runs step 4 before building the rest of the data. After changing `decisions.csv`
there, rerun `code/00_run_all.R`.

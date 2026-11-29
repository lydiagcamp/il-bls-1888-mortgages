# Decision rules for the IL BLS transcription

The transcription files in `transcriptions/` hold the numbers exactly as printed in the
*Fifth Biennial Report* (1888). The numbered steps in this folder (see `README.md`) apply the
rules below to the printed numbers, correct the clear-cut misprints, show which cases need a person and build the
final values. Every other departure from the printed value is a row marked `correct` in
`filled_by_hand/decisions.csv`.

## The checks

A value is checked by every identity the Report allows:

- **row identities:** principal + interest = total; chattel classes sum to the class total; loans + deferred
  payments = principal + interest;
- **No. × term:** mortgages in force ≈ mortgages recorded × average term (÷ 12 for chattels, in months); whole
  number of acres = acres × term; out-of-state in-force figures = recorded × term;
- **term and rate:** term = principal in force / amount recorded; rate = interest / principal (× 2 for lands and
  lots, × 12 / term for chattels, as the Report computes them);
- **comparison tables XIX–XXI:** the counts and amounts repeated there for 1870, 1880 and 1887;
- **State column:** the county column summed against the State row. This is supporting evidence only.

## The rules

| # | Rule | Examples |
|---|---|---|
| **R1** | **Keep the printed value by default.** Change a number only when there is evidence for it. An outlier is flagged, not changed. | Jackson 1870 lands amount (outlier, flagged) |
| **R2** | **Correct only when independent checks pin down the value.** Two checks that share a source count as one: the comparison tables XIX–XXI and the State totals come from the same worksheet (Carroll 1870), so a fix supported by both has one source. | Jersey 1887 principal 949,758 → 949,785 |
| **R3** | **A correction has to be a plausible misprint:** one digit changed (most often 3↔8, then 2↔3 and 7/8/9) or two neighboring digits swapped. A larger change (a digit added or dropped, the same digit changed throughout) goes to review even when the checks support it. | Kendall 890 → 390; Iroquois 210,492 → 210,942 |
| **R4** | **When a term or rate does not fit its row, find which number is wrong.** (a) If an input (principal, interest, amount) is the misprint, correct the input and keep the printed term or rate. (b) If the inputs pass every other check, the term or rate is the misprint: use the value implied by its row. (c) Keep the printed value if another check supports it (e.g. No. × term fits the printed term, not the implied one), if the implied value lies outside the range printed for other counties, or if the gap is rounding-sized (under 0.5% of the value, or under twice the rounding tolerance). | (a) Woodford, Ogle, Jackson 1887; (b) Knox 1880, Brown 1870; (c) Bond, Cass 1880 (supported), Henderson 1887 (implausible), LaSalle 1880 (rounding) |
| **R5** | **When the checks disagree, keep the printed value and flag it.** | Massac, Rock Island, Sangamon 1870; Saline 1870 lots term; LaSalle 1870 (figures for 1875) |
| **R6** | **Footnoted cases are never changed.** They are listed in `generated/footnotes.csv`. Leave blank (NA) what the Report does not actually measure. | Fires, estimated counties, single large mortgages (Massac, Jersey 1870) |
| **R7** | **Fix a systematic error as one mapping, not cell by cell.** | The S-county label shift in Tables IX and XV (`filled_by_hand/s_county_relabel.csv`) |
| **R8** | **An illegible digit is entered as the reading the checks support, and flagged.** A cell outside the panel may be left blank instead. | Hamilton, Union, Kane 1870; Table XV totals cut off at the page edge (blank) |

## Tolerances used by the checks

- **Sums** are exact (a gap of up to 0.5).
- **No. × term** allows 0.5 plus 1 unit of the term's last printed digit times the count. Chattel counts get an
  extra 1 + 2%, since the Report's own chattel counts are often 1–2 off.
- **Term and rate** allow 1.5 units of the last printed digit, plus the rounding of the two inputs.

## Workflow

1. Transcribe the table exactly as printed.
2. Spot-check a random sample of panel cells against the scan (`1_spot_check.ipynb`).
3. Run `2_find_errors.ipynb`. It lists every county-year with a failing check and proposes a decision
   under R2–R4. Fixes that are clear-cut (support from two independent sources, a one-digit or swapped change, no
   equally good alternative) are marked `auto`. Everything else is marked `review` and written to
   `filled_by_hand/decisions.csv`.
4. Run `3_gpt_recommend.py` for GPT's recommendation on each `review` case, then decide each one
   against the scan in `decisions.csv`.
5. Run `4_build_values.ipynb`, which builds the final values from the printed numbers and `decisions.csv`. In the
   debt_mobilization project, `code/00_run_all.R` runs it and then the rest of the paper.

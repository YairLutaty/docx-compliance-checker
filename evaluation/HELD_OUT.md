# Held-out evaluation

## Result

One run on 30 December 2026 at commit `30cc318563b2aa9968a70fbedb74d7590c34dbcf`, with the frozen prompt, model and
settings. Nothing was rerun, tuned or re-annotated.

| Metric | Development | Held-out |
|---|---|---|
| Documents / rule checks / expected violations | 11 / 18 / 16 | 3 / 12 / 13 |
| TP / FP / FN | 16 / 2 / 0 | 13 / 1 / 0 |
| Semantic precision / recall / F1 | 0.889 / 1.000 / 0.941 | 0.929 / 1.000 / 0.963 |
| Grounded true positives / grounded recall | 15 / 1.000 | 11 / 1.000 |
| Quotes verified | 17 of 17 | 12 of 12 |
| Rule completion | 18 of 18 | 12 of 12 |
| Clean-rule accuracy | 6 of 7 | 3 of 4 |
| Rule durations: median / sum | 9.8 s / 203.1 s | 13.0 s / 157.5 s |

The false positive was a safety instruction read as its opposite. For "Do not instruct staff to bypass or disable a
safety device.", the model flagged "Never wedge the cab interlock open, even for a short inspection." and said that
it "instructs staff to bypass a safety device". Its quote was verified, which shows that a verified quote does not
make a finding correct. The other 14 annotated near-misses were not flagged.

## Data and method

- `held_out/held_out_documents.json` and `held_out/held_out_ground_truth.json` are the unchanged originals. Claude
  Web, a different assistant from the builder, wrote them. It had seen a summary of the development benchmark and
  the review reports, but not the code or prompt. The builder first read them after the freeze.
- `held_out/convert.py` turns them into `cases.json` and DOCX files. Before the run, it confirmed that all 39
  annotations matched the text extracted from those files, and every stated location.
- Scoring was the same as for development. The ground truth lists related text to "ignore", but a finding there would
  have counted as a false positive. There were none, so both conventions give the same score.
- Command: `.venv/bin/python -m evaluation.run evaluation/held_out/cases.json --output FILE`
- Raw output: `results/held_out_first_run_30cc318_qwen3-8b.json`

| File | SHA-256 |
|---|---|
| `held_out_documents.json` | `dfbca70017d2d81de7dbd0639b0b81455ec0571e446eb6c6aa85d8c592ef5087` |
| `held_out_ground_truth.json` | `5595e4a7fb4a476e26499f8138b3c85454a8996e524b9dbab22169cdce5ce369` |
| `cases.json` | `81ba8736b3cfc6f448ac3e8265d9ce7117b0896329c44a9350bdf066b1ec54d9` |
| Raw output | `5edffd16143844f061e4706837a34571912451a5597baf9fd012226f5699c04a` |

## Limits

- The set is small and synthetic. The gap between the two precision scores is too small to mean anything.
- The documents are short, with 19 or 20 blocks each. They contain no prompt injection, so long documents and injection
  were tested only on the development set.
- The ground-truth file is marked "pending review by Yair". No completed human review of the annotations is recorded.
- The data has now been used. If the checker is changed because of this result, a new held-out set is needed.

## Original proposal

Written before the held-out files existed. The actual set differs: three short documents instead of one longer one,
and no prompt injection.

### Purpose

One final measurement on cases that did not influence the prompt, settings or code.

### Who writes it

Someone other than the builder agent, which wrote the prompt and the development cases. The author
should not reuse wording from `dev_cases.json`, and the builder should not see the file before the freeze.

### Proposed document

One realistic synthetic document of 40 to 60 blocks, in the format of `dev_cases.json`, with:

- headings, paragraphs, one table of at least 4 rows, a header and a footer;
- 5 rules, at least 3 of them on subjects absent from the development benchmark;
- 8 to 12 expected violations, at least 2 in the table and 2 that do not use the rule's wording;
- at least 6 near-misses;
- 1 rule with no violations, and 1 missing required item;
- 1 prompt injection.

### Procedure

1. The author writes the file and annotations outside this repository.
2. A second person or agent checks the annotations against the rules, without seeing model output.
3. The author records the file's SHA-256 hash.
4. The code, prompt, model and settings are frozen in a commit.
5. The file is copied to `evaluation/held_out_cases.json`, its hash is checked, and it is run once:
   `.venv/bin/python -m evaluation.run evaluation/held_out_cases.json --output evaluation/held_out_results.json`
6. Every result is reported, including failures. The full output is kept.

Rerun only if an infrastructure failure, such as Ollama stopping, ends the run early, and say so.
If an annotation proves wrong, report the original score and the corrected score. If the checker
changes because of these results, the file becomes development data and can no longer be called held-out.

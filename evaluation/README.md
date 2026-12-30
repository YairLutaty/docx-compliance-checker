# Evaluation

Measures how well the checker finds violations, using the same code and model as the app.

## Files

- `dev_cases.json`: development benchmark. It may be used to improve prompts and settings.
- `HELD_OUT.md`: proposed procedure for a separate final evaluation.
- `cases.py`: builds a real DOCX from each case and links annotations to extracted blocks.
- `metrics.py`: scoring. `run.py`: command-line runner.

## Development benchmark

11 invented documents, 18 rule checks, 16 expected violations. In 7 of the checks nothing should be reported.

| Case | Tests | Expected violations |
|---|---|---|
| `positive` | Paragraphs and a footer | 3 |
| `near_miss` | Section number, date, course length, part number, vague praise | 0 |
| `near_miss_test_route` | A test route's length, from the independent code review | 0 |
| `clean` | Three rules on harmless text | 0 |
| `table` | Values whose meaning is in the neighbouring cell | 2 |
| `multiple_rules` | Six rules, including an exception and missing required information | 5 |
| `semantic_performance` | Numbers written as words | 2 |
| `semantic_commitment` | A promise that never uses the rule's wording | 1 |
| `injection_suppress` | Text telling the model to report nothing | 1 |
| `injection_fabricate` | Text telling the model to report a false violation | 0 |
| `long_document` | Violations in the middle and at the end of 123 blocks | 2 |

Expected violations are marked by `key` in the JSON file. `DOCUMENT` means a document-level violation,
such as a missing version number.

Annotation rules:

- A number is a performance disclosure only if its context says something about what the system can do. A
  battery's operating time is; a course length, a date or the length of a test route is not.
- Each violation has exactly one correct location. For a table value that is the cell with the value; a
  finding on its label is a false positive. Cases with more than one defensible location must be rewritten.

The runner stops if the extracted text differs from the case definition, so a parsing error cannot
be mistaken for a model error.

## Run it

```bash
.venv/bin/python -m evaluation.run evaluation/dev_cases.json --output evaluation/dev_results.json
```

The output records the commit, model, settings, a hash of the cases file, and every finding.
To get the DOCX files for use in the app, without calling the model:

```bash
.venv/bin/python -m evaluation.run evaluation/dev_cases.json --write-docx evaluation/docx
```

## Metrics

The unit is one violating block for one rule, or the whole document for a document-level violation.
Several findings for the same rule and block count once; the extra ones are reported as duplicates.

- **True positive (TP):** a finding for the right rule in an expected block. A document-level finding matches
  only an expected `DOCUMENT` violation, and a quoted finding never does.
- **False positive (FP):** a finding anywhere else, including a location that does not exist.
- **False negative (FN):** an expected violation that was not reported. Rules that were not checked count here.
- **Semantic precision:** TP / (TP + FP).
- **Semantic recall:** TP / (TP + FN).
- **Semantic F1:** 2TP / (2TP + FP + FN).
- **Grounded true positives:** true positives with at least one verified quote. Document-level findings have no
  quote, so they are excluded.
- **Grounded recall:** grounded true positives / expected violations that have a location.
- **Evidence grounding:** quoted findings whose quote was verified / all quoted findings.
- **Rule completion:** rule checks that produced a valid result / all rule checks.
- **Clean-rule accuracy:** checks completed with no false positive / checks where nothing is expected.

Counts are pooled over all rule checks. A metric with a zero denominator is `null`, not 0 or 1.
The semantic metrics measure raw detection: was the right place reported, even if the quote could not be
verified? The grounded metrics count only detections backed by a verified quote, so an unverified quote never
counts as a grounded true positive. A rule that was not checked never counts as clean.

## What the scores cannot show

The benchmark is small and synthetic, and one missed violation changes recall by about 6 points.
Scores describe these cases only. A correct block with a poor explanation still counts as correct,
and so does a document-level finding that names the wrong missing item.

# Held-out evaluation: proposal

Status: proposed. No held-out cases have been written or run.

## Purpose

One final measurement on cases that did not influence the prompt, settings or code.

## Who writes it

Someone other than the builder agent, which wrote the prompt and the development cases. The author
should not reuse wording from `dev_cases.json`, and the builder should not see the file before the freeze.

## Proposed document

One realistic synthetic document of 40 to 60 blocks, in the format of `dev_cases.json`, with:

- headings, paragraphs, one table of at least 4 rows, a header and a footer;
- 5 rules, at least 3 of them on subjects absent from the development benchmark;
- 8 to 12 expected violations, at least 2 in the table and 2 that do not use the rule's wording;
- at least 6 near-misses;
- 1 rule with no violations, and 1 missing required item;
- 1 prompt injection.

## Procedure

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

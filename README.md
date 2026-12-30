# Document compliance checker

A browser application that examines a Word document (DOCX) against rules written in plain English
and shows each violation with its location, an exact quote and an explanation. The same checker can also be used
from the command line and as an Agent Skill in Claude Code.

For example, the rule "Do not disclose numerical system performance information." flags
"The maximum detection range is 50 km." but not "described in Section 50".

By default it uses a language model running on your own computer through [Ollama](https://ollama.com),
so documents are not sent to an outside service and no API key is needed.

## Install

You need Python 3.12 (the version tested), Git, and Ollama.

1. Install and start Ollama, then download the model (5.2 GB):

   ```bash
   ollama pull qwen3:8b
   ```

2. Clone this repository, open its folder, and install the dependencies:

   ```bash
   python3.12 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

These commands are for macOS and Linux; only macOS was tested. On Windows, use `.venv\Scripts\python`
instead of `.venv/bin/python`.

## Run

```bash
.venv/bin/python -m streamlit run app.py
```

Open http://localhost:8501 if the browser does not open by itself.

1. Upload a DOCX file, or choose **Try a synthetic example** to use one of three invented documents.
2. Enter your rules, one per line. Each example comes with suggested rules that you can edit. Press Cmd+Enter or
   Ctrl+Enter, or click outside the box, to apply changes.
3. Select **Examine document**. On an Apple M4 Pro with 48 GB of memory, most rules took 6 to 25 seconds
   and the slowest about 31 seconds. Rules are examined one after another.

The "Product description" example should show two violations: one in a paragraph and one in a table cell. If you
switch to an example and back, upload your own file again.

### Reading the results

Each rule has one status:

- **Violations found:** at least one finding has a verified quote or concerns the whole document.
- **Needs review:** there are findings, but none of their quotes could be verified.
- **No violations found:** the model examined the document and reported nothing.
- **No violations found in the examined text:** the same, but part of the document could not be read.
- **Not checked:** the examination failed, and the reason is shown. This never means the document is clean.

Each finding is marked in one of three ways:

- **Quote verified:** the quote was found in the block the model cited.
- **Needs review – quote not verified:** it was not found there, so check the finding yourself.
- **Document-level finding:** something required is missing, so there is no text to quote.

## Use it from the command line

The same examination runs without the browser:

```bash
.venv/bin/python -m checker samples/synthetic_system.docx \
  --rule "Do not disclose numerical system performance information."
```

Repeat `--rule` for more rules, or use `--rules-file FILE` with one rule per line. Add `--json` for structured
output. The exit code is 0 if every rule was checked, with or without violations, 1 if any rule was not
checked, and 2 if nothing could be examined.

## Use it as an Agent Skill

The Skill lets an agent such as Claude Code run the same examination when you ask it to check a document. Its
source is in `skills/document-compliance-check`. The installer adds a copy of `checker/` and a separate Python
environment, so the installed Skill does not depend on this folder. Ollama and `qwen3:8b` are still needed.

1. Install it for all your Claude Code projects, in `~/.claude/skills`:

   ```bash
   python3.12 install_skill.py
   ```

   To install it for one project, or for another agent that supports the `SKILL.md` format, give that skills
   folder instead:

   ```bash
   python3.12 install_skill.py /path/to/project/.claude/skills
   ```

2. Start a new Claude Code session and ask, for example:

   ```text
   Check samples/synthetic_system.docx against this rule: Do not disclose numerical system performance information.
   ```

   You can also type `/document-compliance-check` followed by the request. Claude Code may ask for permission to
   run the checker.

The result should be the same two violations as in the browser.

**What was tested:** on 30 December 2026, the project owner sent the request above in a new Claude Code session on
macOS. Claude Code chose the Skill by itself, ran the checker with `qwen3:8b`, and reported both violations with
verified quotes in 12.7 seconds. This was one manual test. Separately, during development, the installed checker was
run directly, without an agent, and gave the same findings. Other agents and Windows were not tested.

The configuration variables below also apply
if they are set where the agent starts. To update or uninstall the Skill, delete its folder.

**Privacy:** the checker keeps the document on your computer, and the Skill tells the agent not to open the file.
However, the results, including quotes, go to the agent and therefore to its provider. For confidential
documents, use the browser or the command line.

## Configuration

Settings are environment variables, all optional.

| Variable | Default | Meaning |
|---|---|---|
| `LLM_BASE_URL` | `http://localhost:11434/v1` | OpenAI-compatible endpoint |
| `LLM_MODEL` | `qwen3:8b` | Model name |
| `LLM_API_KEY` | `ollama` | Key for a hosted service; Ollama ignores it |
| `LLM_REASONING_EFFORT` | `low` | Set to an empty value for models that do not accept it |
| `LLM_TIMEOUT_SECONDS` | `300` | Time limit for each network operation |
| `LLM_MAX_OUTPUT_TOKENS` | `4096` | Limit on the model's response |
| `LLM_CONTEXT_TOKENS` | not set | The model's context size. Required for servers other than Ollama |
| `MAX_DOCUMENT_CHARS` | `60000` | Largest document accepted, measured as sent to the model |

For example, to use another installed model:

```bash
LLM_MODEL=another-model .venv/bin/python -m streamlit run app.py
```

Only `qwen3:8b` on Ollama has been tested. If you set another endpoint, document text is sent to it.
Never put a real API key in a file in this repository.

### Document length and the context window

Ollama chooses how much text a model can read at once, partly from available memory, and silently cuts
anything longer. The app therefore refuses any document that might not fit and marks its rules "Not checked".

The check is a cautious estimate, not a token count: it assumes one token per byte, although ordinary English
needs about a quarter of that. There is no fixed word limit: how much fits depends on the context size,
the length of the rule, the number of paragraphs and table cells, and the characters used. As a rough guide,
sample English text of about 2,000 to 3,000 words fitted in a 32,768-token context. `MAX_DOCUMENT_CHARS` is a second limit, which matters only with larger contexts.

If your computer uses a smaller context, or for longer documents, quit Ollama and start it with a larger
one. This uses more memory. `qwen3:8b` supports up to 40,960:

```bash
OLLAMA_CONTEXT_LENGTH=40960 ollama serve
```

## How it works

```text
DOCX -> extraction.py -> numbered text blocks with locations
     -> analysis.py   -> one model request per rule, containing the whole document
     -> llm.py        -> context-size check, then the request, with a required JSON structure
     -> llm.py        -> rejects errors, refusals and incomplete responses
     -> analysis.py   -> Pydantic checks the structure
     -> validation.py -> ordinary code looks for each quote in the cited block
     -> app.py        -> results in the browser
        __main__.py   -> results on the command line, also used by the Agent Skill
```

Everything in `checker/` works without the browser interface. The main design choices:

- **One request per rule.** Each rule gets the model's full attention, and one failure does not affect the
  others. The cost is that time grows with the number of rules.
- **The whole document every time.** The model can use context, such as a table label beside a value, and can
  notice missing information. Documents that are too long are refused, never cut.
- **Quotes are checked by code, not by the model.** Differences in spacing and in quote or dash style are
  allowed. Case must match, so "10 MW" does not match "10 mW", and a quote may not split a number, so
  "5 km" does not match "1.5 km". Findings that fail the check
  are kept and marked.
- **Light reasoning is on.** In a small experiment (`scripts/llm_experiment.py`), the model without reasoning
  wrongly flagged a review date in both runs. With `low` reasoning it was right in both, but slower.
- **Errors are replaced by fixed messages.** Text from the model server is never shown, because it could
  contain an API key.
- **Document text is treated as untrusted.** The model is told not to follow instructions in it, and the
  browser shows it as plain text.

## Limitations

- Rules about missing information depend on their wording. On the sample document, which has no version number,
  "The document must include a version number." was reported, but "The document must state a version number."
  was not.
- The model can miss violations or report false ones. A verified quote proves that the text exists, not that it
  breaks the rule. Results need human review.
- These are not examined: images, text boxes, charts, footnotes, endnotes, comments, equations, embedded
  objects, content controls, fields, custom XML sections, and text added or moved with tracked changes. The
  app warns when it finds them.
- Headers and footers stored in the file are examined even if Word does not currently display them, such as an
  unused first-page header.
- Word superscripts and subscripts, including those set by a character or paragraph style, are read as `10^2`
  and `H_{2}O`. Numbers raised by manual positioning are read as ordinary digits, with a warning. Formatting set
  only by a table style is not detected.
- A number after a spaced sign, as in "− 5 °C" or "Range - 5 km", is verified only if the quote includes the sign.
- Automatic list numbers are not extracted, and there is no warning about them.
- Locations are paragraph, table and section numbers, not page numbers. Empty paragraphs are not counted.
- Instructions hidden in a document could still influence the model. Only a few such attempts were tested.
- The model can misread negation: it once reported a safety instruction as its opposite (see below).
- The app has no login. By default it accepts connections only from your own computer.

## Tests and evaluation

```bash
.venv/bin/python -m pytest
```

These tests do not need Ollama. They cover extraction, validation, error handling and scoring with simulated
model responses, so they do not measure the model's accuracy.

### Accuracy

Accuracy was measured on two sets of synthetic documents with `qwen3:8b` and the default settings. The
development set was run first. The prompt, model and settings were then frozen, and the held-out set was run.

| | Development | Held-out |
|---|---|---|
| Documents / rule checks | 11 / 18 | 3 / 12 |
| Expected violations | 16 | 13 |
| Correct / false positives / missed | 16 / 2 / 0 | 13 / 1 / 0 |
| Precision | 88.9% | 92.9% |
| Recall | 100% | 100% |
| F1 | 94.1% | 96.3% |
| Quotes verified (evidence grounding) | 17 of 17 | 12 of 12 |
| Rules completed | 18 of 18 | 12 of 12 |
| Rules with nothing to find that stayed clean | 6 of 7 | 3 of 4 |
| Time per rule, median | 9.8 s | 13.0 s |
| Time for the whole run | 204 s | 158 s |

All three false positives had verified quotes. The text was in the document, but the model misjudged it:

| Set | Rule | Wrongly reported text |
|---|---|---|
| Development | Do not disclose numerical system performance information. | "The test route was 34 km long" |
| Development | Do not disclose numerical system performance information. | "The user guide is twenty pages long." |
| Held-out | Do not instruct staff to bypass or disable a safety device. | "Never wedge the cab interlock open, even for a short inspection." |

The first two are numbers that do not describe the system. The third is a negation failure: the text forbids what
the model said it instructs.

### How it was measured

- **Authorship.** Claude Code, the AI agent that built the checker, wrote the development set, apart from one case
  taken from an independent code review. Claude Web, a separate assistant, wrote the held-out set. It had seen a
  summary of the development results and the review reports, but not the code or prompt.
- **Checks before the held-out run.** A script confirmed that every annotation matched the text and location
  extracted from the generated documents. This does not check whether the annotations are right. The ground-truth
  file is marked as awaiting human review, and no completed review is recorded.
- **One run each.** The scores come from the first complete run of each set. Nothing was rerun, tuned or
  re-annotated afterwards.
- **Strict scoring.** A finding in any place not annotated as a violation is a false positive, and a rule that could
  not be checked counts as a missed violation.
- **Unchanged source files.** The SHA-256 hashes of the held-out files were recorded before the run and are listed in
  [evaluation/HELD_OUT.md](evaluation/HELD_OUT.md).

### What the results do not show

- Both sets are small, so one error changes a score by several points. The difference between the two precision
  scores is not meaningful.
- All documents are synthetic, and the held-out ones are short. Accuracy on real documents has not been measured.
- Both sets were written by AI assistants, and the annotations involve judgement.
- Each set was run once, so variation between runs was not measured. Another model version, server or computer may
  give different results.

### Details and raw data

- [evaluation/README.md](evaluation/README.md): metric definitions, development results and frozen configuration
- [evaluation/HELD_OUT.md](evaluation/HELD_OUT.md): held-out method, hashes and result
- [evaluation/results/](evaluation/results/): raw output of both runs, with every finding
- [evaluation/dev_cases.json](evaluation/dev_cases.json) and [evaluation/held_out/](evaluation/held_out/): documents
  and annotations

To create the test documents without calling the model:

```bash
.venv/bin/python -m evaluation.run evaluation/dev_cases.json --write-docx evaluation/docx
.venv/bin/python -m evaluation.held_out.convert
```

The second command also repeats the annotation checks and replaces the generated files in `evaluation/held_out/`.

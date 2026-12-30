"""Run the real engine and LLM on a DOCX, without the UI: check_sample.py FILE RULE [RULE ...]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from checker.analysis import examine
from checker.extraction import extract_docx
from checker.llm import LLMClient, Settings

settings = Settings.from_env()
document = extract_docx(Path(sys.argv[1]).read_bytes())
for block in document.blocks:
    print(block.id, "|", block.location, "|", block.text)
print("warnings:", document.warnings)
for result in examine(document.blocks, sys.argv[2:], LLMClient(settings), settings.max_document_chars):
    print(f"\n{result.rule}\n=> {result.status.value} ({result.seconds:.1f}s, {settings.model}) {result.error}")
    for f in result.findings:
        print(f"   [{f.evidence.value}] {f.location} | {f.quote!r} | {f.explanation}")

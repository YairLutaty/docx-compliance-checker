"""Install the Agent Skill with its own copy of the checker and its own Python environment.

    python3.12 install_skill.py                              for Claude Code, in ~/.claude/skills
    python3.12 install_skill.py /path/to/project/.claude/skills   for one project, or another agent's folder
"""
import argparse
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILL = ROOT / "skills" / "document-compliance-check"


def install(skills_folder: Path) -> Path:
    target = skills_folder.expanduser().resolve() / SKILL.name
    if target.exists():
        sys.exit(f"{target} already exists. Remove that folder first to reinstall.")
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(SKILL, target, ignore=ignore)
    shutil.copytree(ROOT / "checker", target / "checker", ignore=ignore)
    venv.create(target / ".venv", with_pip=True)
    python = target / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    subprocess.run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                    "-r", target / "checker" / "requirements.txt"], check=True)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("skills_folder", type=Path, nargs="?", default=Path("~/.claude/skills"))
    print(f"Installed: {install(parser.parse_args().skills_folder)}")

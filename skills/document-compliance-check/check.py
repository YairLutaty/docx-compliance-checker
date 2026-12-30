"""Entry point of the installed skill. The checker package is copied beside this file by install_skill.py."""
import sys

from checker.__main__ import main

if __name__ == "__main__":
    sys.exit(main())

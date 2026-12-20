"""Allows `python -m repo_scout`."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())

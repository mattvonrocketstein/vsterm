"""Enable `python -m vsterm` as an alias for the `vsterm` console script."""
import sys

from vsterm.cli import main

if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Generate a slow-control register config (conf.yaml) from register names.

Example:
    slowcontrol_cli.py -r '*pusm_state' --econd
"""

import sys
from pathlib import Path

# Make the slowcontrol_config package importable no matter where this is run from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from slowcontrol_config.cli import main  # noqa: E402

if __name__ == "__main__":
    main()

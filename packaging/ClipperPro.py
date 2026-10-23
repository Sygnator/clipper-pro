"""Entry script for the frozen build; scripts/build_windows.py compiles it with Nuitka."""

import sys

from clipper.main import main

sys.exit(main())

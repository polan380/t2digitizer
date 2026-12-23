"""Windows drag-and-drop entry. The console-free build also accepts --cli."""

import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

if __name__ == "__main__":
    if sys.argv[1:2] == ["--cli"]:
        from t2digitizer.cli import main

        raise SystemExit(main(sys.argv[2:]))
    from t2digitizer.gui import launch

    launch(sys.argv[1:])

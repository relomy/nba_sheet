from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
SRC_PATH = REPO_ROOT / "src"
if SRC_PATH.is_dir():
    src_str = str(SRC_PATH)
    if src_str not in sys.path:
        sys.path.insert(0, src_str)


def _run() -> None:
    from nba_sheet.cli.snapshot_upload import run_cli

    run_cli()


if __name__ == "__main__":
    _run()

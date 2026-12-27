"""Sandbox entrypoint: copy the bind receipt to /output/PREDICTED.json.

The live bot (bot.py) runs outside the sandbox on the entrant's machine;
the grading sandbox has no network and no secrets, so this program only
hands make.fun the PREDICTED.json that binds the entry to its
predicted.gg agent.
"""

import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    source_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(source_dir / "PREDICTED.json", output_dir / "PREDICTED.json")
    except OSError as exc:
        print(f"cannot copy PREDICTED.json: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

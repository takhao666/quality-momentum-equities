"""Sandbox entrypoint (program/v1, Python 3.13, stdlib only).

Copies PREDICTED.json from the repository root (/bot) to /output/PREDICTED.json.
Live trading runs on the entrant's own infrastructure via python/bot.py;
this sandbox runs with no network and env_secrets: false.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        doc = json.loads((bot_dir / "PREDICTED.json").read_text(encoding="utf-8"))
        if not doc.get("handle") or not doc.get("receipt", {}).get("signature"):
            print("PREDICTED.json missing handle or receipt signature", file=sys.stderr)
            return 1
        shutil.copyfile(bot_dir / "PREDICTED.json", output_dir / "PREDICTED.json")
    except OSError as exc:
        print(f"PREDICTED.json could not be copied from {bot_dir}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

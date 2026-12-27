"""Gives every box of the config its own token.

    python -m tools.tokens        run in the bridge's folder

It adds the missing ones to box-tokens.yaml, beside the config, and changes none that is
there: a box has its token burnt in. No token is shown; open the file to copy one into the
firmware's secrets.h. To give one box a new token, delete its line and run this again."""

import argparse
import secrets
import sys
from pathlib import Path

import yaml

from box_bridge.config import TOKENS_FILE, load_config, read_tokens


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.tokens",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args(argv)
    path = args.config.parent / TOKENS_FILE
    try:
        boxes = [box.box_id for box in load_config(args.config).boxes]
        there = read_tokens(path) if path.exists() else {}
        new = [box_id for box_id in boxes if box_id not in there]
        if new:
            added = {box_id: secrets.token_hex(16) for box_id in new}
            # Quoted: 32 digits, or digits around an e, would be read back as a number.
            lines = [f"{box_id}: '{token}'\n" for box_id, token in added.items()]
            before = path.read_text(encoding="utf-8") if path.exists() else ""
            if before and not before.endswith("\n"):
                before += "\n"
            path.write_text(before + "".join(lines), encoding="utf-8", newline="\n")
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"tokens: {error}", file=sys.stderr)
        return 2
    print(f"{path}: {len(new)} new, {len(boxes) - len(new)} there already")
    return 0


if __name__ == "__main__":
    sys.exit(main())

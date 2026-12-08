"""Create the extractor B Space on the Hugging Face Hub and push the code.

The Space is what extractor B runs on. It has to exist before the ablation
can run against a live endpoint, and creating it needs a write token.

**The token never appears on a command line.** It is read from the
environment or from the key file outside the project, exactly as the rest of
this project's credentials are, and it goes into the request as a header.

    python scripts/publish_space.py --create
    python scripts/publish_space.py --push

`--create` makes the Space with ZeroGPU hardware. `--push` uploads the three
files the Space needs. Both are idempotent: running them again is safe.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from catalyst_radar.secrets import read_secret  # noqa: E402

SPACE_DIR = PROJECT / "space"
FILES = ("app.py", "requirements.txt", "README.md")

DEFAULT_SPACE = "donne4real/catalyst-radar-extractor"


def token() -> str:
    """The write token, from the environment or the key file."""
    value = read_secret("HF_TOKEN")
    if not value:
        raise SystemExit(
            "No Hugging Face token found.\n"
            "Set HF_TOKEN in the environment, or write it to\n"
            "  C:\\Users\\leyea\\.catalyst-radar\\hf_token.txt\n"
            "The token needs write access to create the Space."
        )
    return value


def create(space_id: str, private: bool = True) -> None:
    """Create the Space with ZeroGPU hardware.

    It is private by default: this is an evaluation endpoint, and an open one
    would let anyone call it. The privacy is **checked afterwards** rather than
    assumed, because a Space that is public for even a few minutes is a Space
    that was open.
    """
    from huggingface_hub import HfApi

    api = HfApi(token=token())
    api.create_repo(
        repo_id=space_id,
        repo_type="space",
        space_sdk="gradio",
        space_hardware="zero-a10g",
        private=private,
        exist_ok=True,
    )
    print(f"space ready: {space_id}")

    # The hardware is asked for again here. `create_repo` takes it, but a Space
    # that already existed is not re-created, so its hardware would be left
    # alone — and a 7B model on CPU hardware is not a pilot, it is a wait.
    try:
        api.request_space_hardware(space_id, hardware="zero-a10g")
        print("hardware: zero-a10g requested")
    except Exception as exc:
        print(f"hardware request failed: {exc}")

    info = api.space_info(space_id)
    if info.private is not private:
        raise SystemExit(
            f"the Space is {'public' if not info.private else 'private'}, "
            f"and it was created as {'private' if private else 'public'}. "
            "Fix the privacy before using it."
        )
    print(f"privacy: {'private' if info.private else 'public'} (verified)")


def push(space_id: str) -> None:
    """Upload the Space's files."""
    from huggingface_hub import HfApi

    api = HfApi(token=token())
    for name in FILES:
        path = SPACE_DIR / name
        if not path.exists():
            raise SystemExit(f"missing {path}")
        api.upload_file(
            path_or_fileobj=str(path),
            path_in_repo=name,
            repo_id=space_id,
            repo_type="space",
        )
        print(f"  uploaded {name}")
    print(f"pushed to {space_id}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--space", default=os.environ.get("HF_SPACE", DEFAULT_SPACE))
    parser.add_argument("--create", action="store_true", help="Create the Space.")
    parser.add_argument("--push", action="store_true", help="Upload the files.")
    parser.add_argument("--public", action="store_true",
                        help="Make the Space public. It is private unless this is given: "
                             "an evaluation endpoint should not be callable by anyone.")
    args = parser.parse_args()

    if not args.create and not args.push:
        parser.print_help()
        return 1

    if args.create:
        create(args.space, private=not args.public)
    if args.push:
        push(args.space)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

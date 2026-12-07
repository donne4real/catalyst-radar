"""Mutation check: do the Space contract tests actually catch the bugs?

Each mutation breaks one real bug that has already happened once (the slash in
`api_name`) or could happen next (the components wired in the wrong order, the
model loaded inside the GPU call). The tests must fail on every one of them.

A test that cannot fail is decoration. This one breaks the Space on purpose,
one bug at a time, and checks that the suite notices — then puts it back.

    python scripts/mutation_check.py
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "space" / "app.py"
ORIGINAL = APP.read_text(encoding="utf-8")

MUTATIONS = [
    (
        "api_name declared with a leading slash",
        'api_name="predict"',
        'api_name="/predict"',
    ),
    (
        "the components wired in the wrong order",
        "inputs=[prompt_box, system_box]",
        "inputs=[system_box, prompt_box]",
    ),
    (
        "the model loaded inside the GPU call instead of at module level",
        '    """Answer one prompt with the model\'s own text."""',
        '    """Answer one prompt with the model\'s own text."""\n'
        "    AutoModelForCausalLM.from_pretrained(MODEL_ID)",
    ),
    (
        "the model default changed without the docs following",
        'os.environ.get("MODEL_ID", "Qwen/Qwen2.5-7B-Instruct")',
        'os.environ.get("MODEL_ID", "Qwen/Qwen2.5-1.5B-Instruct")',
    ),
]

failures: list[str] = []

for label, old, new in MUTATIONS:
    if old not in ORIGINAL:
        failures.append(f"the mutation target was not found: {label!r}")
        continue
    APP.write_text(ORIGINAL.replace(old, new, 1), encoding="utf-8")
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/test_space_contract.py", "-q"],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
        )
    finally:
        APP.write_text(ORIGINAL, encoding="utf-8")

    caught = result.returncode != 0
    print(f"{'caught ' if caught else 'MISSED '} {label}")
    if not caught:
        failures.append(label)

if failures:
    print("\nNOT CAUGHT:")
    for item in failures:
        print(f"  - {item}")
    raise SystemExit(1)

print("\nEvery mutation was caught.")

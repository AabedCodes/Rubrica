"""Load a system prompt from prompts/ with its version (C9, SO7).

The version is the SHA-256 of the file's bytes. It is recorded on every model call (C1's
audit record) and on every grading result, so a result can be traced to the exact prompt.
"""

import hashlib
import re
from functools import cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[3] / "prompts"
NAME = re.compile(r"^[a-z_]+$")


@cache
def load_prompt(name: str) -> tuple[str, str]:
    """(text, sha256 hex) for prompts/<name>.md."""
    if not NAME.match(name):
        raise ValueError("prompt names use [a-z_] only")
    data = (PROMPTS_DIR / f"{name}.md").read_bytes()
    return data.decode("utf-8"), hashlib.sha256(data).hexdigest()

"""prompt-freshness: dbt source freshness for prompt templates.

Per-(prompt, model) staleness tracking. Re-evaluation only counts against
the *current* model alias — if the alias drifts, the freshness clock resets.
"""

__version__ = "0.1.0"

from prompt_freshness.checker import CheckResult, PromptResult, check
from prompt_freshness.manifest import Manifest, PromptEntry, load_manifest
from prompt_freshness.state import State, load_state, save_state

__all__ = [
    "CheckResult",
    "PromptResult",
    "check",
    "Manifest",
    "PromptEntry",
    "load_manifest",
    "State",
    "load_state",
    "save_state",
    "__version__",
]

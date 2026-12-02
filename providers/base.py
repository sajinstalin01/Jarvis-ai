"""Field descriptions used by the provider settings forms."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    default: str = ""
    kind: str = "text"
    choices: tuple[str, ...] = ()
    hint: str = ""
    required: bool = False
    advanced: bool = False

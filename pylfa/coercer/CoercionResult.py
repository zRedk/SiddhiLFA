from dataclasses import dataclass
from typing import Dict, Any

@dataclass(frozen=True)
class CoercionResult:
    """Typed event dictionary."""

    typed: Dict[str, Any]

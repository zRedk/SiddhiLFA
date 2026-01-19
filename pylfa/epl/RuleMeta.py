from dataclasses import dataclass
from typing import List, Optional

@dataclass(frozen=True)
class RuleMeta:
    name: str
    kind: str  # 'corr', 'field', or 'unmatch'
    events_number: int
    window_ms: Optional[int] = None
    message: Optional[str] = None
    # NEW: per window_set overlap suppression
    mode: Optional[str] = None                 # "pattern_chain" | "logical_and2" | "window_set"
    codes: Optional[List[str]] = None          # lista codici (in ordine)
    primary_code: Optional[str] = None         # tipicamente codes[0]

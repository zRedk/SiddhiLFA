from dataclasses import dataclass, field
from typing import Optional, List, Literal

Mode = Literal["pattern_chain", "logical_and2", "window_set", "unsupported"]

@dataclass
class TranslationResult:
    rule_name: str
    siddhi_query: str
    mode: Mode
    within_ms: Optional[int] = None
    expected_distinct_codes: Optional[int] = None
    codes: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

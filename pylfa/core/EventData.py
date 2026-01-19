from dataclasses import dataclass
from typing import Any, Dict, List

@dataclass
class EventData:
    event_hash: int
    entry_to_write: List[str]
    event: Dict[str, Any]
    matched: bool

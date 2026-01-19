from dataclasses import dataclass
from typing import Dict

from pylfa.data.RuleMeta import RuleMeta

@dataclass(frozen=True)
class AppData:
    siddhi_app: str
    rules_meta: Dict[str, RuleMeta]

from dataclasses import dataclass
from typing import Dict

from pylfa.epl.RuleMeta import RuleMeta

@dataclass(frozen=True)
class ConvertedRules:
    siddhi_app: str
    rules_meta: Dict[str, RuleMeta]

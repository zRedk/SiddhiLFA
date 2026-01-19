from dataclasses import dataclass

from pylfa.core.MatchedChecker import MatchedChecker
from pylfa.data.EventSchema import EventSchema

@dataclass
class CallbackContext:
    schema: EventSchema
    checker: MatchedChecker
    empty_value_for_numeric: str

from typing import Any, Dict, List

from pylfa.schema.EventSchema import EventSchema
from pylfa.utils import format_timestamp_java_like

def _build_entry_to_write(schema: EventSchema, event: Dict[str, Any], empty_value_for_numeric: str) -> List[str]:
    row: List[str] = [""] * (len(schema.fields) + 5)
    for idx, field in enumerate(schema.field_names):
        if field == schema.timestamp_field_name:
            row[idx] = format_timestamp_java_like(int(event.get(field, 0)))
        else:
            v = event.get(field, "")
            if v is None:
                row[idx] = ""
            else:
                s = str(v)
                row[idx] = "" if s == empty_value_for_numeric else s
    return row

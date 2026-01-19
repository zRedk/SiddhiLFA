from dataclasses import dataclass
from typing import List

from pylfa.schema.SchemaField import SchemaField

@dataclass(frozen=True)
class EventSchema:
    """Event schema used by LFA.

    The Java implementation reads an Esper schema from `schema.txt` and relies
    on Esper's start timestamp property to drive the external timer.

    For a drop-in replacement, we parse the same `schema.txt` and map types to
    Siddhi equivalents.
    """

    event_type_name: str
    fields: List[SchemaField]
    timestamp_field_name: str

    @property
    def field_names(self) -> List[str]:
        return [f.name for f in self.fields]

    @property
    def siddhi_stream_definition(self) -> str:
        # Siddhi uses: define stream X (a string, b long, ...);
        inside = ", ".join(f"{f.name} {f.siddhi_type}" for f in self.fields)
        return f"define stream {self.event_type_name} ({inside});"

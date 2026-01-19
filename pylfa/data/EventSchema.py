from dataclasses import dataclass
from typing import List

from pylfa.data.SchemaField import SchemaField

@dataclass(frozen=True)
class EventSchema:
    """Event schema usato da LFA.

    L'EventSchema contenente l'indicazione dei campi del
    file di log in input da considerare nel file di log in output,
    nonché l'indicazione di quale campo deve essere
    considerato come timestamp da LFA
    """

    event_type_name: str
    fields: List[SchemaField]
    timestamp_field_name: str

    @property
    def field_names(self) -> List[str]:
        return [f.name for f in self.fields]

    @property
    def siddhi_stream_definition(self) -> str:
        # Siddhi usa: define stream X (a string, b long, ...);
        inside = ", ".join(f"{f.name} {f.siddhi_type}" for f in self.fields)
        return f"define stream {self.event_type_name} ({inside});"

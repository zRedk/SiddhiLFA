from dataclasses import dataclass

@dataclass(frozen=True)
class SchemaField:
    name: str
    esper_type: str
    siddhi_type: str

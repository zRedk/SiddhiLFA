from dataclasses import dataclass

@dataclass(frozen=True)
class SchemaField:
    name: str
    siddhi_type: str

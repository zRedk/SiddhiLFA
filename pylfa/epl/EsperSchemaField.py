from dataclasses import dataclass

from pylfa.data.SchemaField import SchemaField

@dataclass(frozen=True)
class EsperSchemaField(SchemaField):
    esper_type: str

from dataclasses import dataclass

from pylfa.core.SchemaField import SchemaField

@dataclass(frozen=True)
class EsperSchemaField(SchemaField):
    esper_type: str

import re
from pathlib import Path
from typing import Dict, List

from pylfa.data.EventSchema import EventSchema

from pylfa.epl.EsperSchemaField import EsperSchemaField

_ESPER2SIDDHI: Dict[str, str] = {
    "string": "string",
    "java.lang.String": "string",
    "long": "long",
    "java.lang.Long": "long",
    "int": "long",
    "integer": "long",
    "java.lang.integer": "long",
    "double": "double",
    "java.lang.double": "double",
    "float": "double",
    "java.lang.float": "double",
    "boolean": "bool",
    "bool": "bool",
    "java.lang.boolean": "bool",
}

def _map_type(esper_type: str) -> str:
    t = esper_type.strip().lower()
    return _ESPER2SIDDHI.get(t, "string")

def _strip_comments(txt: str) -> str:
    # Remove // and # comments, keep newlines for better debugging.
    txt = re.sub(r"//.*?$", "", txt, flags=re.MULTILINE)
    txt = re.sub(r"#.*?$", "", txt, flags=re.MULTILINE)
    return txt

def parse_schema_file(schema_path: str | Path) -> EventSchema:
    """Parse Esper schema.txt and return an EventSchema.

    Supported Esper patterns (common):
      - create schema DiagnosticEvent (A string, B long, ...);
      - @StartTimestamp('Timestamp') create schema DiagnosticEvent (...);

    If no explicit start timestamp annotation is found, we pick the first field
    whose name contains 'timestamp' (case-insensitive).
    """

    p = Path(schema_path)
    raw = p.read_text(encoding="utf-8", errors="replace")
    raw = _strip_comments(raw)
    compact = " ".join(raw.split())

    # Find timestamp annotation (Esper supports @StartTimestamp / @starttimestamp)
    ts_match = re.search(r"@\s*(?:StartTimestamp|starttimestamp|EventTimestamp|eventtimestamp)\s*\(\s*['\"]([^'\"]+)['\"]\s*\)", compact)
    annotated_ts = ts_match.group(1) if ts_match else None

    # Find create schema
    m = re.search(
        r"create\s+schema\s+([A-Za-z_][A-Za-z0-9_]*)\s*\((.*?)\)\s*"
        r"(?:starttimestamp\s+([A-Za-z_][A-Za-z0-9_]*))?\s*;",
        compact,
        flags=re.IGNORECASE,
    )

    event_name = m.group(1)
    fields_blob = m.group(2)

    # Split by commas not inside <> or quotes (simple enough for our expected input)
    parts = [x.strip() for x in fields_blob.split(",") if x.strip()]
    fields: List[EsperSchemaField] = []
    for part in parts:
        # e.g. "Timestamp long" or "Codice string"
        fm = re.match(r"([A-Za-z_][A-Za-z0-9_\-]*)\s+([A-Za-z0-9_\.]+)", part)
        if not fm:
            # If we cannot parse type, keep as string
            name = part.split()[0]
            esper_t = "string"
        else:
            name = fm.group(1)
            esper_t = fm.group(2)
        fields.append(EsperSchemaField(name=name, siddhi_type=_map_type(esper_t), esper_type=esper_t))

    # Decide timestamp field
    starttimestamp_prop = m.group(3)

    if annotated_ts:
        timestamp_field = annotated_ts
    elif starttimestamp_prop:
        timestamp_field = starttimestamp_prop
    else:
        ts_candidates = [f.name for f in fields if "timestamp" in f.name.lower()]
        timestamp_field = ts_candidates[0] if ts_candidates else fields[0].name

    return EventSchema(event_type_name=event_name, fields=fields, timestamp_field_name=timestamp_field)

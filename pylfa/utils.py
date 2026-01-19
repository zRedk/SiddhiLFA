import hashlib
import csv
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, List, Dict

from dateutil import tz

from pylfa.config import SYSTEM_TIMEZONE

from pylfa.core.CSVCoercer import CSVCoercer
from pylfa.data.EventSchema import EventSchema

def stable_event_hash(event: Mapping[str, Any], field_order: Iterable[str]) -> int:
    """Deterministic hash used to correlate the same event across callbacks.

    The Java implementation uses `HashMap.hashCode()` to identify the same
    underlying event when it is seen by different listeners.

    We only need stability *within a single run*, but we implement a deterministic
    hash anyway to improve debuggability.
    """
    parts = []
    for k in field_order:
        v = event.get(k, "")
        parts.append(f"{k}={v}")
    payload = "|".join(parts).encode("utf-8", errors="replace")
    digest = hashlib.sha1(payload).digest()
    return int.from_bytes(digest[:8], "big", signed=False)


def format_timestamp_java_like(epoch_ms: int) -> str:
    """Format epoch millis similarly to `java.sql.Timestamp#toString`.

    Java's `Timestamp.toString()` prints:
      YYYY-MM-DD hh:mm:ss.fffffffff (fractional seconds with 1-9 digits)

    Here we print millisecond precision, but keep the same general layout and
    always include at least one fractional digit.
    """
    # Java Timestamp#toString uses the JVM default timezone.
    # In AID4TRAIN deployments this is typically local time (Europe/Rome).

    local_tz = tz.gettz(SYSTEM_TIMEZONE)
    dt = datetime.fromtimestamp(epoch_ms / 1000, tz=local_tz)
    base = dt.strftime("%Y-%m-%d %H:%M:%S")
    ms = int(epoch_ms % 1000)
    # Timestamp.toString() uses nanos; for millis, pad to 3 then strip trailing zeros but keep 1 digit.
    frac = f"{ms:03d}".rstrip("0")
    if frac == "":
        frac = "0"
    return f"{base}.{frac}"

def replay_csv(
    input_csv_path: str | Path,
    schema: EventSchema,
    coercer: CSVCoercer,
    input_handler,
) -> int:
    input_csv_path = Path(input_csv_path)

    with input_csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        sent = 0
        for row in reader:
            coerced = coercer.coerce_row(row).typed
            values: List[Any] = []
            for field in schema.fields:
                values.append(coerced.get(field.name))
            input_handler.send(values)
            sent += 1
        return sent

def build_entry_to_write(
    schema: EventSchema, 
    event: Dict[str, Any], 
    empty_value_for_numeric: str
) -> List[str]:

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
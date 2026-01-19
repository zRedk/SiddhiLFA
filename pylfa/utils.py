import hashlib
from datetime import datetime
from typing import Any, Iterable, Mapping

from dateutil import tz

from pylfa.config import SYSTEM_TIMEZONE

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

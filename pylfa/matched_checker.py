from __future__ import annotations

from dataclasses import dataclass
import threading
from typing import Any, Dict, List, Mapping, MutableMapping, Optional, Tuple


@dataclass
class EventData:
    event_hash: int
    entry_to_write: List[str]
    event: Dict[str, Any]
    matched: bool


class MatchedChecker:
    """Port of the Java `MatchedChecker`.

    It ensures that:
      * every input event is written exactly once in the output CSV
      * matched entries override the corresponding "no match" placeholder
      * multiple matches for the same event are kept: the first match stays in
        (Match-ID, Regola, Ruolo) and further matches are appended in
        (Altre regole, Altri ruoli)

    The original Java logic is hard-coded for a 7-field schema; here the indices
    are derived from `schema_len`.
    """

    def __init__(self, timestamp_field_name: str, schema_len: int):
        self.timestamp_field_name = timestamp_field_name
        self.schema_len = schema_len

        self.idx_match_id = schema_len
        self.idx_rule = schema_len + 1
        self.idx_role = schema_len + 2
        self.idx_other_rules = schema_len + 3
        self.idx_other_roles = schema_len + 4

        # timestamp -> {event_hash -> EventData}
        self._tree: Dict[int, Dict[int, EventData]] = {}
        self._lock = threading.Lock()

    def add_entry(self, entry: EventData) -> None:
        with self._lock:
            ts = int(entry.event.get(self.timestamp_field_name, 0))
            bucket = self._tree.setdefault(ts, {})

            existing = bucket.get(entry.event_hash)
            if existing is None:
                bucket[entry.event_hash] = entry
                return

        # If existing is not matched, any new entry (matched or not) should replace it.
            if not existing.matched:
                bucket[entry.event_hash] = entry
                return

        # If existing is matched and the new one isn't, ignore (Java does this implicitly).
            if not entry.matched:
                return

        # Both matched => multiple matches, keep first as primary and append others.
            updated = list(entry.entry_to_write)

            old_other_rules = (existing.entry_to_write[self.idx_other_rules] or "").strip()
            old_other_roles = (existing.entry_to_write[self.idx_other_roles] or "").strip()

            if old_other_rules:
                updated[self.idx_other_rules] = f"{old_other_rules};{entry.entry_to_write[self.idx_rule]}"
                updated[self.idx_other_roles] = f"{old_other_roles};{entry.entry_to_write[self.idx_role]}"
            else:
                updated[self.idx_other_rules] = entry.entry_to_write[self.idx_rule]
                updated[self.idx_other_roles] = entry.entry_to_write[self.idx_role]

        # Keep first match as primary columns
            updated[self.idx_match_id] = existing.entry_to_write[self.idx_match_id]
            updated[self.idx_rule] = existing.entry_to_write[self.idx_rule]
            updated[self.idx_role] = existing.entry_to_write[self.idx_role]

            bucket[entry.event_hash] = EventData(
                event_hash=entry.event_hash,
                entry_to_write=updated,
                event=entry.event,
                matched=True,
            )

    def iter_entries_in_time_order(self):
        for ts in sorted(self._tree.keys()):
            bucket = self._tree[ts]
            for h in sorted(bucket.keys()):
                yield bucket[h]

    def write_to_csv(self, writer) -> None:
        """Write all stored entries to a CSV writer (csv.writer-like)."""
        for entry in self.iter_entries_in_time_order():
            writer.writerow(entry.entry_to_write)

    def snapshot_entries_in_range(self, start_ts: int, end_ts: int) -> List["EventData"]:
        """
        Returns a snapshot list of EventData for events whose timestamp is within [start_ts, end_ts].
        Snapshot is taken under lock to be safe with concurrent callbacks.
        """
        out: List[EventData] = []
        with self._lock:
            for ts in sorted(self._tree.keys()):
                if ts < start_ts:
                    continue
                if ts > end_ts:
                    break
                out.extend(self._tree[ts].values())
        return out

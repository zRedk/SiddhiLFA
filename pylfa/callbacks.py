from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from PySiddhi.core.query.output.callback.QueryCallback import QueryCallback

from .config import (
    EMPTY_VALUE_FOR_NUMERIC,
    FILTERED_LABEL,
    NEW_PRIMARY_EVENT_LABEL,
    NO_PRIMARY_EVENT_LABEL,
    PRIMARY_EVENT_LABEL,
    SECONDARY_EVENT_LABEL,
)
from .matched_checker import EventData, MatchedChecker
from .schema import EventSchema
from .utils import format_timestamp_java_like, stable_event_hash

@dataclass
class CallbackContext:
    schema: EventSchema
    checker: MatchedChecker
    empty_value_for_numeric: str

def _build_entry_to_write(schema: EventSchema, event: Dict[str, Any], empty_value_for_numeric: str) -> List[str]:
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


class UnmatchCallback(QueryCallback):
    """Receives all events (Unmatch rule) and registers them as unmatched."""

    def __init__(self, ctx: CallbackContext):
        QueryCallback.__init__(self)
        self.ctx = ctx

    def receive(self, timestamp, inEvents, outEvents):
        if not inEvents:
            return
        for ev in inEvents:
            # PySiddhi Event exposes .getData() list
            data = ev.getData() if hasattr(ev, "getData") else ev
            event = dict(zip(self.ctx.schema.field_names, data))

            row = _build_entry_to_write(self.ctx.schema, event, self.ctx.empty_value_for_numeric)
            # match/rule/role blank (space)
            base = len(self.ctx.schema.fields)
            row[base] = " "
            row[base + 1] = " "
            row[base + 2] = " "

            h = stable_event_hash(event, self.ctx.schema.field_names)
            self.ctx.checker.add_entry(EventData(event_hash=h, entry_to_write=row, event=event, matched=False))


class FieldRuleCallback(QueryCallback):
    """Receives events matched by FIELD-rule-* statements."""

    def __init__(self, ctx: CallbackContext, rule_name: str):
        QueryCallback.__init__(self)
        self.ctx = ctx
        self.rule_name = rule_name

    def receive(self, timestamp, inEvents, outEvents):
        if not inEvents:
            return
        for ev in inEvents:
            data = ev.getData() if hasattr(ev, "getData") else ev
            event = dict(zip(self.ctx.schema.field_names, data))

            row = _build_entry_to_write(self.ctx.schema, event, self.ctx.empty_value_for_numeric)
            base = len(self.ctx.schema.fields)
            row[base] = " "
            row[base + 1] = self.rule_name
            row[base + 2] = FILTERED_LABEL

            h = stable_event_hash(event, self.ctx.schema.field_names)
            self.ctx.checker.add_entry(EventData(event_hash=h, entry_to_write=row, event=event, matched=True))


class CorrRuleCallback(QueryCallback):
    """Receives matches of correlation rules (CORR-rule-* etc.)."""

    def __init__(
        self,
        ctx: CallbackContext,
        rule_name: str,
        events_number: int,
        match_id_counter: List[int],
        code_field: str,
        name_field: str,
        description_field: str,
    ):
        QueryCallback.__init__(self)
        self.ctx = ctx
        self.rule_name = rule_name
        self.events_number = events_number
        self.match_id_counter = match_id_counter  # mutable single-item list
        self.code_field = code_field
        self.name_field = name_field
        self.description_field = description_field
        # Window-set mode support (N-ary AND approximated by window aggregation)
        self.window_set_codes: Optional[set[str]] = None
        self.window_set_primary_code: Optional[str] = None
        self._last_accepted_end_ts: Optional[int] = None


    def receive(self, timestamp, inEvents, outEvents):
        if not inEvents:
            return
    
        fields = self.ctx.schema.field_names
        chunk = len(fields)
        ts_field = self.ctx.schema.timestamp_field_name
    
        for ev in inEvents:
            data = ev.getData() if hasattr(ev, "getData") else ev
    
            # -----------------------------
            # Window-set summary mode:
            # [rule_name, start_ts, end_ts, window_ms, codes_count]
            # -----------------------------
            if isinstance(data, (list, tuple)) and len(data) == 5:
                self._handle_window_set_summary(data)
                continue
    
            # -----------------------------
            # Original "event-chunks" mode:
            # event1_<fields...>, event2_<fields...>, ... , [message]
            # -----------------------------
            message = None
            if len(data) == self.events_number * chunk + 1:
                message = data[-1]
    
            events: List[Dict[str, Any]] = []
            for i in range(self.events_number):
                start = i * chunk
                end = start + chunk
                e = dict(zip(fields, data[start:end]))
                events.append(e)
    
            # Preserve event1 (primary variable in EPL) before sorting.
            event1 = events[0] if events else None
    
            # Sort by timestamp for deterministic writing
            events.sort(key=lambda e: int(e.get(ts_field, 0)))
    
            match_id = self.match_id_counter[0]
            self.match_id_counter[0] += 1
    
            # Determine role logic, matching DiagnosticListener.java
            if message is None or message == "":
                primary_event = event1
                for e in events:
                    role = PRIMARY_EVENT_LABEL if (primary_event is not None and e == primary_event) else SECONDARY_EVENT_LABEL
                    self._register_matched_event(e, match_id, role)
            else:
                msg_str = str(message)
                if "New Discovered Event" in msg_str:
                    for e in events:
                        self._register_matched_event(e, match_id, NO_PRIMARY_EVENT_LABEL)
                else:
                    injected = self._build_injected_primary(msg_str, events)
                    if injected is not None:
                        self._register_matched_event(injected, match_id, NEW_PRIMARY_EVENT_LABEL, injected_primary=True)
                    for e in events:
                        self._register_matched_event(e, match_id, SECONDARY_EVENT_LABEL)


    def _register_matched_event(self, event: Dict[str, Any], match_id: int, role: str, injected_primary: bool = False):
        row = _build_entry_to_write(self.ctx.schema, event, self.ctx.empty_value_for_numeric)
        base = len(self.ctx.schema.fields)
        row[base] = str(match_id)
        row[base + 1] = self.rule_name
        row[base + 2] = role

        h = stable_event_hash(event, self.ctx.schema.field_names)
        self.ctx.checker.add_entry(EventData(event_hash=h, entry_to_write=row, event=event, matched=True))

    def _build_injected_primary(self, message: str, events: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        parts = message.split("@")
        if len(parts) < 3:
            return None
        code, name, desc = parts[0], parts[1], parts[2]
        ts_field = self.ctx.schema.timestamp_field_name
        ts = int(events[0].get(ts_field, 0))

        injected: Dict[str, Any] = {f: "" for f in self.ctx.schema.field_names}
        injected[self.code_field] = code
        injected[self.name_field] = name
        injected[self.description_field] = desc
        injected[ts_field] = ts
        return injected
    
    def _handle_window_set_summary(self, data):
        # data: [rule_name, start_ts, end_ts, window_ms, codes_count]
        try:
            _rule = str(data[0])
            start_ts = int(data[1])
            end_ts = int(data[2])
            window_ms = int(data[3])
            _codes_count = int(data[4])
        except Exception:
            return
    
        # ---- SuppressOverlappingMatches (event-time based) ----
        if self._last_accepted_end_ts is not None:
            # overlap if new window starts before (or at) previous accepted end
            if start_ts <= self._last_accepted_end_ts:
                return
    
        self._last_accepted_end_ts = end_ts
    
        # New match-id for this accepted match window
        match_id = self.match_id_counter[0]
        self.match_id_counter[0] += 1
    
        # Grab a snapshot of already-seen events in this time range
        candidates = self.ctx.checker.snapshot_entries_in_range(start_ts, end_ts)
    
        # Filter by codes set (HIGHLY recommended)
        if self.window_set_codes is not None:

            candidates = [
                ed for ed in candidates
                if str(ed.event.get(self.code_field, "")) in self.window_set_codes
            ]
    
        if not candidates:
            return
    
        # Choose a primary event if we know the primary code (first code in EPL)
        primary_hash = None
        if self.window_set_primary_code:
            prim = [
                ed for ed in candidates
                if str(ed.event.get(self.code_field, "")) == self.window_set_primary_code
            ]
            if prim:
                ts_field = self.ctx.schema.timestamp_field_name
                prim.sort(key=lambda ed: int(ed.event.get(ts_field, 0)))
                primary_hash = prim[0].event_hash
    
        # Register all matched events in the checker
        base = len(self.ctx.schema.fields)
        for ed in candidates:
            role = PRIMARY_EVENT_LABEL if (primary_hash is not None and ed.event_hash == primary_hash) else SECONDARY_EVENT_LABEL
    
            row = list(ed.entry_to_write)
            row[base] = str(match_id)
            row[base + 1] = self.rule_name
            row[base + 2] = role
    
            self.ctx.checker.add_entry(EventData(
                event_hash=ed.event_hash,
                entry_to_write=row,
                event=ed.event,
                matched=True
            ))
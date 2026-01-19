from PySiddhi.core.query.output.callback.QueryCallback import QueryCallback

from pylfa.core.EventData import EventData
from pylfa.utils import stable_event_hash

from pylfa.callbacks.CallbackContext import CallbackContext
from pylfa.callbacks.__handlers import _build_entry_to_write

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

from PySiddhi.core.query.output.callback.QueryCallback import QueryCallback

from pylfa.core.EventData import EventData
from pylfa.utils import stable_event_hash

from pylfa.callbacks.CallbackContext import CallbackContext
from pylfa.callbacks.__handlers import _build_entry_to_write

from pylfa.config import FILTERED_LABEL

class FieldRuleCallback(QueryCallback):
    """Receives events matched by FIELD-rule-* statements."""

    def __init__(self, ctx: CallbackContext, rule_name: str):
        QueryCallback.__init__(self)
        self.ctx = ctx
        self.rule_name = rule_name

    def receive(self, inEvents, outEvents):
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
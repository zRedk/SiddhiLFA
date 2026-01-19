from PySiddhi.core.SiddhiManager import SiddhiManager

from pylfa.callbacks.CallbackContext import CallbackContext
from pylfa.callbacks.CorrRuleCallback import CorrRuleCallback
from pylfa.callbacks.FieldRuleCallback import FieldRuleCallback
from pylfa.callbacks.UnmatchCallback import UnmatchCallback

from pylfa.config import (
    CODE_FIELD_NAME,
    DESCRIPTION_FIELD_NAME,
    EMPTY_VALUE_FOR_NUMERIC,
    NAME_FIELD_NAME,
)
from pylfa.core.MatchedChecker import MatchedChecker
from pylfa.epl.ConvertedRules import ConvertedRules
from pylfa.schema import EventSchema
from pylfa.core.RuntimeHandle import RuntimeHandle

def start_runtime(schema: EventSchema, converted: ConvertedRules, checker: MatchedChecker) -> RuntimeHandle:
    siddhi_manager = SiddhiManager()
    runtime = siddhi_manager.createSiddhiAppRuntime(converted.siddhi_app)

    ctx = CallbackContext(schema=schema, checker=checker, empty_value_for_numeric=EMPTY_VALUE_FOR_NUMERIC)

    # Unmatch callback
    callback = UnmatchCallback(ctx)
    runtime.addCallback("Unmatch", callback)

    match_id_counter = [0]

    for rule_name, meta in converted.rules_meta.items():
        if rule_name == "Unmatch":
            continue
        if meta.kind == "field":
            runtime.addCallback(rule_name, FieldRuleCallback(ctx, rule_name=rule_name))
        elif meta.kind == "corr":
            cb = CorrRuleCallback(
                ctx,
                rule_name=rule_name,
                events_number=meta.events_number,
                match_id_counter=match_id_counter,
                code_field=CODE_FIELD_NAME,
                name_field=NAME_FIELD_NAME,
                description_field=DESCRIPTION_FIELD_NAME,
            )

            # NEW: abilita window-set mode (serve per CORR come la 22)
            if meta.mode == "window_set" and meta.codes:
                cb.window_set_codes = set(meta.codes)
                cb.window_set_primary_code = meta.primary_code or meta.codes[0]

            runtime.addCallback(rule_name, cb)

    input_handler = runtime.getInputHandler(f"{schema.event_type_name}Input")
    runtime.start()

    return RuntimeHandle(manager=siddhi_manager, runtime=runtime, input_handler=input_handler)

def stop_runtime(handle: RuntimeHandle) -> None:
    if handle.runtime is not None:
        handle.runtime.shutdown()
    if handle.manager is not None:
        handle.manager.shutdown()

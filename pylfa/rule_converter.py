from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple
from .epl_translator import EplToSiddhiTranslator
from .schema import EventSchema


@dataclass(frozen=True)
class RuleMeta:
    name: str
    kind: str  # 'corr', 'field', or 'unmatch'
    events_number: int
    window_ms: Optional[int] = None
    message: Optional[str] = None
    # NEW: per window_set overlap suppression
    mode: Optional[str] = None                 # "pattern_chain" | "logical_and2" | "window_set"
    codes: Optional[List[str]] = None          # lista codici (in ordine)
    primary_code: Optional[str] = None         # tipicamente codes[0]


@dataclass(frozen=True)
class ConvertedRules:
    siddhi_app: str
    rules_meta: Dict[str, RuleMeta]


def load_epl_statements_from_dir(rules_dir: str | Path) -> List[str]:
    """Load all .txt/.epl files from a folder and return Esper statements.

    Java LFA concatenates all files as a single string then compiles it. We
    emulate that by splitting on ';' while trying to respect quoted strings.
    """
    rules_dir = Path(rules_dir)
    texts: List[str] = []
    for p in sorted(rules_dir.iterdir()):
        if not p.is_file():
            continue
        if p.suffix.lower() not in {".txt", ".epl", ".sql", ""}:
            continue
        texts.append(p.read_text(encoding="utf-8", errors="replace"))
    return texts



def compile_siddhi_app(schema: EventSchema, epl_statements: List[str]) -> ConvertedRules:
    """Translate Esper EPL statements into a single SiddhiApp string.

    This module is intentionally conservative: it translates the limited EPL
    patterns used by AID4TRAIN's generated rules (CORR-rule-* and FIELD-rule-*).

    If a statement is not recognized, it is skipped with a comment so the failure
    is visible when you print the generated SiddhiApp.
    """

    rules_meta: Dict[str, RuleMeta] = {}

    siddhi_parts: List[str] = []
    siddhi_parts.append("@App:name('AID4TRAIN-LFA')")

    input_stream_name = f"{schema.event_type_name}Input"  # es. DiagnosticEventInput

    raw_fields = []
    for f in schema.fields:
        if f.name == schema.timestamp_field_name:
            raw_fields.append(f"{f.name} string")       # Timestamp string
        else:
            raw_fields.append(f"{f.name} {f.siddhi_type}")

    siddhi_parts.append(f"define stream {input_stream_name} ({', '.join(raw_fields)});")
    siddhi_parts.append(schema.siddhi_stream_definition)

    # ---- OUTPUT STREAMS (skeleton) ----
    # stessi campi dello stream eventi
    event_inside_out = ", ".join(
        f"{f.name} {'string' if f.name == schema.timestamp_field_name else f.siddhi_type}"
        for f in schema.fields
    )
    siddhi_parts.append(f"define stream __unmatch_out ({event_inside_out});")
    siddhi_parts.append(f"define stream __field_out ({event_inside_out});")

    # schema CORR in modalità "summary" (rule_name, start/end, ecc.)
    siddhi_parts.append(
        "define stream __corr_out (rule_name string, start_ts string, end_ts string, window_ms int, codes_count long);"
    )

    select_parts = []
    for f in schema.fields:
        if f.name == schema.timestamp_field_name:
            select_parts.append(f"convert({f.name}, 'long') as {f.name}")
        else:
            select_parts.append(f"{f.name}")
    
    siddhi_parts.append(
        f"@info(name='__cast_input_ts') "
        f"from {input_stream_name} "
        f"select {', '.join(select_parts)} "
        f"insert into {schema.event_type_name};"
    )

    # Unmatch query: emits all events so we can reproduce NoMatchListener + MatchedChecker.
    siddhi_parts.append(_build_unmatch_query(schema))
    rules_meta["Unmatch"] = RuleMeta(name="Unmatch", kind="unmatch", events_number=1)

    tr = EplToSiddhiTranslator(
        input_stream=schema.event_type_name,
        output_stream="__corr_out",
        timestamp_attr=schema.timestamp_field_name,  # nel tuo schema è "Timestamp"
        code_attr="Codice",
        project_fields=schema.field_names,           # <<< fondamentale per CorrRuleCallback
    )

    for stmt in epl_statements:
        stmt = stmt.strip()
        if not stmt:
            continue

        try:
            name = _extract_name(stmt)
        except Exception:
            # Not a named statement => skip
            continue

        if name == "Unmatch":
            continue

        if "FIELD-rule-" in name:
            filt = _extract_filter_predicate(stmt)
            q = _build_field_query(schema, name=name, predicate=filt)
            siddhi_parts.append(q)
            rules_meta[name] = RuleMeta(name=name, kind="field", events_number=1)
            continue

        # Correlation rule
        # CORR: usa il translator pattern-based (evita join)
        if "CORR-rule-" in name or "from pattern" in stmt.lower():
            res = tr.translate(stmt)
        
            if not res.siddhi_query.strip():
                siddhi_parts.append(f"-- SKIPPED (unsupported pattern): {name}")
                continue
        
            # Numero eventi: conto assegnamenti var=Type(...)
            events_number = len(re.findall(r"\b([a-zA-Z_]\w*)\s*=\s*[a-zA-Z_]\w*\s*\(", stmt))
            if events_number <= 0:
                events_number = 2  # fallback sicuro
        
            siddhi_parts.append(res.siddhi_query)
            rules_meta[name] = RuleMeta(
                name=name,
                kind="corr",
                events_number=events_number,
                window_ms=res.within_ms,
                message=_extract_message_literal(stmt),  # se vuoi mantenerlo
            )
            continue

    siddhi_app = "\n\n".join(siddhi_parts)
    return ConvertedRules(siddhi_app=siddhi_app, rules_meta=rules_meta)


# -----------------
# Parsing helpers
# -----------------


def _split_statements(blob: str) -> List[str]:
    """Split an EPL blob into statements by ';', ignoring ';' inside quotes."""
    out: List[str] = []
    cur: List[str] = []
    in_single = False
    in_double = False

    for ch in blob:
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double

        if ch == ";" and not in_single and not in_double:
            stmt = "".join(cur).strip()
            if stmt:
                out.append(stmt + ";")
            cur = []
        else:
            cur.append(ch)

    tail = "".join(cur).strip()
    if tail:
        out.append(tail)
    return out


def _extract_name(stmt: str) -> str:
    m = re.search(r"@name\s*\(\s*['\"]([^'\"]+)['\"]\s*\)", stmt, flags=re.IGNORECASE)
    if not m:
        raise ValueError("Missing @name")
    return m.group(1)


def _extract_tag_events_number(stmt: str) -> Optional[int]:
    m = re.search(r"@tag\s*\(\s*['\"](\d+)['\"]\s*\)", stmt, flags=re.IGNORECASE)
    if not m:
        return None
    try:
        return int(m.group(1))
    except Exception:
        return None


def _extract_filter_predicate(stmt: str) -> str:
    """Extract `DiagnosticEvent(...)` filter from EPL and convert operators."""
    # Find: from DiagnosticEvent( ... )
    m = re.search(r"from\s+\w+\s*\((.*?)\)\s*;", stmt, flags=re.IGNORECASE)
    if not m:
        # sometimes: from DiagnosticEvent[...]
        m = re.search(r"from\s+\w+\s*\[(.*?)\]\s*;", stmt, flags=re.IGNORECASE)
    expr = m.group(1) if m else ""
    return _epl_expr_to_siddhi(expr)


def _extract_message_literal(stmt: str) -> Optional[str]:
    # Look for: '...' as message
    m = re.search(r"(['\"])(.*?)\1\s+as\s+message", stmt, flags=re.IGNORECASE)
    if m:
        return m.group(2)
    return None


def _parse_within_ms(stmt: str) -> Optional[int]:
    m = re.search(r"timer\s*:\s*within\s*\(\s*([0-9]*\.?[0-9]+)\s*([a-zA-Z]+)\s*\)", stmt, flags=re.IGNORECASE)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).lower()
    if unit.startswith("ms") or "mill" in unit:
        return int(val)
    if unit.startswith("sec") or unit.startswith("s"):
        return int(val * 1000)
    if unit.startswith("min"):
        return int(val * 60_000)
    return int(val * 1000)


def _parse_corr_rule(stmt: str, schema: EventSchema) -> Optional[Tuple[str, RuleMeta]]:
    """
    Parse + translate CORR rule using EplToSiddhiTranslator (pattern-based),
    instead of the old join-based builder.

    Returns: (siddhi_query, meta) or None if unsupported/unparseable.
    """
    # Translator configured on your input stream/schema
    tr = EplToSiddhiTranslator(
        input_stream=schema.event_type_name,          # e.g. "DiagnosticEvent"
        output_stream="__corr_out",
        timestamp_attr=schema.timestamp_field_name,   # e.g. "Timestamp"
        code_attr="Codice",
        event_type_to_stream={
            "DiagnosticEvent": schema.event_type_name,
            schema.event_type_name: schema.event_type_name,
        },
    )

    res = tr.translate(stmt)

    # Reject unsupported / empty translations
    if (not res.siddhi_query) or (not res.siddhi_query.strip()) or res.mode == "unsupported":
        return None

    # Keep old behavior: CORR rules must have within to be meaningful in LFA
    if res.within_ms is None:
        return None

    # Events number: prefer @tag(events), else use distinct codes extracted
    events_number = res.expected_distinct_codes or (len(res.codes) if res.codes else None)
    if events_number is None:
        # Fallback to old helper if present in your codebase
        try:
            events_number = _extract_tag_events_number(stmt)  # type: ignore[name-defined]
        except Exception:
            events_number = 1

    message = None
    try:
        message = _extract_message_literal(stmt)  # type: ignore[name-defined]
    except Exception:
        message = None

    meta = RuleMeta(
        name=res.rule_name,
        kind="corr",
        events_number=int(events_number),
        window_ms=res.within_ms,
        message=message,
        mode=res.mode,
        codes=(res.codes if res.codes else None),
        primary_code=(res.codes[0] if res.codes else None),
    )

    return res.siddhi_query, meta


def _epl_expr_to_siddhi(expr: str) -> str:
    """Best-effort conversion of basic EPL boolean expressions.

    Handles the common operators used by the generated rules:
      =  -> ==
      <> -> !=
      and/or/not

    This does not attempt to fully parse EPL; it is intentionally minimal.
    """
    s = expr.strip()
    if not s:
        return "true"

    # Replace SQL-ish operators
    s = re.sub(r"<>", "!=", s)
    # Replace single '=' that is not part of <= >= != ==
    s = re.sub(r"(?<![<>=!])=(?!=)", "==", s)

    # Esper uses single quotes for strings; Siddhi accepts them.
    return s


# -----------------
# Siddhi builders
# -----------------


def _build_select_fields(schema: EventSchema, var: str, prefix: str) -> str:
    return ", ".join(f"{var}.{f} as {prefix}{f}" for f in schema.field_names)


def _build_unmatch_query(schema: EventSchema) -> str:
    ts = schema.timestamp_field_name
    select_fields = []
    for f in schema.field_names:
        if f == ts:
            select_fields.append(f"convert({ts}, 'string') as {ts}")
        else:
            select_fields.append(f)
    return (
        "@info(name='Unmatch') "
        f"from {schema.event_type_name} "
        f"select {', '.join(select_fields)} "
        "insert into __unmatch_out;"
    )


def _build_field_query(schema: EventSchema, name: str, predicate: str) -> str:
    ts = schema.timestamp_field_name
    select_fields = []
    for f in schema.field_names:
        if f == ts:
            select_fields.append(f"convert({ts}, 'string') as {ts}")
        else:
            select_fields.append(f)
    return (
        f"@info(name='{name}') "
        f"from {schema.event_type_name}[{predicate}] "
        f"select {', '.join(select_fields)} "
        "insert into __field_out;"
    )



def _build_corr_query(
    schema: EventSchema,
    name: str,
    predicates: List[str],
    within_ms: int,
    include_message: bool,
    message_literal: Optional[str],
) -> str:
    ts = schema.timestamp_field_name

    # Anchor on event1 (primary variable)
    q_parts: List[str] = [f"@info(name='{name}') "]
    q_parts.append(f"from {schema.event_type_name}[{predicates[0]}] as e1")

    for i in range(2, len(predicates) + 1):
        pred = predicates[i - 1]
        q_parts.append(
            f"    join {schema.event_type_name}[{pred}]#window.externalTime({ts}, {within_ms} milliseconds) as e{i} "
            f"on (e{i}.{ts} >= e1.{ts} - {within_ms} and e{i}.{ts} <= e1.{ts} + {within_ms})"
        )

    # Select all event fields with prefixes event1_, event2_, ...
    selects: List[str] = []
    selects.append(_build_select_fields(schema, "e1", "event1_"))
    for i in range(2, len(predicates) + 1):
        selects.append(_build_select_fields(schema, f"e{i}", f"event{i}_"))

    if include_message:
        msg = message_literal or ""
        # Escape single quotes
        msg = msg.replace("'", "\\'")
        selects.append(f"'{msg}' as message")

    q_parts.append("select " + ", ".join(selects))
    q_parts.append("insert into __corr_out;")

    return "\n".join(q_parts)

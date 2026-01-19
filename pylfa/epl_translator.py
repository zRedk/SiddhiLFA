import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Literal


Mode = Literal["pattern_chain", "logical_and2", "window_set", "unsupported"]


@dataclass
class TranslationResult:
    rule_name: str
    siddhi_query: str
    mode: Mode
    within_ms: Optional[int] = None
    expected_distinct_codes: Optional[int] = None
    codes: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


class EplToSiddhiTranslator:
    """
    Best-effort translator from Esper EPL (subset) to Siddhi Streaming SQL.

    Supported (common in LFA rules):
      1) pattern [ every A -> B -> ... where timer:within(T) ]
      2) pattern [ every (A and B) where timer:within(T) ]  (only 2 events)
      3) pattern [ every (A and B and C ... ) where timer:within(T) ] (N>2)
         -> translated as externalTime window + distinctCount() == N

    Notes:
      - For N>2 'and' patterns: this is an approximation of Esper's AND semantics.
      - It emits a *match summary* (rule_name, start_ts, end_ts, window_ms, codes_count).
        Your new LFA can use (start_ts, end_ts) to mark matching rows/events in the CSV.
    """

    _re_name = re.compile(r"@name\(\s*'([^']+)'\s*\)", re.IGNORECASE)
    _re_tag_events = re.compile(
        r'@tag\(\s*name\s*=\s*"events"\s*,\s*value\s*=\s*"(\d+)"\s*\)',
        re.IGNORECASE
    )
    _re_within = re.compile(
        r"timer:within\(\s*([0-9]+(?:\.[0-9]+)?)\s+([a-zA-Z]+)\s*\)",
        re.IGNORECASE
    )
    # Matches "var=Type(arg1=..., Codice='...')" in a very pragmatic way.
    _re_event_assign = re.compile(
        r"([a-zA-Z_]\w*)\s*=\s*([a-zA-Z_]\w*)\s*\(([^)]*)\)",
        re.IGNORECASE | re.DOTALL
    )
    _re_code = re.compile(r"\bCodice\s*=\s*'([^']+)'\b", re.IGNORECASE)
    _re_pattern_block = re.compile(r"from\s+pattern\s*(?:@[\w:]+)?\s*\[(.*)\]\s*;?\s*$",
                                   re.IGNORECASE | re.DOTALL)

    def __init__(
        self,
        *,
        input_stream: str = "DiagnosticEventStream",
        output_stream: str = "RuleMatchStream",
        timestamp_attr: str = "timestamp",
        code_attr: str = "Codice",
        project_fields: Optional[List[str]] = None,
        event_type_to_stream: Optional[Dict[str, str]] = None,
    ) -> None:
        self.input_stream = input_stream
        self.output_stream = output_stream
        self.timestamp_attr = timestamp_attr
        self.code_attr = code_attr
        self.project_fields = project_fields
        self.event_type_to_stream = event_type_to_stream or {}

    def _siddhi_str(self, value: str) -> str:
        """
        Rende un literal stringa Siddhi sicuro: '...'
        - evita doppie virgolette se value è già quotato
        - escape di backslash e apici
        """
        s = str(value).strip()
        if len(s) >= 2 and ((s[0] == "'" and s[-1] == "'") or (s[0] == '"' and s[-1] == '"')):
            s = s[1:-1]
        s = s.replace("\\", "\\\\").replace("'", "\\'")
        return f"'{s}'"


    def translate(self, epl_text: str) -> TranslationResult:
        name = self._extract_rule_name(epl_text) or "unnamed_rule"
        expected_n = self._extract_tag_events(epl_text)
        within_ms = self._extract_within_ms(epl_text)

        pattern_body = self._extract_pattern_body(epl_text)
        if pattern_body is None:
            return TranslationResult(
                rule_name=name,
                siddhi_query="",
                mode="unsupported",
                within_ms=within_ms,
                expected_distinct_codes=expected_n,
                warnings=["No 'from pattern [...]' block found. Only pattern EPL is supported by this translator."],
            )

        assigns = self._extract_event_assignments(pattern_body)
        codes = [c for (_, _, c, _) in assigns if c is not None]
        codes_unique = list(dict.fromkeys(codes))

        # Heuristics to decide translation strategy
        has_arrow = "->" in pattern_body
        and_count = self._count_logical_and(pattern_body)

        # Map Esper event type (e.g., DiagnosticEvent) to Siddhi stream
        # If unknown, fall back to configured default input_stream.
        # (In your pipeline, you'll likely define a single input stream anyway.)
        stream_name = self._resolve_stream_name(assigns)

        # If there is a clear sequential chain, translate as Siddhi pattern chain.
        if has_arrow:
            q = self._translate_pattern_chain(
                rule_name=name,
                stream=stream_name,
                assigns=assigns,
                within_ms=within_ms,
            )
            return TranslationResult(
                rule_name=name,
                siddhi_query=q,
                mode="pattern_chain",
                within_ms=within_ms,
                expected_distinct_codes=expected_n,
                codes=codes_unique,
                warnings=self._warn_if_mismatch(expected_n, len(codes_unique), within_ms),
            )

        # If there is AND and exactly 2 events -> Siddhi logical AND pattern
        if and_count >= 1 and len(codes_unique) == 2:
            q = self._translate_logical_and2(
                rule_name=name,
                stream=stream_name,
                assigns=assigns,
                within_ms=within_ms,
            )
            return TranslationResult(
                rule_name=name,
                siddhi_query=q,
                mode="logical_and2",
                within_ms=within_ms,
                expected_distinct_codes=expected_n,
                codes=codes_unique,
                warnings=self._warn_if_mismatch(expected_n, len(codes_unique), within_ms),
            )

        # If AND and many events -> window_set approximation
        if and_count >= 1 and len(codes_unique) >= 3:
            # If tag(events) is present, prefer it; otherwise fall back to extracted codes count.
            target_n = expected_n if expected_n is not None else len(codes_unique)
            q = self._translate_window_set(
                rule_name=name,
                stream=stream_name,
                codes=codes_unique,
                within_ms=within_ms,
                target_n=target_n,
            )
            warnings = self._warn_if_mismatch(expected_n, len(codes_unique), within_ms)
            warnings.append(
                "Translated N-ary AND pattern using externalTime window + distinctCount(). "
                "This approximates Esper's AND semantics (order-free within a time bound)."
            )
            return TranslationResult(
                rule_name=name,
                siddhi_query=q,
                mode="window_set",
                within_ms=within_ms,
                expected_distinct_codes=target_n,
                codes=codes_unique,
                warnings=warnings,
            )

        print(and_count, codes_unique, assigns, codes)

        return TranslationResult(
            rule_name=name,
            siddhi_query="",
            mode="unsupported",
            within_ms=within_ms,
            expected_distinct_codes=expected_n,
            codes=codes_unique,
            warnings=[
                "Unsupported pattern structure. This translator currently handles: "
                "sequences (->), 2-event AND, and N-event AND (approximated via window)."
            ],
        )

    # ----------------------------
    # Extractors / parsers
    # ----------------------------
    def _extract_rule_name(self, epl_text: str) -> Optional[str]:
        m = self._re_name.search(epl_text)
        return m.group(1).strip() if m else None

    def _extract_tag_events(self, epl_text: str) -> Optional[int]:
        m = self._re_tag_events.search(epl_text)
        return int(m.group(1)) if m else None

    def _extract_within_ms(self, epl_text: str) -> Optional[int]:
        m = self._re_within.search(epl_text)
        if not m:
            return None
        value = float(m.group(1))
        unit = m.group(2).lower()
        return self._time_to_ms(value, unit)

    def _extract_pattern_body(self, epl_text: str) -> Optional[str]:
        m = self._re_pattern_block.search(epl_text.strip())
        if not m:
            return None
        return m.group(1)

    def _extract_event_assignments(
        self,
        pattern_body: str
    ) -> List[Tuple[str, str, Optional[str], Dict[str, str]]]:
        """
        Returns list of (var_name, esper_type, codice, other_conditions_dict)
        """
        out = []
        for m in self._re_event_assign.finditer(pattern_body):
            var = m.group(1)
            etype = m.group(2)
            args = m.group(3)

            conds = self._parse_args_to_conds(args)

            # Estrai Codice in modo robusto (case-insensitive) da conds
            codice = None
            for k, v in conds.items():
                if k.lower() == self.code_attr.lower():   # di default "Codice"
                    codice = str(v)
                    break

            out.append((var, etype, codice, conds))
        return out


    def _parse_args_to_conds(self, args: str) -> Dict[str, str]:
        conds: Dict[str, str] = {}
        parts = re.split(r",(?![^'\" ]*['\"])", args)  # split più tollerante
        for p in parts:
            p = p.strip()
            if not p or "=" not in p:
                continue
            k, v = p.split("=", 1)
            k = k.strip()
            v = v.strip()

            # Strip apici singoli o doppi
            if (v.startswith("'") and v.endswith("'")) or (v.startswith('"') and v.endswith('"')):
                if len(v) >= 2:
                    v = v[1:-1]

            conds[k] = v
        return conds


    def _resolve_stream_name(
        self,
        assigns: List[Tuple[str, str, Optional[str], Dict[str, str]]]
    ) -> str:
        if assigns:
            esper_type = assigns[0][1]
            return self.event_type_to_stream.get(esper_type, self.input_stream)
        return self.input_stream

    def _count_logical_and(self, pattern_body: str) -> int:
        # count standalone 'and' tokens (rough heuristic)
        return len(re.findall(r"\band\b", pattern_body, flags=re.IGNORECASE))

    # ----------------------------
    # Translators
    # ----------------------------
    def _translate_pattern_chain(
        self,
        *,
        rule_name: str,
        stream: str,
        assigns: List[Tuple[str, str, Optional[str], Dict[str, str]]],
        within_ms: Optional[int],
    ) -> str:
        # Build pattern: every(e1=Stream[cond]) -> e2=Stream[cond] -> ...
        if not assigns:
            return ""
    
        within = self._format_siddhi_time(within_ms) if within_ms is not None else None
    
        # Mantieni l'ordine così come appare in EPL (di solito coincide con la chain ->)
        parts = []
        for (var, _etype, _cod, conds) in assigns:
            sid_cond = self._conds_to_siddhi_filter(conds)
            if sid_cond:
                parts.append(f"{var}={stream}[{sid_cond}]")
            else:
                parts.append(f"{var}={stream}")
    
        pattern = " -> ".join(parts)
        pattern = f"every({pattern})"
    
        first_var = assigns[0][0]
        last_var = assigns[-1][0]
    
        # codes_count: numero di codici distinti (se disponibili), altrimenti numero eventi
        codes = [cod for (_v, _t, cod, _c) in assigns if cod is not None]
        codes_count = len(set(codes)) if codes else len(assigns)
    
        lines = [
            f"@info(name = '{rule_name}')",
            f"from {pattern}" + (f" within {within}" if within else ""),
            f"select '{rule_name}' as rule_name, ",
            f"convert({first_var}.{self.timestamp_attr}, 'string') as start_ts, ",
            f"convert({last_var}.{self.timestamp_attr}, 'string') as end_ts, ",
            f"{(within_ms if within_ms is not None else -1)} as window_ms, ",
            f"cast({codes_count}, 'long') as codes_count",
            f"insert into {self.output_stream};",
        ]
        return "\n".join(lines)
    
    
    def _translate_logical_and2(
        self,
        *,
        rule_name: str,
        stream: str,
        assigns: List[Tuple[str, str, Optional[str], Dict[str, str]]],
        within_ms: Optional[int],
    ) -> str:
        # Supporta solo 2 eventi (AND a 2)
        if len(assigns) < 2:
            return ""
    
        within = self._format_siddhi_time(within_ms) if within_ms is not None else None
    
        a, b = assigns[0], assigns[1]
        a_var, _, a_cod, a_conds = a
        b_var, _, b_cod, b_conds = b
    
        a_filter = self._conds_to_siddhi_filter(a_conds)
        b_filter = self._conds_to_siddhi_filter(b_conds)
    
        a_expr = f"{a_var}={stream}[{a_filter}]" if a_filter else f"{a_var}={stream}"
        b_expr = f"{b_var}={stream}[{b_filter}]" if b_filter else f"{b_var}={stream}"
    
        pattern = f"every({a_expr} and {b_expr})"
    
        # start_ts/end_ts: min/max tra due valori -> in Siddhi usa ifThenElse
        start_ts_expr = (
            f"ifThenElse({a_var}.{self.timestamp_attr} < {b_var}.{self.timestamp_attr}, "
            f"{a_var}.{self.timestamp_attr}, {b_var}.{self.timestamp_attr})"
        )
        end_ts_expr = (
            f"ifThenElse({a_var}.{self.timestamp_attr} > {b_var}.{self.timestamp_attr}, "
            f"{a_var}.{self.timestamp_attr}, {b_var}.{self.timestamp_attr})"
        )
    
        # codes_count: 2 se i codici ci sono, altrimenti 2 eventi
        codes = [c for c in (a_cod, b_cod) if c is not None]
        codes_count = len(set(codes)) if codes else 2
    
        lines = [
            f"@info(name = '{rule_name}')",
            f"from {pattern}" + (f" within {within}" if within else ""),
            f"select '{rule_name}' as rule_name, ",
            f"convert({start_ts_expr}, 'string') as start_ts, ",
            f"convert({end_ts_expr}, 'string') as end_ts, ",
            f"{(within_ms if within_ms is not None else -1)} as window_ms, ",
            f"cast({codes_count}, 'long') as codes_count",
            f"insert into {self.output_stream};",
        ]
        return "\n".join(lines)

    def _translate_window_set(
        self,
        *,
        rule_name: str,
        stream: str,
        codes: List[str],
        within_ms: Optional[int],
        target_n: int,
    ) -> str:
        """
        Approximate N-ary AND within timer:within(T) using:
          from Stream[Codice in set]#window.externalTime(timestamp, T)
          select min/max timestamp + distinctCount(Codice) as codes_count
          having codes_count == N
    
        IMPORTANT:
          - We DO NOT use "output first every ..." anymore.
          - Overlap suppression is handled in Python (event-time based).
          - 'having' must reference the output alias (codes_count), otherwise Siddhi
            may try to resolve 'Codice' against the output stream and fail.
        """
        if within_ms is None:
            # Without within, we can't define the correlation time bound safely.
            within_ms = 0
    
        within = self._format_siddhi_time(within_ms)
        code_filter = self._codes_to_or_filter(codes)
    
        lines = [
            f"@info(name = '{rule_name}')",
            f"from {stream}[{code_filter}]#window.externalTime({self.timestamp_attr}, {within})",
            f"select '{rule_name}' as rule_name, "
            f"convert(min({self.timestamp_attr}), 'string') as start_ts, "
            f"convert(max({self.timestamp_attr}), 'string') as end_ts, "
            f"{within_ms} as window_ms, "
            f"cast(distinctCount(Codice), 'long') as codes_count",
            f"having codes_count == {target_n}",
            f"insert into {self.output_stream};",
        ]
        return "\n".join(lines)

    # ----------------------------
    # Helpers
    # ----------------------------
    def _project_event_chunks(self, assigns, fields: List[str]) -> str:
        """
        Produce: e1.Codice as event1_Codice, e1.Nome as event1_Nome, ...,
                 e2.Codice as event2_Codice, ...
        nell'ordine dei fields dato.
        """
        parts = []
        for idx, (var, _etype, _cod, _conds) in enumerate(assigns, start=1):
            for f in fields:
                parts.append(f"{var}.{f} as event{idx}_{f}")
        return ", ".join(parts)


    def _conds_to_siddhi_filter(self, conds):
        """
        conds: Dict[str, str] o simile, come già usi nel file.
        Ritorna una stringa Siddhi tipo: "Codice == '150012' and Sistema == 'X' ..."
        """
        if not conds:
            return ""
    
        parts = []
        for k, v in conds.items():
            key = str(k).strip()
    
            # normalizza operatore: nel tuo file spesso costruisci già "==".
            # se v contiene un'espressione completa tipo "Durata > 5", la lascio passare.
            val = str(v).strip()
    
            # Se v contiene già operatori (>, <, ==, !=, etc) e include il campo,
            # non tocco (evita di fare danni).
            if any(op in val for op in ["==", "!=", ">=", "<=", ">", "<"]) and key not in val:
                # caso raro: v="150012" ma key="Codice"
                pass
    
            # Caso standard: valore puro
            if key == self.code_attr:
                parts.append(f"{key} == {self._siddhi_str(val)}")
            else:
                # euristica: se il valore era tra apici in EPL, mantienilo stringa
                if (len(val) >= 2 and ((val[0] == "'" and val[-1] == "'") or (val[0] == '"' and val[-1] == '"'))):
                    parts.append(f"{key} == {self._siddhi_str(val)}")
                else:
                    # altrimenti lascio com'è (numeri, timestamp, ecc.)
                    parts.append(f"{key} == {val}")
    
        return " and ".join(parts)

    def _codes_to_or_filter(self, codes):
        # codes: List[str]
        parts = [f"{self.code_attr} == {self._siddhi_str(c)}" for c in codes]
        return "(" + " or ".join(parts) + ")"

    def _escape_siddhi_str(self, s: str) -> str:
        return s.replace("\\", "\\\\").replace("'", "\\'")

    def _looks_numeric(self, s: str) -> bool:
        try:
            float(s)
            return True
        except ValueError:
            return False

    def _time_to_ms(self, value: float, unit: str) -> int:
        # normalize common Esper-like units
        u = unit.lower()
        if u.startswith("millisecond"):
            factor = 1
        elif u.startswith("second") or u == "sec" or u == "secs":
            factor = 1000
        elif u.startswith("minute") or u == "min" or u == "mins":
            factor = 60_000
        elif u.startswith("hour"):
            factor = 3_600_000
        elif u.startswith("day"):
            factor = 86_400_000
        else:
            # unknown unit -> assume milliseconds
            factor = 1
        return int(round(value * factor))

    def _format_siddhi_time(self, ms: Optional[int]) -> str:
        """
        Siddhi time literals: '<int> <unit>' where unit can be second(s), minute(s), millisecond(s) etc.
        """
        if ms is None:
            return "0 milliseconds"
        if ms % 3_600_000 == 0 and ms != 0:
            return f"{ms // 3_600_000} hours"
        if ms % 60_000 == 0 and ms != 0:
            return f"{ms // 60_000} minutes"
        if ms % 1000 == 0 and ms != 0:
            return f"{ms // 1000} seconds"
        return f"{ms} milliseconds"

    def _warn_if_mismatch(
        self,
        expected_n: Optional[int],
        extracted_n: int,
        within_ms: Optional[int],
    ) -> List[str]:
        warns = []
        if expected_n is not None and expected_n != extracted_n:
            warns.append(
                f"Tag(events) says {expected_n} events, but extracted {extracted_n} distinct Codice values."
            )
        if within_ms is None:
            warns.append("No timer:within(...) found: some translations may be less precise.")
        return warns


# ----------------------------
# Example CLI-ish usage
# ----------------------------
def translate_file(
    path: str,
    *,
    input_stream: str = "DiagnosticEventStream",
    output_stream: str = "RuleMatchStream",
    timestamp_attr: str = "timestamp",
    code_attr: str = "Codice",
) -> TranslationResult:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        epl = f.read()

    tr = EplToSiddhiTranslator(
        input_stream=input_stream,
        output_stream=output_stream,
        timestamp_attr=timestamp_attr,
        code_attr=code_attr,
    )
    return tr.translate(epl)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python epl_to_siddhi.py <rule.epl>")
        raise SystemExit(2)

    res = translate_file(sys.argv[1])
    print("=== RULE:", res.rule_name)
    print("=== MODE:", res.mode)
    if res.warnings:
        print("=== WARNINGS:")
        for w in res.warnings:
            print(" -", w)
    print("\n=== SIDDHIQL ===\n")
    print(res.siddhi_query)

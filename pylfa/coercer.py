from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional
from decimal import Decimal, InvalidOperation

from dateutil import tz

from .schema import EventSchema


@dataclass(frozen=True)
class CoercionResult:
    """Typed event dictionary."""

    typed: Dict[str, Any]


class CSVCoercer:
    """Coerce CSV strings into a typed dict compatible with Siddhi.

    The Java LFA uses `CustomCoercer` to:
      * convert the timestamp field into epoch millis (long)
      * convert numeric fields (int/long/float/double)
      * fill empty numeric cells with a sentinel (EMPTY_VALUE_FOR_NUMERIC)

    This Python coercer reproduces the same behavior, while also tolerating
    several common input timestamp formats.
    """

    def __init__(
        self,
        schema: EventSchema,
        empty_value_for_numeric: str,
        tz_name: str = "Europe/Rome",
        timestamp_formats: Optional[List[str]] = None,
    ) -> None:
        self.schema = schema
        self.empty_value_for_numeric = empty_value_for_numeric
        self.local_tz = tz.gettz(tz_name)

        self.timestamp_formats = timestamp_formats or [
            # Java Timestamp.toString-like
            "%Y-%m-%d %H:%M:%S.%f",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            # Common in Italian exports
            "%d/%m/%Y %H:%M:%S.%f",
            "%d/%m/%Y %H:%M:%S",
            "%d/%m/%Y %H:%M",
        ]

    def coerce_row(self, csv_row: Dict[str, str]) -> CoercionResult:
        typed: Dict[str, Any] = {}

        for field in self.schema.fields:
            raw = csv_row.get(field.name, "")
            raw = "" if raw is None else str(raw)

            if field.name == self.schema.timestamp_field_name:
                typed[field.name] = str(self._parse_timestamp_to_epoch_ms(raw))
                continue

            t = field.siddhi_type
            if t in {"int", "long"}:
                typed[field.name] = self._parse_int_like(raw)
            elif t in {"float", "double"}:
                typed[field.name] = self._parse_float_like(raw)
            elif t == "bool":
                typed[field.name] = self._parse_bool(raw)
            else:
                typed[field.name] = raw

        return CoercionResult(typed=typed)

    def _parse_int_like(self, raw: str) -> int:
        if raw == "":
            raw = self.empty_value_for_numeric
        try:
            # The Java coercer uses Float/Double sometimes, then cast later.
            return int(float(raw))
        except Exception:
            return int(float(self.empty_value_for_numeric))

    def _parse_float_like(self, raw: str) -> float:
        if raw == "":
            raw = self.empty_value_for_numeric
        try:
            return float(raw)
        except Exception:
            return float(self.empty_value_for_numeric)

    def _parse_bool(self, raw: str) -> bool:
        v = raw.strip().lower()
        return v in {"1", "true", "t", "yes", "y"}

    def _parse_timestamp_to_epoch_ms(self, raw: str) -> int:
        """Parse a timestamp string to epoch milliseconds.
    
        Supporta:
          - date string (vari formati)
          - epoch in secondi o millisecondi
          - epoch in notazione scientifica (es. 1.6536283E12)
        """
        s = raw.strip()
        if not s:
            return 0
    
        # 1) Se è numerico (anche scientific notation), interpretalo come epoch.
        #    Uso Decimal per evitare di passare da float e finire in java.lang.Float.
        try:
            # accetta anche "1653628300.0", "1.6536283E12"
            n = Decimal(s)
            # se contiene decimali, Decimal -> int tronca correttamente
            v = int(n)
    
            # euristica: se è in secondi (ordine 1e9) converti a ms
            # se è già in ms (ordine 1e12) lascialo così
            if v != 0 and v < 100_000_000_000:  # < 1e11 => probabilmente secondi
                v *= 1000
    
            return v
        except (InvalidOperation, ValueError):
            pass
    
        # 2) Pad fractional seconds if present but short (e.g. .1 or .12)
        if "." in s:
            head, frac = s.split(".", 1)
            frac_digits = re.sub(r"\D", "", frac)
            if 0 < len(frac_digits) < 6:
                frac_digits = frac_digits.ljust(6, "0")
                s = f"{head}.{frac_digits}"
    
        # 3) Prova i formati data/ora
        for fmt in self.timestamp_formats:
            try:
                dt = datetime.strptime(s, fmt)
                dt = dt.replace(tzinfo=self.local_tz)
                return int(dt.timestamp() * 1000)
            except Exception:
                continue
    
        # 4) Last resort: dd/mm/yyyy HH:MM (senza secondi)
        m = re.match(r"^(\d{2}/\d{2}/\d{4})\s+(\d{1,2}:\d{2})$", s)
        if m:
            try:
                dt = datetime.strptime(f"{m.group(1)} {m.group(2)}:00", "%d/%m/%Y %H:%M:%S")
                dt = dt.replace(tzinfo=self.local_tz)
                return int(dt.timestamp() * 1000)
            except Exception:
                pass
    
        raise ValueError(f"Unrecognized timestamp format: {raw!r}")

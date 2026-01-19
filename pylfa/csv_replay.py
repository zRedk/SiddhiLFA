from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, List

from .coercer import CSVCoercer
from .schema import EventSchema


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

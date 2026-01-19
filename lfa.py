#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from pylfa.config import (
    MATCH_ID_FIELD_NAME,
    OTHER_ROLES_FIELD_NAME,
    OTHER_RULES_FIELD_NAME,
    ROLE_FIELD_NAME,
    RULE_FIELD_NAME,
    SCHEMA_FILE_PATH_DEFAULT,
)
from pylfa.coercer import CSVCoercer
from pylfa.matched_checker import MatchedChecker
from pylfa.epl_translator import EplToSiddhiTranslator
from pylfa.rule_converter import compile_siddhi_app, load_epl_statements_from_dir
from pylfa.schema import parse_schema_file
from pylfa.siddhi_runtime import start_runtime, stop_runtime
from pylfa.csv_replay import replay_csv


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="lfa.py",
        description="Python LFA (PySiddhi) - drop-in replacement for Java/Esper LFA in AID4TRAIN",
    )
    p.add_argument("rules_dir", help="Path to folder containing the EPL rule files")
    p.add_argument("input_csv", help="Path to the input CSV log")
    p.add_argument("output_csv", help="Path to the output enriched CSV")
    p.add_argument(
        "--schema",
        default=SCHEMA_FILE_PATH_DEFAULT,
        help="Path to schema.txt (Esper create schema...). Default: schema.txt in current dir",
    )
    p.add_argument(
        "--dump-siddhi",
        action="store_true",
        help="Print the generated SiddhiApp (useful to debug rule conversion)",
    )
    p.add_argument(
        "--tz",
        default="Europe/Rome",
        help="Timezone used when parsing timestamp strings (default: Europe/Rome)",
    )
    return p


def main() -> int:
    args = build_arg_parser().parse_args()

    schema = parse_schema_file(args.schema)

    print("Loading the rules ...")
    epl_statements = load_epl_statements_from_dir(args.rules_dir)

    print("Converting EPL -> SiddhiQL ...")
    converted = compile_siddhi_app(schema, epl_statements)

    if args.dump_siddhi:
        print("\n----- GENERATED SIDDHI APP -----\n")
        print(converted.siddhi_app)
        print("\n----- END -----\n")

    # Prepare output
    out_path = Path(args.output_csv)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with out_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)

        # Header row (same shape as Java output)
        header = list(schema.field_names)
        header += [
            MATCH_ID_FIELD_NAME,
            RULE_FIELD_NAME,
            ROLE_FIELD_NAME,
            OTHER_RULES_FIELD_NAME,
            OTHER_ROLES_FIELD_NAME,
        ]
        writer.writerow(header)

        checker = MatchedChecker(schema.timestamp_field_name, schema_len=len(schema.fields))

        runtime_handle = start_runtime(schema, converted, checker)
        try:
            coercer = CSVCoercer(schema, empty_value_for_numeric="-9999.0", tz_name=args.tz)
            print("Starting the analysis (CSV replay) ...")
            sent = replay_csv(args.input_csv, schema, coercer, runtime_handle.input_handler)

            # NOTE: Siddhi runs asynchronously; in real usage you may want to wait.
            # For AID4TRAIN LFA, the input is a finite replay, so a short flush is enough.
            try:
                import time

                time.sleep(0.2)
            except Exception:
                pass

            print(f"Evaluated events (sent to Siddhi): {sent}")
        finally:
            stop_runtime(runtime_handle)

        checker.write_to_csv(writer)

    print("Completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from pylfa.epl.TranslationResult import TranslationResult
from pylfa.epl.SiddhiTranslator import SiddhiTranslator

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

    tr = SiddhiTranslator(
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

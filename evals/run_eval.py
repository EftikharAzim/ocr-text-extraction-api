"""
Run the extraction eval set against the configured LLM provider and print a
scorecard. See evals/README.md for setup (Ollama = free local default).

    python -m evals.run_eval
"""
import asyncio
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.analysis_service import AnalysisService  # noqa: E402

DATASET_DIR = Path(__file__).parent / "dataset"
MONEY_FIELDS = {"subtotal", "tax", "total", "unit_price", "amount", "price"}


def _flatten(obj, prefix=""):
    """Flatten nested dict/list into {dotted_path: leaf_value}, skipping nulls."""
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(_flatten(v, f"{prefix}.{k}" if prefix else k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.update(_flatten(v, f"{prefix}[{i}]"))
    elif obj is not None:
        out[prefix] = obj
    return out


def _equal(path, a, b) -> bool:
    """Compare prices as decimals and retain existing matching for other fields."""
    if path.rsplit(".", 1)[-1] in MONEY_FIELDS:
        try:
            return Decimal(str(a)) == Decimal(str(b))
        except InvalidOperation:
            return False
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 0.01
    return str(a).strip().lower() == str(b).strip().lower()


def score(expected: dict, predicted: dict) -> dict:
    exp = _flatten(expected)
    pred = _flatten(predicted)
    correct = sum(1 for k, v in exp.items() if k in pred and _equal(k, v, pred[k]))
    missed = len(exp) - correct
    # Predicted non-null leaves that don't match an expected value = hallucinated.
    hallucinated = sum(
        1 for k, v in pred.items() if not (k in exp and _equal(k, exp[k], v))
    )
    precision = correct / (correct + hallucinated) if (correct + hallucinated) else 1.0
    recall = correct / len(exp) if exp else 1.0
    return {
        "fields": len(exp), "correct": correct, "missed": missed,
        "hallucinated": hallucinated, "precision": precision, "recall": recall,
    }


async def main():
    service = AnalysisService()
    files = sorted(DATASET_DIR.glob("*.json"))
    if not files:
        print("No dataset files found in evals/dataset/")
        return

    print(f"Running {len(files)} examples against the configured provider...\n")
    rows, totals = [], {"fields": 0, "correct": 0, "missed": 0, "hallucinated": 0}
    for f in files:
        case = json.loads(f.read_text())
        try:
            result = await service.analyze(case["text"], case["schema"])
            s = score(case["expected"], result.data)
            rows.append((f.name, s, result))
            for k in totals:
                totals[k] += s[k]
        except Exception as e:  # noqa: BLE001 - eval should report, not crash
            print(f"  {f.name}: ERROR - {e}")

    print(f"{'Example':<18}{'Acc':>7}{'Prec':>7}{'Rec':>7}{'Halluc':>8}")
    print("-" * 47)
    for name, s, _ in rows:
        acc = s["correct"] / s["fields"] if s["fields"] else 0
        print(f"{name:<18}{acc:>6.0%}{s['precision']:>7.0%}{s['recall']:>7.0%}"
              f"{s['hallucinated']:>8}")

    if totals["fields"]:
        acc = totals["correct"] / totals["fields"]
        prec_den = totals["correct"] + totals["hallucinated"]
        prec = totals["correct"] / prec_den if prec_den else 1.0
        rec = totals["correct"] / totals["fields"]
        print("-" * 47)
        print(f"{'OVERALL':<18}{acc:>6.0%}{prec:>7.0%}{rec:>7.0%}"
              f"{totals['hallucinated']:>8}")
        if rows:
            provider = rows[0][2]
            print(f"\nProvider: {provider.provider}  Model: {provider.model}")


if __name__ == "__main__":
    asyncio.run(main())

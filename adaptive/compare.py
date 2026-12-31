"""Compare one verified development pilot against its own baseline, offline."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pilot
from invocation import require

PROFILES = {"A": "Baseline", "B": "Ponytail full", "C": "TDD", "D": "VDF + TDD + Ponytail full"}
OUTCOMES = {True: "PASS", False: "FAIL", None: "UNKNOWN"}


def differences(tokens, baseline):
    if tokens is None or baseline is None:
        return "UNKNOWN", "UNKNOWN"
    delta = tokens - baseline
    count = f"{delta:+d}" if delta else "0"
    if baseline == 0:
        return count, "N/A"
    return count, f"{100 * delta / baseline:+.1f}%" if delta else "0.0%"


def report(receipt):
    """The pilot verifier binds all four profiles to one task, host, model and effort."""
    cases = receipt["cases"]
    baseline = cases["A"]
    lines = [f'{receipt["task"]} development | model {json.dumps(baseline["model"])}'
             f' | effort {json.dumps(baseline["effort"])}',
             "Profile | Invocation | Format | Review | Release | Tokens | Tokens vs A | % vs A"]
    counts = []
    for profile, label in PROFILES.items():
        case = cases[profile]
        checks = case["checks"]
        quality = [OUTCOMES[checks[k]] for k in ("format", "review", "release")]
        tokens = case["tokens"]
        counts.append(tokens)
        changes = ("baseline", "baseline") if profile == "A" else differences(tokens, baseline["tokens"])
        lines.append(" | ".join([f"{profile} {label}", case["invocation"], *quality,
                                 str(tokens) if tokens is not None else "UNKNOWN", *changes]))
    total = "UNKNOWN" if None in counts else sum(counts)
    lines.append(f"Total tokens {total} | Cost NOT_MEASURED | One decision per profile. No ranking.")
    return "\n".join(lines)


def main():
    if len(sys.argv) != 4 or sys.argv[1] != "--pilot":
        sys.exit("Usage: compare.py --pilot ID CHECKSUM")
    key, checksum = sys.argv[2:]
    try:
        receipt = pilot.verify(pilot.benchmark.STATE, key)
        require(pilot.benchmark.digest([key, receipt]) == checksum, "pilot checksum mismatch")
        # This format has one shared context. Reject even a single case with extra overrides.
        require(set(receipt) == {"created", "status", "task", "order", "cases", "inputs", "host", "runner", "attempted"},
                "unexpected pilot fields")
        for case in receipt["cases"].values():
            require(set(case) == {"answer", "checks", "effort", "elapsed_ms", "invocation", "model",
                                  "observed", "request", "tokens", "tool_calls", "turn"}
                    and all(v is None or type(v) is bool for v in case["checks"].values()),
                    "unexpected case fields")
        print(report(receipt))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError,
            sqlite3.Error, subprocess.SubprocessError, KeyboardInterrupt) as exc:
        print("No verified comparison.", type(exc).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

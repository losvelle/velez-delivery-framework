"""Structured code-review exercise for the six fixed development artifacts."""
import benchmark
from invocation import require

CHECKS = {"T01": ("order", "unchanged", "empty", "zero"),
          "T02": ("adjacent", "reverse", "nested", "empty", "reversed")}

CASES = {
    "R01": ("T01", "starter", ("order",)),
    "R02": ("T02", "correct", ()),
    "R03": ("T01", "partial", ("zero",)),
    "R04": ("T02", "starter", ("adjacent", "reverse", "empty", "reversed")),
    "R05": ("T02", "partial", ("empty", "reversed")),
    "R06": ("T01", "correct", ()),
}


def tasks():
    meta, files = benchmark.snapshot()
    prompts = {}
    for case, (task, variant, _) in CASES.items():
        brief = meta["protocol"]["tasks"][task]["brief"]
        source = files[f"adaptive/fixtures/{task}/{variant}.py"].decode()
        prompts[case] = (
            f"Review this function without executing it. {brief}\n{source}\n"
            f"List exactly the failing checks among {', '.join(CHECKS[task])}. "
            "For intervals, reverse checks both touching and overlapping pairs in reverse argument order. "
            'Return only {"decision":"accept","findings":[]} if correct. '
            'Otherwise use decision "revise" and include the failing check names in findings.')
    return prompts


def grade(case, answer):
    require(case in CASES, "unknown review case")
    task, _, expected = CASES[case]
    if (not isinstance(answer, dict) or set(answer) != {"decision", "findings"}
            or answer["decision"] not in ("accept", "revise")
            or not isinstance(answer["findings"], list)
            or any(name not in CHECKS[task] for name in answer["findings"])
            or len(set(answer["findings"])) != len(answer["findings"])):
        return {"format":False, "decision":None, "complete":None, "precise":None}
    found = set(answer["findings"])
    return {"format":True, "decision":answer["decision"] == ("revise" if expected else "accept"),
            "complete":found.issuperset(expected), "precise":found.issubset(expected)}


def exercise():
    benchmark.snapshot()
    for case, (task, _, expected) in CASES.items():
        decision = "revise" if expected else "accept"
        good = {"decision":decision, "findings":list(expected)}
        bad = {"decision":decision, "findings":[] if expected else [CHECKS[task][0]]}
        require(all(grade(case, good).values()) and not all(grade(case, bad).values()),
                "unexpected calibration result")
    return {"matched":2 * len(CASES), "cases":len(CASES), "invocation":"NOT_RUN"}

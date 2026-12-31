"""Bounded, isolated candidate search. No live agent calls."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import tempfile

import benchmark
from invocation import require
import lab_rules as rules
import proposals

FROZEN = "837c2bb298d57ca61a01e69463f481ca259eb25cd3a9f4474d4f4b1ab914aac6"


def improved(before, after):
    return (len(before) == len(after) and sum(after) > sum(before)
            and all(not old or new for old,new in zip(before, after)))


def evaluate(root, spec, inputs):
    files = rules.render(spec)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        for name, text in files.items():
            (work/name).write_text(text, encoding="utf-8")
        staged = {p.name:p.read_text(encoding="utf-8") for p in work.iterdir()}
        require(staged == files, "staging mismatch")
        outputs = rules.run_files(staged, deepcopy(inputs))
        require(set(work.iterdir()) == {work/n for n in files}
                and all(not (work/n).is_symlink() and (work/n).read_bytes() == data.encode()
                        for n,data in files.items()), "workspace drift")
    return rules.grade(inputs, outputs)


def search(root, stages=3):
    steps = [("reflect", "instruction", proposals.reflect, 1),
             ("workflow", "workflow", proposals.workflows, 3),
             ("expression", "expression", proposals.expressions, 2)]
    require(1 <= stages <= len(steps), "invalid search budget")
    inputs = list(rules.DEV.values())
    base = rules.parent()
    history = [dict(id=benchmark.digest(rules.render(base)), parent=None, stage="root", spec=base,
                    checks=evaluate(root, base, inputs), selected=True, reason=[])]
    current = history[0]
    for stage, field, generate, limit in steps[:stages]:
        failures = [k for k, passed in zip(rules.DEV, current["checks"]) if not passed]
        candidates = generate(deepcopy(current["spec"]), failures.copy())
        require(isinstance(candidates, list) and len(candidates) <= limit, "candidate budget exceeded")
        best = current
        for spec in candidates:
            version = benchmark.digest(rules.render(spec))
            require(all(version != h["id"] for h in history)
                    and [k for k in spec if spec[k] != current["spec"][k]] == [field],
                    "duplicate or wrong edit target")
            checks = evaluate(root, spec, inputs)
            record = dict(id=version, parent=current["id"], stage=stage, spec=spec,
                          checks=checks, selected=False, reason=failures)
            history.append(record)
            if improved(current["checks"], checks) and sum(checks) > sum(best["checks"]):
                best = record
        best["selected"] = True
        current = best
    return history


def compare(root, inputs, baseline, parent, candidate):
    scores = [evaluate(root, version["spec"], inputs) for version in (baseline,parent,candidate)]
    require(all(scores[2]) and all(improved(ref, scores[2]) for ref in scores[:2]),
            "no verified improvement")
    return {"n":len(inputs), "inputs":benchmark.digest(inputs),
            "root":sum(scores[0]), "parent":sum(scores[1]), "candidate":sum(scores[2])}


def explore(root, seed):
    require(sha256(Path(rules.__file__).read_bytes()).hexdigest() == FROZEN, "changed evaluator")
    history = search(root)
    selected = [h for h in history if h["selected"]]
    require([h["stage"] for h in selected] == ["root","reflect","workflow","expression"]
            and all(selected[-1]["checks"]), "no eligible finalist")
    base, _, parent, candidate = selected
    frozen = benchmark.digest(history)
    validation = compare(root, rules.VALIDATION, base, parent, candidate)
    hidden = rules.heldout(seed)
    rows = list(rules.DEV.values()) + rules.VALIDATION + hidden
    require(len(rows) == len(set(map(tuple, rows))), "overlapping examples")
    heldout = compare(root, hidden, base, parent, candidate)
    require(benchmark.digest(history) == frozen, "finalist changed")
    return {"rules":FROZEN, "history":history, "candidate":candidate["id"],
            "validation":validation, "heldout":heldout}

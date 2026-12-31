"""Trusted rules for a finite label-cleaning language. No dynamic execution."""
import json
from random import Random
import re

from invocation import require

STABLE = "Keep distinct labels in order of first appearance."
OPS = ("distinct", "trim", "nonempty", "normalize")
EXPRESSIONS = {"lower":str.lower, "upper":str.upper, "casefold":str.casefold}
DEV = {"order":["b","a","b"], "blank":["","  ","b"], "zero":["0","0"],
       "trim collision":[" a ","a"], "case collision":["A","a"], "unicode":["Straße"], "empty":[]}
VALIDATION = [["\tBeta", "alpha ","BETA"], [" 0", "", "0 "],
              ["ος","οσ"], ["⛄","x","X","⛄"], [" A-B ","a_b","A-B"]]


def heldout(seed):
    """Reserve ligatures and private mixtures for one frozen finalist."""
    require(re.fullmatch("[a-f0-9]{32}", seed), "invalid split key")
    rng = Random(seed)
    rows = []
    for i in range(8):
        tag = f"{rng.getrandbits(64):016x}-{i}"
        ligature, expanded = rng.choice([("ﬂ","fl"), ("ﬃ","ffi"), ("ﬁ","fi")])
        row = [tag + ligature, tag + expanded, " ", "\u2003" + tag.upper(), tag, "0"]
        rng.shuffle(row)
        rows.append(row)
    return rows


def parent():
    return {"instruction":"Sort distinct labels.", "workflow":["distinct","trim","nonempty","normalize"],
            "expression":"lower"}


def render(spec):
    require(set(spec) == {"instruction","workflow","expression"}
            and spec["instruction"] in (parent()["instruction"], STABLE)
            and isinstance(spec["workflow"], list) and sorted(spec["workflow"]) == sorted(OPS)
            and spec["expression"] in EXPRESSIONS, "outside the candidate language")
    return {"SKILL.md":"---\nname: label-lab\ndisable-model-invocation: true\n"
                       "description: Offline label deduplication exercise.\n---\n" + spec["instruction"] + "\n",
            "prompt.txt":"Clean the labels. " + spec["instruction"],
            "workflow.json":json.dumps(spec["workflow"]),
            "normalize.expr":spec["expression"]}


def run_files(files, inputs):
    """Interpret only fixed tokens. No generated Python, plugins or shell commands."""
    instruction = files["SKILL.md"].splitlines()[-1]
    workflow = json.loads(files["workflow.json"])
    expression = files["normalize.expr"]
    require(files == render(dict(instruction=instruction, workflow=workflow, expression=expression)),
            "changed artifact")
    normalize = EXPRESSIONS[expression]
    outputs = []
    for items in inputs:
        labels = list(items)
        for step in workflow:
            if step == "trim":
                labels = [s.strip() for s in labels]
            elif step == "nonempty":
                labels = [s for s in labels if s]
            elif step == "normalize":
                labels = [normalize(s) for s in labels]
            elif instruction == STABLE:
                labels = list(dict.fromkeys(labels))
            else:
                labels = sorted(set(labels))
        outputs.append(labels)
    return outputs


def grade(inputs, outputs):
    """Independent specification. The grader sees neither the proposal nor its stage."""
    require(len(outputs) == len(inputs), "incomplete outputs")
    checks = []
    for items, actual in zip(inputs, outputs):
        expected = []
        for item in items:
            label = item.strip().casefold()
            if label and label not in expected:
                expected.append(label)
        checks.append(actual == expected)
    return checks

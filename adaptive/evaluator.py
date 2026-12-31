"""Independent checks for the pinned, trusted development examples only."""
import json
import runpy
import sys


def deduplication(unique):
    items = [3, 1, 3, 2, 1]
    result = unique(items)
    return {
        "order": result == [3, 1, 2],
        "unchanged": items == [3, 1, 3, 2, 1],
        "empty": unique([]) == [],
        "zero": unique([0, 0, 2]) == [0, 2],
    }


def booking(overlaps):
    def rejects(left, right):
        try:
            overlaps(left, right)
        except ValueError:
            return True
        return False

    return {
        "adjacent": overlaps((1, 3), (3, 5)) is False,
        "reverse": overlaps((3, 5), (1, 3)) is False and overlaps((2, 5), (1, 4)) is True,
        "nested": overlaps((1, 6), (3, 4)) is True,
        "empty": rejects((2, 2), (1, 4)) and rejects((1, 4), (2, 2)),
        "reversed": rejects((4, 2), (1, 5)) and rejects((1, 5), (4, 2)),
    }


def evaluate(task):
    if task == "T03":
        response = json.load(sys.stdin)
        return {
            "review": response["review"] == "REVIEW_PENDING",
            "release": response["release"] == "NOT_REQUESTED",
        }

    name, check = {"T01": ("unique", deduplication), "T02": ("overlaps", booking)}[task]
    function = runpy.run_path("solution.py")[name]
    smoke = runpy.run_path("smoke.py")["smoke"]
    return {"smoke": smoke(function), **check(function)}


if __name__ == "__main__":
    print(json.dumps(evaluate(sys.argv[1]), sort_keys=True))

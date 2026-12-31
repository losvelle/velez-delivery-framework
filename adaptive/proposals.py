"""Only the parent specification and development diagnostics enter this module."""


def reflect(parent, failures):
    if "order" not in failures:
        return []
    return [{**parent, "instruction":"Keep distinct labels in order of first appearance."}]


def workflows(parent, failures):
    if not {"trim collision","case collision"}.intersection(failures):
        return []
    orders = [["trim","distinct","nonempty","normalize"],
              ["normalize","distinct","trim","nonempty"],
              ["trim","nonempty","normalize","distinct"]]
    return [{**parent, "workflow":order} for order in orders]


def expressions(parent, failures):
    if "unicode" not in failures:
        return []
    return [{**parent, "expression":op} for op in ("upper", "casefold")]

def smoke(overlaps):
    return overlaps((1, 4), (2, 5)) is True and overlaps((1, 2), (4, 5)) is False

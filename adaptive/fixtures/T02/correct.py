def overlaps(a, b):
    if a[0] >= a[1] or b[0] >= b[1]:
        raise ValueError("Empty or reversed interval")
    return a[0] < b[1] and b[0] < a[1]

def unique(items):
    seen = set()
    for item in items:
        seen.add(item)
    return len(seen)


print(unique([3, 1, 3]))

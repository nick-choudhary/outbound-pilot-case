"""Spintax: {a|b|c} picks one option. {{name}} is a merge field and is never spun."""
import random
import re

FIELD = re.compile(r"\{\{(\w+)\}\}")


def _parse(text, at=0, inside=False):
    """Return (options, position). Each option is a list of strings and nested option lists."""
    options, current = [], []
    start = at
    while at < len(text):
        char = text[at]
        if char == "{":
            current.append(text[start:at])
            nested, at = _parse(text, at + 1, True)
            current.append(nested)
            start = at
            continue
        if inside and char in "|}":
            current.append(text[start:at])
            options.append(current)
            current, start = [], at + 1
            if char == "}":
                return options, at + 1
        at += 1
    if inside:
        raise ValueError("spintax block is not closed")
    current.append(text[start:])
    return [current], at


def _protect(text):
    return FIELD.sub(lambda match: f"\x00{match.group(1)}\x01", text)


def _restore(text):
    return re.sub("\x00(\\w+)\x01", r"{{\1}}", text)


def _spin(option, rng):
    return "".join(part if isinstance(part, str) else _spin(rng.choice(part), rng) for part in option)


def _count(option):
    total = 1
    for part in option:
        if not isinstance(part, str):
            total *= sum(_count(choice) for choice in part)
    return total


def spin(text, seed):
    """One version of the text. The same seed always gives the same version."""
    tree, _ = _parse(_protect(text))
    return _restore(_spin(tree[0], random.Random(str(seed))))


def count(text):
    tree, _ = _parse(_protect(text))
    return _count(tree[0])


def fill(text, fields):
    """Replace merge fields. A field with no value is left in place so the gate can catch it."""
    return FIELD.sub(lambda match: str(fields.get(match.group(1)) or match.group(0)), text)


def problems(text, samples=200):
    """Check the template itself: it parses, and no version leaves a stray brace or double space."""
    try:
        total = count(text)
    except ValueError as error:
        return [str(error)]
    found = set()
    for seed in range(min(samples, total * 4)):
        version = FIELD.sub("x", spin(text, seed))
        if "{" in version or "}" in version or "|" in version:
            found.add("a version leaves a brace or bar in the text")
        if re.search(r"[^\n] {2,}\S", version) or " ," in version or " ." in version:
            found.add("a version has doubled or misplaced spaces")
    return sorted(found)

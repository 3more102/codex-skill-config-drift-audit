#!/usr/bin/env python3
"""Read-only, value-free normalized JSON configuration comparison."""
import argparse
from decimal import Decimal, InvalidOperation
import json
import os
import re
import stat
import sys

MAX_BYTES = 1_000_000
MAX_NODES = 40_000
MAX_DEPTH = 48
MAX_KEY = 160
MAX_OVERRIDES = 2_000


class Invalid(ValueError):
    pass


def parse_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise Invalid("duplicate JSON object key")
        obj[key] = value
    return obj


def integer(raw):
    if len(raw.lstrip("-")) > 128:
        raise Invalid("integer token exceeds digit limit")
    return int(raw)


def decimal(raw):
    if len(raw) > 128:
        raise Invalid("decimal token exceeds limit")
    number = Decimal(raw)
    if not number.is_finite() or abs(number.as_tuple().exponent) > 1000:
        raise Invalid("decimal exponent exceeds limit")
    return number


def constant(_):
    raise Invalid("nonfinite JSON number")


def load(path):
    # Use nonblocking descriptor where available to avoid FIFO waits.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise Invalid("input must be a regular file")
        raw = file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise Invalid("input exceeds byte limit")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=parse_object,
                      parse_float=decimal, parse_int=integer, parse_constant=constant)


def validate_tree(root):
    stack = [(root, 0)]
    nodes = 0
    while stack:
        value, depth = stack.pop()
        nodes += 1
        if nodes > MAX_NODES or depth > MAX_DEPTH:
            raise Invalid("configuration exceeds node/depth limit")
        if isinstance(value, dict):
            for key, child in value.items():
                if len(key) > MAX_KEY or any(not ch.isprintable() for ch in key):
                    raise Invalid("invalid configuration key")
                stack.append((child, depth + 1))
        elif isinstance(value, list):
            stack.extend((child, depth + 1) for child in value)
        elif isinstance(value, str):
            # Surrogate escapes are not valid Unicode scalar values.
            if any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
                raise Invalid("invalid Unicode scalar")
    if not isinstance(root, dict):
        raise Invalid("configuration root must be an object")


def kind(value):
    return {type(None): "null", bool: "boolean", int: "integer",
            Decimal: "decimal", str: "string", list: "array", dict: "object"}[type(value)]


def encode(parts):
    return "".join("/" + p.replace("~", "~0").replace("/", "~1") for p in parts)


def parse_pointer(pointer):
    if not isinstance(pointer, str) or not pointer.startswith("/") or len(pointer) > 2_000:
        raise Invalid("invalid override pointer")
    parts = []
    for raw in pointer[1:].split("/"):
        if re.search(r"~(?![01])", raw):
            raise Invalid("invalid override pointer escape")
        part = raw.replace("~1", "/").replace("~0", "~")
        if part in ("", ".", "..") or any(not ch.isprintable() for ch in part):
            raise Invalid("ambiguous/traversal override pointer segment")
        parts.append(part)
    if len(parts) > MAX_DEPTH or encode(parts) != pointer:
        raise Invalid("noncanonical override pointer")
    return tuple(parts)


def resolve(root, parts):
    value = root
    for part in parts:
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list):
            if not re.fullmatch(r"0|[1-9][0-9]{0,5}", part):
                raise Invalid("noncanonical array override index")
            index = int(part)
            if index >= len(value):
                raise Invalid("override pointer missing from baseline")
            value = value[index]
        else:
            raise Invalid("override pointer missing from baseline")
    if isinstance(value, (dict, list)):
        raise Invalid("override must address a scalar baseline value")
    return value


def override_set(raw, baseline):
    if not isinstance(raw, list) or len(raw) > MAX_OVERRIDES:
        raise Invalid("overrides must be a bounded array of pointers")
    found = set()
    for pointer in raw:
        parts = parse_pointer(pointer)
        if parts in found:
            raise Invalid("duplicate override")
        resolve(baseline, parts)
        found.add(parts)
    return found


def compare(baseline, candidate, allowed):
    result = {"missing": [], "unexpected": [], "changed": [], "type_drift": [],
              "intentional_override": [], "unused_override": []}
    stack = [((), baseline, candidate)]
    used = set()
    while stack:
        path, before, after = stack.pop()
        a, b = kind(before), kind(after)
        pointer = encode(path)
        if a != b:
            result["type_drift"].append({"path": pointer, "expected_type": a, "actual_type": b})
        elif a == "object":
            left, right = before.keys(), after.keys()
            for key in left-right:
                result["missing"].append({"path": encode((*path, key)), "expected_type": kind(before[key])})
            for key in right-left:
                result["unexpected"].append({"path": encode((*path, key)), "actual_type": kind(after[key])})
            for key in left & right:
                stack.append(((*path, key), before[key], after[key]))
        elif a == "array":
            for index in range(min(len(before), len(after))):
                stack.append(((*path, str(index)), before[index], after[index]))
            for index in range(len(after), len(before)):
                result["missing"].append({"path": encode((*path, str(index))), "expected_type": kind(before[index])})
            for index in range(len(before), len(after)):
                result["unexpected"].append({"path": encode((*path, str(index))), "actual_type": kind(after[index])})
        elif before != after:
            category = "intentional_override" if path in allowed else "changed"
            result[category].append({"path": pointer, "type": a})
            if path in allowed:
                used.add(path)
    result["unused_override"] = [{"path": encode(path)} for path in allowed - used]
    for entries in result.values():
        entries.sort(key=lambda entry: entry["path"])
    counts = {category: len(entries) for category, entries in result.items()}
    drift = sum(counts[k] for k in ("missing", "unexpected", "changed", "type_drift"))
    return {"classification": "drift" if drift else "no_unallowed_drift",
            "counts": counts, "differences": result}, int(bool(drift))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    parser.add_argument("--overrides", help="JSON array of explicit scalar pointer exceptions")
    parser.add_argument("--expected-baseline", action="store_true",
                        help="declare baseline authoritative and normalized representation comparable")
    args = parser.parse_args()
    try:
        baseline, candidate = load(args.baseline), load(args.candidate)
        validate_tree(baseline)
        validate_tree(candidate)
        allowed = override_set(load(args.overrides), baseline) if args.overrides else set()
        if not args.expected_baseline:
            report, code = {"classification": "baseline_not_declared"}, 3
        else:
            report, code = compare(baseline, candidate, allowed)
    except Invalid as exc:
        report, code = {"classification": "invalid_input", "reason": str(exc)}, 2
    except (OSError, UnicodeError, ValueError, InvalidOperation, RecursionError):
        # Never echo filenames, decoder context or source values.
        report, code = {"classification": "invalid_input", "reason": "cannot parse bounded JSON input"}, 2
    print(json.dumps(report, sort_keys=True, indent=2, ensure_ascii=True))
    return code


if __name__ == "__main__":
    sys.exit(main())

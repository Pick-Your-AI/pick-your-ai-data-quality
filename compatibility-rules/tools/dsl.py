"""Tiny constructors for the frozen v1 Ruleset expression grammar.

Every helper returns plain JSON that validates against the pinned
``contracts/v1/schemas/ruleset.schema.json``; nothing here extends the
grammar. ``needs(tag)`` is the one convention this directory adds: it is an
ordinary ``eq`` against a build pointer the frozen build schema forbids
(``additionalProperties: false`` at the build root), so a schema-valid build
can never resolve it and the frozen evaluator always returns ``unknown`` for
it. It marks a predicate whose operand does not exist in v1; the tag is
explained, with the prose sentence that requires it, in ``needs.json``.
"""

NEEDS_PREFIX = "/x-dq-needs/"


def sel(kind, pointer, role="primary"):
    return {"ref": {"scope": "selection", "kind": kind, "role": role, "pointer": pointer}}


def cat(kind, pointer, role="primary"):
    return {"ref": {"scope": "catalog", "kind": kind, "role": role, "pointer": pointer}}


def build(pointer):
    return {"ref": {"scope": "build", "pointer": pointer}}


def metric(name):
    return {"metric": name}


def lit(value):
    return {"literal": value}


def cmp(op, left, right):
    return {"op": op, "left": left, "right": right}


def eq(l, r):
    return cmp("eq", l, r)


def ne(l, r):
    return cmp("ne", l, r)


def lte(l, r):
    return cmp("lte", l, r)


def gt(l, r):
    return cmp("gt", l, r)


def isin(item, container):
    return cmp("in", item, container)


def contains(container, item):
    return cmp("contains", container, item)


def intersects(l, r):
    return cmp("intersects", l, r)


def all_(*args):
    return {"op": "all", "args": list(args)}


def any_(*args):
    return {"op": "any", "args": list(args)}


def not_(arg):
    return {"op": "not", "arg": arg}


def implies(a, b):
    return {"op": "implies", "if": a, "then": b}


def exists(value):
    return {"op": "exists", "value": value}


def selected(kind, role="primary"):
    """True when exactly one enabled selection of kind/role exists, else False."""
    return exists(sel(kind, "/id", role))


TRUE = eq(lit(True), lit(True))


def needs(tag):
    """Always-unknown predicate standing for a missing (vNext) operand."""
    return eq(build(NEEDS_PREFIX + tag), lit(True))


def known_number(value):
    """unknown when value is unresolved, True for any non-negative number."""
    return lte(lit(0), value)


def known_bool(value):
    """unknown when value is unresolved, True when it is an explicit boolean."""
    return any_(eq(value, lit(True)), eq(value, lit(False)))


def member(item, container):
    """Membership in an evidence list that v1 cannot mark as complete.

    Present -> True. Absent -> unknown (never False): a researched subset
    cannot prove absence until a completeness operand exists.
    """
    return any_(isin(item, container), needs("list.completeness"))


def needs_tags(expr, found=None):
    found = set() if found is None else found
    if isinstance(expr, dict):
        ref = expr.get("ref")
        if isinstance(ref, dict) and ref.get("pointer", "").startswith(NEEDS_PREFIX):
            found.add(ref["pointer"][len(NEEDS_PREFIX):])
        for value in expr.values():
            needs_tags(value, found)
    elif isinstance(expr, list):
        for value in expr:
            needs_tags(value, found)
    return found

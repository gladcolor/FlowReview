"""Safe constant folding over AST expressions.

Used to recover the *effective* value of literals, module constants and
environment-variable names without executing any target code. Only a fixed
whitelist of pure operations is evaluated; anything else is "not foldable".
"""

from __future__ import annotations

import ast
import operator

_MAX_STR = 20000
_MAX_INT_BITS = 4096
_MAX_ITEMS = 5000

_BIN = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.BitOr: operator.or_, ast.BitAnd: operator.and_, ast.BitXor: operator.xor,
    ast.LShift: operator.lshift, ast.RShift: operator.rshift,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg,
          ast.Not: operator.not_, ast.Invert: operator.invert}
_CMP = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
    ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b,
    ast.Is: operator.is_, ast.IsNot: operator.is_not,
}
_CALLS = {
    "chr": chr, "ord": ord, "str": str, "int": int, "float": float,
    "bool": bool, "len": len, "abs": abs, "min": min, "max": max,
    "round": round, "tuple": tuple, "list": list, "repr": repr,
}
_SCALARS = (str, bytes, int, float, complex, bool, type(None))


class _NoFold(Exception):
    pass


def _check(value):
    if isinstance(value, (str, bytes)) and len(value) > _MAX_STR:
        raise _NoFold
    if isinstance(value, int) and not isinstance(value, bool) \
            and value.bit_length() > _MAX_INT_BITS:
        raise _NoFold
    if isinstance(value, (list, tuple, set, frozenset, dict)) and len(value) > _MAX_ITEMS:
        raise _NoFold
    return value


def _fold(node, lookup):
    if isinstance(node, ast.Constant):
        if node.value is Ellipsis:
            raise _NoFold
        return node.value
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        items = []
        for e in node.elts:
            if isinstance(e, ast.Starred):
                raise _NoFold
            items.append(_fold(e, lookup))
        if isinstance(node, ast.Tuple):
            return _check(tuple(items))
        if isinstance(node, ast.List):
            return _check(items)
        try:
            return _check(set(items))
        except TypeError:
            raise _NoFold
    if isinstance(node, ast.Dict):
        out = {}
        for k, v in zip(node.keys, node.values):
            if k is None:
                raise _NoFold
            key = _fold(k, lookup)
            try:
                out[key] = _fold(v, lookup)
            except TypeError:
                raise _NoFold
        return _check(out)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _check(_UNARY[type(node.op)](_fold(node.operand, lookup)))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        left = _fold(node.left, lookup)
        right = _fold(node.right, lookup)
        if isinstance(node.op, ast.Pow):
            if not isinstance(right, (int, float)) or abs(right) > 64:
                raise _NoFold
        if isinstance(node.op, ast.Mult):
            for a, b in ((left, right), (right, left)):
                if isinstance(a, (str, bytes, list, tuple)) and isinstance(b, int) \
                        and len(a) * max(b, 0) > _MAX_STR:
                    raise _NoFold
        if isinstance(node.op, ast.LShift) and isinstance(right, int) and right > 256:
            raise _NoFold
        if isinstance(node.op, ast.Mod) and isinstance(left, (str, bytes)):
            raise _NoFold  # %-formatting can call arbitrary __repr__/__str__
        return _check(_BIN[type(node.op)](left, right))
    if isinstance(node, ast.BoolOp):
        vals = [_fold(v, lookup) for v in node.values]
        result = vals[0]
        for v in vals[1:]:
            result = (result and v) if isinstance(node.op, ast.And) else (result or v)
        return result
    if isinstance(node, ast.Compare):
        left = _fold(node.left, lookup)
        for op, comp in zip(node.ops, node.comparators):
            if type(op) not in _CMP:
                raise _NoFold
            right = _fold(comp, lookup)
            if not _CMP[type(op)](left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.IfExp):
        return _fold(node.body if _fold(node.test, lookup) else node.orelse, lookup)
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.Constant):
                parts.append(str(v.value))
            elif isinstance(v, ast.FormattedValue):
                val = _fold(v.value, lookup)
                if not isinstance(val, _SCALARS):
                    raise _NoFold
                if v.conversion == ord("r"):
                    val = repr(val)
                elif v.conversion == ord("s"):
                    val = str(val)
                elif v.conversion == ord("a"):
                    val = ascii(val)
                spec = _fold(v.format_spec, lookup) if v.format_spec is not None else ""
                parts.append(format(val, spec))
            else:
                raise _NoFold
        return _check("".join(parts))
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id in _CALLS and not node.keywords:
            if lookup is not None:
                ok, _ = lookup(node.func.id)
                if ok:  # the builtin name is shadowed by a project constant
                    raise _NoFold
            args = [_fold(a, lookup) for a in node.args]
            for a in args:
                if isinstance(a, (list, tuple, set, dict)):
                    for item in (a.values() if isinstance(a, dict) else a):
                        if not isinstance(item, _SCALARS):
                            raise _NoFold
                elif not isinstance(a, _SCALARS):
                    raise _NoFold
            return _check(_CALLS[node.func.id](*args))
        raise _NoFold
    if isinstance(node, ast.Subscript):
        base = _fold(node.value, lookup)
        sl = node.slice
        if isinstance(sl, ast.Slice):
            lo = _fold(sl.lower, lookup) if sl.lower is not None else None
            hi = _fold(sl.upper, lookup) if sl.upper is not None else None
            st = _fold(sl.step, lookup) if sl.step is not None else None
            return _check(base[slice(lo, hi, st)])
        return _check(base[_fold(sl, lookup)])
    if isinstance(node, (ast.Name, ast.Attribute)) and lookup is not None:
        name = dotted(node)
        if name is not None:
            ok, value = lookup(name)
            if ok:
                return value
    raise _NoFold


def dotted(node):
    """``a.b.c`` for a Name/Attribute chain, else None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def fold(node, lookup=None):
    """Return ``(True, value)`` when ``node`` is a statically known constant.

    ``lookup(dotted_name) -> (ok, value)`` resolves names of already-folded
    project constants. Never raises and never executes target code.
    """
    if node is None:
        return False, None
    try:
        return True, _fold(node, lookup)
    except _NoFold:
        return False, None
    except RecursionError:
        return False, None
    except Exception:
        return False, None


def jsonable(value, depth=0):
    """Convert a folded value into something ``json.dumps`` accepts."""
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return repr(value)
        return value
    if isinstance(value, complex):
        return repr(value)
    if isinstance(value, bytes):
        return "b" + repr(value)[1:] if len(value) <= 200 else "<bytes len=%d>" % len(value)
    if depth > 6:
        return "<nested>"
    if isinstance(value, (list, tuple)):
        return [jsonable(v, depth + 1) for v in value]
    if isinstance(value, (set, frozenset)):
        try:
            return [jsonable(v, depth + 1) for v in sorted(value)]
        except TypeError:
            return sorted(repr(v) for v in value)
    if isinstance(value, dict):
        return {str(k): jsonable(v, depth + 1) for k, v in value.items()}
    return repr(value)

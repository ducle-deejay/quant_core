import ast
import copy
from functools import cache

import sympy
from sympy.core.function import AppliedUndef

from methodica.core.dsl.features import FEATURES
from methodica.core.dsl.grammar import tree_depth

LINEAR_FILTERS = ("ts_delta", "ts_mean", "ewma")
SCALE_OPERATORS = ("ts_std", "ewm_std")
ORDER_OPERATORS = {"ts_min": "ts_max", "ts_max": "ts_min"}

FEATURE_SYMBOLS = {name: sympy.Symbol(name, real=True) for name in FEATURES}
OPERATOR_FUNCTIONS = {name: sympy.Function(name, real=True) for name in (*LINEAR_FILTERS, *SCALE_OPERATORS, *ORDER_OPERATORS, "ts_corr")}


def _negation(node):
    return ast.UnaryOp(op=ast.USub(), operand=node)


def _push_negation(node):
    match node:
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            return operand
        case ast.BinOp(left=left, op=ast.Sub(), right=right):
            return ast.BinOp(left=right, op=ast.Sub(), right=left)
        case ast.BinOp(left=left, op=ast.Mult() | ast.Div() as op, right=right):
            return ast.BinOp(left=_push_negation(left), op=op, right=right)
        case _:
            return _negation(node)


def negate(tree):
    return ast.Expression(body=_push_negation(copy.deepcopy(tree.body)))


def _normal(expression):
    """Canonical rational form: sympy's expand and cancel apply commutativity, associativity, distributivity, inverses and cancellation."""
    return sympy.expand(sympy.cancel(sympy.expand(expression)))


def _affine_parts(argument):
    """Split argument into offset + scale * series, with series free of a numeric term and factor and its sign fixed."""
    offset, rest = _normal(argument).as_coeff_Add()
    scale, series = sympy.factor_terms(rest).as_coeff_Mul()
    series = _normal(series)
    if series.could_extract_minus_sign():
        return offset, -scale, _normal(-series)
    return offset, scale, series


def _is_linear_filter(expression):
    return isinstance(expression, AppliedUndef) and expression.func.__name__ in LINEAR_FILTERS


def _filter_step(expression):
    return expression.func.__name__, int(expression.args[1])


def _filter_commutation(name, window, series):
    """Nested linear filters commute, F(G(x)) = G(F(x)); a chain is ordered by (name, window) from the inside out."""
    if _is_linear_filter(series) and _filter_step(series) > (name, window):
        outer_name, outer_window = _filter_step(series)
        return OPERATOR_FUNCTIONS[outer_name](_filter_commutation(name, window, series.args[0]), outer_window)
    return OPERATOR_FUNCTIONS[name](series, window)


def _linearity(name, window, argument):
    """F(a*x + b*y + c) = a*F(x) + b*F(y) + F(c), where F(c) = c and ts_delta(c) = 0."""
    result = sympy.Integer(0)
    for term in sympy.Add.make_args(_normal(argument)):
        coefficient, series = term.as_coeff_Mul()
        if series == 1:
            result += 0 if name == "ts_delta" else coefficient
        else:
            result += coefficient * _filter_commutation(name, window, series)
    return result


def _translation_and_sign_invariance(name, window, argument):
    """S(c + a*x) = |a| * S(x), and S(c) = 0."""
    _, scale, series = _affine_parts(argument)
    return abs(scale) * OPERATOR_FUNCTIONS[name](series, window) if scale != 0 else sympy.Integer(0)


def _order_symmetry(name, window, argument):
    """M(c + a*x) = c + a*M(x) for a > 0, and ts_min(-x) = -ts_max(x)."""
    offset, scale, series = _affine_parts(argument)
    if scale == 0:
        return offset
    return offset + scale * OPERATOR_FUNCTIONS[name if scale > 0 else ORDER_OPERATORS[name]](series, window)


def _correlation_invariance(window, left, right):
    """corr(c + a*x, d + b*y) = sign(a*b) * corr(x, y), corr(x, y) = corr(y, x), corr(x, x) = 1, and corr(c, y) = 0."""
    _, left_scale, x = _affine_parts(left)
    _, right_scale, y = _affine_parts(right)
    if left_scale == 0 or right_scale == 0:
        return sympy.Integer(0)
    sign = sympy.sign(left_scale * right_scale)
    if x == y:
        return sign
    first, second = sorted((x, y), key=sympy.srepr)
    return sign * OPERATOR_FUNCTIONS["ts_corr"](first, second, window)


WINDOW_LAWS = {
    **dict.fromkeys(LINEAR_FILTERS, _linearity),
    **dict.fromkeys(SCALE_OPERATORS, _translation_and_sign_invariance),
    **dict.fromkeys(ORDER_OPERATORS, _order_symmetry),
}


def _to_sympy(node):
    match node:
        case ast.Name(id=name):
            return FEATURE_SYMBOLS[name]
        case ast.Constant(value=value):
            return sympy.nsimplify(value)
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            return -_to_sympy(operand)
        case ast.BinOp(left=left, op=ast.Add(), right=right):
            return _to_sympy(left) + _to_sympy(right)
        case ast.BinOp(left=left, op=ast.Sub(), right=right):
            return _to_sympy(left) - _to_sympy(right)
        case ast.BinOp(left=left, op=ast.Mult(), right=right):
            return _to_sympy(left) * _to_sympy(right)
        case ast.BinOp(left=left, op=ast.Div(), right=right):
            return _to_sympy(left) / _to_sympy(right)
        case ast.Call(func=ast.Name(id="abs"), args=[operand]):
            # sympy.Abs on real values applies abs(-x) = abs(x), abs(abs(x)) = abs(x) and abs(x)**2 = x**2.
            return sympy.Abs(_to_sympy(operand))
        case ast.Call(func=ast.Name(id="ts_corr"), args=[left, right, ast.Constant(value=window)]):
            return _correlation_invariance(window, _to_sympy(left), _to_sympy(right))
        case ast.Call(func=ast.Name(id=name), args=[operand, ast.Constant(value=window)]) if name in WINDOW_LAWS:
            return WINDOW_LAWS[name](name, window, _to_sympy(operand))
    raise ValueError(f"Unsupported syntax: {ast.unparse(node)}")


@cache
def _canonical(expression):
    canonical = _normal(_to_sympy(ast.parse(expression, mode="eval").body))
    if canonical.has(sympy.zoo, sympy.nan, sympy.oo, -sympy.oo):
        raise ValueError(f"Undefined expression, it divides by an expression equal to zero: {expression}")
    return canonical


def _merge_filters(expression):
    """Linearity read backwards, a*F(x) + b*F(y) = F(a*x + b*y), so a sum of filtered terms prints as one filter."""
    groups, rest = {}, []
    for term in sympy.Add.make_args(expression):
        coefficient, series = term.as_coeff_Mul()
        if _is_linear_filter(series):
            groups.setdefault(_filter_step(series), []).append((term, coefficient * series.args[0]))
        else:
            rest.append(term)
    merged = [terms[0][0] if len(terms) == 1 else OPERATOR_FUNCTIONS[name](sympy.Add(*(inner for _, inner in terms)), window) for (name, window), terms in groups.items()]
    return sympy.Add(*rest, *merged)


def _number_syntax(number):
    value = int(number) if number.is_Integer else float(number)
    return _negation(ast.Constant(value=-value)) if value < 0 else ast.Constant(value=value)


def _chain(op, operands):
    node = operands[0]
    for operand in operands[1:]:
        node = ast.BinOp(left=node, op=op(), right=operand)
    return node


def _sum_syntax(terms):
    terms = sorted(terms, key=lambda term: term.could_extract_minus_sign())
    node = _syntax(terms[0])
    for term in terms[1:]:
        negative = term.could_extract_minus_sign()
        node = ast.BinOp(left=node, op=ast.Sub() if negative else ast.Add(), right=_syntax(-term if negative else term))
    return node


def _product_syntax(expression):
    coefficient, factors = expression.as_coeff_mul()
    repeated = [factor.base if factor.is_Pow else factor for factor in factors for _ in range(int(factor.exp) if factor.is_Pow else 1)]
    product = _chain(ast.Mult, [_syntax(factor) for factor in repeated])
    if coefficient == 1:
        return product
    if coefficient == -1:
        return _negation(product)
    return ast.BinOp(left=_number_syntax(coefficient), op=ast.Mult(), right=product)


def _syntax(expression):
    if expression.is_Number:
        return _number_syntax(expression)
    if expression.is_Add:
        expression = _merge_filters(expression)
    numerator, denominator = sympy.fraction(sympy.together(expression))
    if denominator != 1:
        return ast.BinOp(left=_syntax(numerator), op=ast.Div(), right=_syntax(denominator))
    if numerator.is_Symbol:
        return ast.Name(id=numerator.name)
    if numerator.is_Add:
        return _sum_syntax(list(numerator.args))
    if numerator.is_Mul or numerator.is_Pow:
        return _product_syntax(numerator)
    if isinstance(numerator, sympy.Abs):
        return ast.Call(func=ast.Name(id="abs"), args=[_syntax(numerator.args[0])], keywords=[])
    *series, window = numerator.args
    return ast.Call(func=ast.Name(id=numerator.func.__name__), args=[*map(_syntax, series), ast.Constant(value=int(window))], keywords=[])


@cache
def simplify(expression):
    """The canonical form: every expression equal to this one under the algebraic laws simplifies to the same DSL source."""
    return ast.unparse(_syntax(_canonical(expression)))


def is_constant(expression):
    return _canonical(expression).is_number


def dedup_key(expression):
    """Key shared by expressions that differ only by a constant offset, a constant factor or sign."""
    _, _, series = _affine_parts(_canonical(expression))
    return sympy.srepr(series)


def depth(expression):
    return tree_depth(ast.parse(simplify(expression), mode="eval"))

import ast

from deap import gp

from methodica.core.dsl.types import CONSTANTS, OPERATOR_TYPES, RESULT_TYPE, SERIES, WINDOW


class Series:
    pass


class Window:
    pass


DEAP_TYPES = {SERIES: Series, WINDOW: Window}

ARITHMETIC = {
    "+": ("add", ast.Add),
    "-": ("sub", ast.Sub),
    "*": ("mul", ast.Mult),
    "/": ("div", ast.Div),
}


def deap_name(operator_name):
    return ARITHMETIC[operator_name][0] if operator_name in ARITHMETIC else operator_name


def dsl_operator_name(name):
    return next((operator_name for operator_name, (deap, _) in ARITHMETIC.items() if deap == name), name)


def _check_type(name, actual, expected):
    if actual != expected:
        raise TypeError(f"{name} has type {actual}, expected {expected}")


def _constant(value, expected, pset):
    if not CONSTANTS[expected](value):
        raise TypeError(f"{value} is not a {expected} constant")
    if expected == WINDOW:
        node = pset.mapping["window"]()
        node.value = value
        return node
    return gp.Terminal(value, False, DEAP_TYPES[expected])


def to_tree(expression, pset):
    nodes = []

    def visit(node, expected):
        match node:
            case ast.BinOp(left=left, op=op, right=right):
                operator_name = next(operator_name for operator_name, (_, syntax) in ARITHMETIC.items() if isinstance(op, syntax))
                visit_operator(operator_name, [left, right], expected)
            case ast.UnaryOp(op=ast.USub(), operand=operand):
                visit_operator("neg", [operand], expected)
            case ast.Call(func=ast.Name(id=operator_name), args=args):
                visit_operator(operator_name, args, expected)
            case ast.Name(id=name):
                _check_type(name, SERIES, expected)
                nodes.append(pset.mapping[name])
            case ast.Constant(value=value):
                nodes.append(_constant(value, expected, pset))
            case _:
                raise ValueError(f"Unsupported syntax: {ast.unparse(node)}")

    def visit_operator(operator_name, args, expected):
        argument_types, result_type = OPERATOR_TYPES[operator_name]
        _check_type(operator_name, result_type, expected)
        nodes.append(pset.mapping[deap_name(operator_name)])
        for arg, argument_type in zip(args, argument_types, strict=True):
            visit(arg, argument_type)

    visit(ast.parse(expression, mode="eval").body, RESULT_TYPE)
    return gp.PrimitiveTree(nodes)


def _to_syntax(node, args):
    if isinstance(node, gp.Terminal):
        return ast.Name(id=node.value) if isinstance(node.value, str) else ast.Constant(value=node.value)
    operator_name = dsl_operator_name(node.name)
    if operator_name in ARITHMETIC:
        return ast.BinOp(left=args[0], op=ARITHMETIC[operator_name][1](), right=args[1])
    if operator_name == "neg":
        return ast.UnaryOp(op=ast.USub(), operand=args[0])
    return ast.Call(func=ast.Name(id=operator_name), args=args, keywords=[])


def to_expression(tree):
    def build(index):
        node = tree[index]
        index += 1
        args = []
        for _ in range(node.arity):
            arg, index = build(index)
            args.append(arg)
        return _to_syntax(node, args), index

    return ast.unparse(build(0)[0])

import ast

SERIES = "series"
WINDOW = "window"

RESULT_TYPE = SERIES

OPERATOR_TYPES = {
    "+": ((SERIES, SERIES), SERIES),
    "-": ((SERIES, SERIES), SERIES),
    "*": ((SERIES, SERIES), SERIES),
    "/": ((SERIES, SERIES), SERIES),
    "neg": ((SERIES,), SERIES),
    "abs": ((SERIES,), SERIES),
    "ts_delta": ((SERIES, WINDOW), SERIES),
    "ts_mean": ((SERIES, WINDOW), SERIES),
    "ts_std": ((SERIES, WINDOW), SERIES),
    "ts_min": ((SERIES, WINDOW), SERIES),
    "ts_max": ((SERIES, WINDOW), SERIES),
    "ts_corr": ((SERIES, SERIES, WINDOW), SERIES),
    "ewma": ((SERIES, WINDOW), SERIES),
    "ewm_std": ((SERIES, WINDOW), SERIES),
}

ARITHMETIC_SYMBOLS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}


def is_window(value):
    return type(value) is int and value > 0


def is_number(value):
    return type(value) in (int, float)


CONSTANTS = {
    WINDOW: is_window,
    SERIES: is_number,
}


def operator_and_arguments(node):
    match node:
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            return "neg", [operand]
        case ast.BinOp(left=left, op=op, right=right):
            return ARITHMETIC_SYMBOLS[type(op)], [left, right]
        case ast.Call(func=ast.Name(id=operator_name), args=args):
            return operator_name, args
        case _:
            raise ValueError(f"Unsupported syntax: {ast.unparse(node)}")


def check_types(node, expected=RESULT_TYPE):
    match node:
        case ast.Name():
            actual = SERIES
        case ast.Constant(value=value):
            if not CONSTANTS[expected](value):
                raise TypeError(f"{value!r} is not a {expected} constant")
            return
        case _:
            operator_name, args = operator_and_arguments(node)
            argument_types, actual = OPERATOR_TYPES[operator_name]
            if len(args) != len(argument_types):
                raise TypeError(f"{operator_name} takes {len(argument_types)} arguments, got {len(args)}")
            for arg, argument_type in zip(args, argument_types):
                check_types(arg, argument_type)
    if actual != expected:
        raise TypeError(f"{ast.unparse(node)} has type {actual}, expected {expected}")

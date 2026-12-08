import ast

from methodica.core.dsl.types import OPERATOR_TYPES, SERIES

BINARY_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div)


def check_syntax(node, names, functions):
    match node:
        case ast.BinOp(left=left, op=op, right=right) if isinstance(op, BINARY_OPS):
            check_syntax(left, names, functions)
            check_syntax(right, names, functions)
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            check_syntax(operand, names, functions)
        case ast.Constant(value=value) if type(value) in (int, float):
            pass
        case ast.Name(id=name):
            if name not in names:
                raise ValueError(f"Unknown name: {name}")
        case ast.Call(func=ast.Name(id=name), args=args, keywords=[]):
            if name not in functions:
                raise ValueError(f"Unknown function: {name}")
            for arg in args:
                check_syntax(arg, names, functions)
        case _:
            raise ValueError(f"Unsupported syntax: {ast.unparse(node)}")


def _arithmetic_operands(node):
    match node:
        case ast.BinOp(left=left, right=right):
            return _arithmetic_operands(left) + _arithmetic_operands(right)
        case ast.UnaryOp(operand=operand):
            return _arithmetic_operands(operand)
        case _:
            return [node]


def tree_depth(node):
    """Each operator call is one level; a block of + - * / is one level when it combines two or more non-constant operands."""
    match node:
        case ast.Expression(body=body):
            return tree_depth(body)
        case ast.BinOp() | ast.UnaryOp():
            operands = [operand for operand in _arithmetic_operands(node) if not isinstance(operand, ast.Constant)]
            return int(len(operands) >= 2) + max((tree_depth(operand) for operand in operands), default=0)
        case ast.Call(func=ast.Name(id=operator_name), args=args):
            argument_types, _ = OPERATOR_TYPES[operator_name]
            return 1 + max(tree_depth(arg) for arg, argument_type in zip(args, argument_types) if argument_type == SERIES)
        case _:
            return 0

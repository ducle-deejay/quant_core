import ast

import pandas as pd

from methodica.core.dsl.features import FEATURES
from methodica.core.dsl.grammar import check_syntax
from methodica.core.dsl.operators import OPERATORS, divide


class _ProtectedDivision(ast.NodeTransformer):
    def visit_BinOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, ast.Div):
            return ast.Call(func=ast.Name(id="divide", ctx=ast.Load()), args=[node.left, node.right], keywords=[])
        return node


def compute(expression: str, data: pd.DataFrame) -> pd.Series:
    tree = ast.parse(expression, mode="eval")
    check_syntax(tree.body, FEATURES, OPERATORS)
    missing = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id in FEATURES} - set(data.columns)
    if missing:
        raise ValueError(f"Missing column: {', '.join(sorted(missing))}")
    namespace = {**OPERATORS, "divide": divide, **{name: data[name] for name in FEATURES if name in data.columns}}
    tree = ast.fix_missing_locations(_ProtectedDivision().visit(tree))
    result = eval(compile(tree, "<dsl>", "eval"), {"__builtins__": {}}, namespace)
    return result if isinstance(result, pd.Series) else pd.Series(result, index=data.index)

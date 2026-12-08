import ast

from methodica.core.dsl.features import FEATURES
from methodica.core.dsl.grammar import check_syntax
from methodica.core.dsl.operators import OPERATORS
from methodica.core.dsl.rewriter import is_constant
from methodica.core.dsl.types import check_types


def validate(alpha):
    tree = ast.parse(alpha, mode="eval")
    check_syntax(tree.body, FEATURES, OPERATORS)
    check_types(tree.body)
    if is_constant(alpha):
        raise ValueError(f"Constant expression: {alpha}")

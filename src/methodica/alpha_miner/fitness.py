import ast

import numpy as np

from methodica.core.dsl.grammar import check_syntax
from methodica.core.dsl.rewriter import depth
from methodica.core.metrics import directional_accuracy, ic, ic_ir, ic_tstat, rank_ic, residual_tstat, turnover


def _ic(alpha, signal, fwd_ret, horizon, pool):
    return ic(signal, fwd_ret)


def _rank_ic(alpha, signal, fwd_ret, horizon, pool):
    return rank_ic(signal, fwd_ret)


def _ic_tstat(alpha, signal, fwd_ret, horizon, pool):
    return ic_tstat(signal, fwd_ret, horizon)


def _residual_tstat(alpha, signal, fwd_ret, horizon, pool):
    return residual_tstat(signal, fwd_ret, horizon, pool)


def _directional_accuracy(alpha, signal, fwd_ret, horizon, pool):
    return directional_accuracy(signal, fwd_ret)


def _ic_ir(alpha, signal, fwd_ret, horizon, pool):
    return ic_ir(signal, fwd_ret)


def _turnover(alpha, signal, fwd_ret, horizon, pool):
    return turnover(signal)


def _depth(alpha, signal, fwd_ret, horizon, pool):
    return depth(alpha)


METRICS = {
    "ic": _ic,
    "rank_ic": _rank_ic,
    "ic_tstat": _ic_tstat,
    "residual_tstat": _residual_tstat,
    "directional_accuracy": _directional_accuracy,
    "ic_ir": _ic_ir,
    "turnover": _turnover,
    "depth": _depth,
}

FUNCTIONS = {"abs": abs}


def compile_fitness(expression, fit_signal, fwd_ret, horizon, pool=None):
    tree = ast.parse(expression, mode="eval")
    check_syntax(tree.body, METRICS, FUNCTIONS)
    used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id in METRICS}
    code = compile(tree, "<fitness>", "eval")

    def fitness(alpha):
        with np.errstate(all="ignore"):
            signal = fit_signal(alpha)
            values = {name: METRICS[name](alpha, signal, fwd_ret, horizon, pool) for name in used}
            value = eval(code, {"__builtins__": {}}, {**FUNCTIONS, **values})
        return float(value) if np.isfinite(value) else 0.0

    return fitness

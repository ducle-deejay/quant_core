import ast
import random
import warnings

import numpy as np
import pandas as pd

from methodica.alpha_miner.adapter import to_expression, to_tree
from methodica.alpha_miner.genetic_operators import crossover, mutate, random_tree
from methodica.core.dsl.rewriter import canonical_form
from methodica.core.dsl.validator import validate
from methodica.core.metrics import deflated_sharpe, luck_sharpe, period_sharpe


def _valid_canonical_tree(expression, pset):
    try:
        validate(expression)
    except (ValueError, TypeError):
        return None
    canonical_expression = ast.unparse(canonical_form(ast.parse(expression, mode="eval")))
    return to_tree(canonical_expression, pset)


def _fill(trees, size, new_expression, pset):
    by_expression = {to_expression(tree): tree for tree in trees}
    for _ in range(size * 10):
        if len(by_expression) >= size:
            break
        tree = _valid_canonical_tree(new_expression(), pset)
        if tree is not None:
            by_expression.setdefault(to_expression(tree), tree)
    return list(by_expression.values())


def _rank(trees, scores):
    return sorted(trees, key=lambda tree: scores[to_expression(tree)], reverse=True)


def initialize_population(seeds, size, pset, max_depth):
    seed_trees = [tree for tree in (_valid_canonical_tree(expression, pset) for expression in seeds) if tree is not None]
    return _fill(seed_trees, size, lambda: to_expression(random_tree(pset, pset.ret, max_depth)), pset)


def evaluate(trees, scores, fitness):
    for tree in trees:
        expression = to_expression(tree)
        if expression not in scores:
            scores[expression] = fitness(expression)


def select_tournament(trees, scores, tournament_size):
    contestants = random.choices(trees, k=tournament_size)
    return max(contestants, key=lambda tree: scores[to_expression(tree)])


def _standardized_columns(expressions, niche_signal):
    values = np.column_stack([np.asarray(niche_signal(expression), dtype=float) for expression in expressions])
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        values = (values - np.nanmean(values, axis=0)) / np.nanstd(values, axis=0)
    return np.nan_to_num(values)


def shared_scores(trees, scores, niche_signal, niche_radius):
    expressions = [to_expression(tree) for tree in trees]
    values = _standardized_columns(expressions, niche_signal)
    similarity = np.abs(values.T @ values) / len(values)
    np.fill_diagonal(similarity, 1.0)
    niche_counts = np.clip(1 - (1 - similarity) / niche_radius, 0, None).sum(axis=1)
    return {expression: scores[expression] / niche_count for expression, niche_count in zip(expressions, niche_counts)}


def next_generation(trees, scores, size, pset, max_depth, tournament_size, elite_size, selection_scores):
    def breed():
        if random.random() < 0.5:
            parent_a = select_tournament(trees, selection_scores, tournament_size)
            parent_b = select_tournament(trees, selection_scores, tournament_size)
            return to_expression(crossover(parent_a, parent_b, max_depth))
        return to_expression(mutate(select_tournament(trees, selection_scores, tournament_size), pset, max_depth))

    return _fill(_rank(trees, scores)[:elite_size], size, breed, pset)


def group_representatives(expressions, niche_signal, niche_radius):
    values = _standardized_columns(expressions, niche_signal)
    representatives = []
    for column, column_values in enumerate(values.T):
        if all(abs(column_values @ values[:, other]) / len(values) < 1 - niche_radius for other in representatives):
            representatives.append(column)
    return [expressions[column] for column in representatives]


def hall_of_fame(scores, niche_signal, niche_radius, strategy_returns, confidence=0.95):
    ranked = [expression for expression, score in sorted(scores.items(), key=lambda item: item[1], reverse=True) if score > 0]
    representatives = group_representatives(ranked, niche_signal, niche_radius)
    returns = {expression: strategy_returns(expression) for expression in representatives}
    luck = luck_sharpe([period_sharpe(series) for series in returns.values()])
    rows = [(expression, scores[expression], deflated_sharpe(series, luck)) for expression, series in returns.items()]
    table = pd.DataFrame(rows, columns=["expression", "fitness", "deflated_sharpe"])
    return table[table.deflated_sharpe >= confidence].reset_index(drop=True)


def evolve(fitness, pset, seeds=(), population_size=100, max_depth=3, seed=0, tournament_size=3, elite_size=2, generations=20, niche_signal=None, niche_radius=0.3):
    random.seed(seed)
    scores = {}

    trees = initialize_population(seeds, population_size, pset, max_depth)
    evaluate(trees, scores, fitness)
    for _ in range(generations):
        selection_scores = shared_scores(trees, scores, niche_signal, niche_radius) if niche_signal else scores
        trees = next_generation(trees, scores, population_size, pset, max_depth, tournament_size, elite_size, selection_scores)
        evaluate(trees, scores, fitness)

    return scores

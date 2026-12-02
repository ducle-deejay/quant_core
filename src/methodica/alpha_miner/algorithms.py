import logging
import random
import time
import warnings
from collections import Counter

import numpy as np
import pandas as pd

from methodica.alpha_miner.adapter import to_expression, to_tree
from methodica.alpha_miner.genetic_operators import crossover, mutate, random_tree
from methodica.core.dsl.rewriter import dedup_key, simplify
from methodica.core.dsl.validator import validate
from methodica.core.metrics import deflated_sharpe, expected_max_sharpe, sharpe_per_period

logger = logging.getLogger(__name__)


def _simplified_tree(expression, pset):
    try:
        validate(expression)
    except (ValueError, TypeError):
        return None
    return to_tree(simplify(expression), pset)


def _fill(trees, size, new_expression, pset, seen):
    """Population of distinct alphas and rejection counts; an alpha seen earlier in the run reuses its first tree, so it is scored once."""
    population = {}
    for tree in trees:
        key = dedup_key(to_expression(tree))
        population[key] = seen.setdefault(key, tree)
    counts = Counter(rejected_invalid=0, rejected_duplicate=0)
    for _ in range(size * 10):
        if len(population) >= size:
            break
        tree = _simplified_tree(new_expression(), pset)
        if tree is None:
            counts["rejected_invalid"] += 1
            continue
        key = dedup_key(to_expression(tree))
        if key in population:
            counts["rejected_duplicate"] += 1
            continue
        population[key] = seen.setdefault(key, tree)
    return list(population.values()), counts


def _rank(trees, scores):
    return sorted(trees, key=lambda tree: scores[to_expression(tree)], reverse=True)


def initialize_population(seeds, size, pset, max_depth, seen):
    seed_trees = [tree for tree in (_simplified_tree(expression, pset) for expression in seeds) if tree is not None]
    return _fill(seed_trees, size, lambda: to_expression(random_tree(pset, pset.ret, max_depth)), pset, seen)


def evaluate(trees, scores, fitness):
    """Score alphas not scored yet, a non-finite fitness counting as 0; returns the new alphas and the undefined fitness count."""
    new_alphas = fitness_undefined = 0
    for tree in trees:
        expression = to_expression(tree)
        if expression in scores:
            continue
        try:
            value = fitness(expression)
        except Exception:
            logger.exception('fitness_failed expression="%s"', expression)
            raise
        if not np.isfinite(value):
            fitness_undefined += 1
            value = 0.0
        scores[expression] = value
        new_alphas += 1
        logger.debug('alpha_scored fitness=%.4f expression="%s"', value, expression)
    return new_alphas, fitness_undefined


def select_tournament(trees, scores, tournament_size):
    contestants = random.choices(trees, k=tournament_size)
    return max(contestants, key=lambda tree: scores[to_expression(tree)])


def _standardized_columns(expressions, sampled_signal):
    values = np.column_stack([np.asarray(sampled_signal(expression), dtype=float) for expression in expressions])
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        values = (values - np.nanmean(values, axis=0)) / np.nanstd(values, axis=0)
    return np.nan_to_num(values)


def shared_fitness(trees, scores, sampled_signal, max_correlation):
    expressions = [to_expression(tree) for tree in trees]
    values = _standardized_columns(expressions, sampled_signal)
    similarity = np.abs(values.T @ values) / len(values)
    np.fill_diagonal(similarity, 1.0)
    niche_counts = np.clip(1 - (1 - similarity) / (1 - max_correlation), 0, None).sum(axis=1)
    return {expression: scores[expression] / niche_count for expression, niche_count in zip(expressions, niche_counts)}


def next_generation(trees, scores, size, pset, max_depth, tournament_size, elite_size, selection_fitness, seen):
    def breed():
        if random.random() < 0.5:
            parent_a = select_tournament(trees, selection_fitness, tournament_size)
            parent_b = select_tournament(trees, selection_fitness, tournament_size)
            return to_expression(crossover(parent_a, parent_b, max_depth))
        return to_expression(mutate(select_tournament(trees, selection_fitness, tournament_size), pset, max_depth))

    return _fill(_rank(trees, scores)[:elite_size], size, breed, pset, seen)


def best_per_cluster(expressions, sampled_signal, max_correlation):
    values = _standardized_columns(expressions, sampled_signal)
    cluster_bests = []
    for column, column_values in enumerate(values.T):
        if all(abs(column_values @ values[:, other]) / len(values) < max_correlation for other in cluster_bests):
            cluster_bests.append(column)
    return [expressions[column] for column in cluster_bests]


def hall_of_fame(scores, sampled_signal, max_correlation, residual_returns, min_deflated_sharpe=0.95):
    started = time.monotonic()
    ranked = [expression for expression, score in sorted(scores.items(), key=lambda item: item[1], reverse=True) if score > 0]
    cluster_bests = best_per_cluster(ranked, sampled_signal, max_correlation)
    logger.info("hall_of_fame_started candidates=%d clusters=%d", len(ranked), len(cluster_bests))
    returns = {expression: residual_returns(expression) for expression in cluster_bests}
    expected_max = expected_max_sharpe([sharpe_per_period(series) for series in returns.values()])
    rows = [(expression, scores[expression], deflated_sharpe(series * (np.sign(series.mean()) or 1.0), expected_max)) for expression, series in returns.items()]
    table = pd.DataFrame(rows, columns=["expression", "fitness", "deflated_sharpe"])
    accepted = table[table.deflated_sharpe >= min_deflated_sharpe].reset_index(drop=True)
    logger.info(
        "hall_of_fame_done clusters=%d expected_max_sharpe_per_period=%.4f best_deflated_sharpe=%.4f min_deflated_sharpe=%.2f accepted=%d elapsed_s=%.1f",
        len(cluster_bests), expected_max, table.deflated_sharpe.max(), min_deflated_sharpe, len(accepted), time.monotonic() - started,
    )
    return accepted


def evolve(fitness, pset, seeds=(), population_size=100, max_depth=3, seed=0, tournament_size=3, elite_size=2, generations=20, sampled_signal=None, max_correlation=0.7):
    random.seed(seed)
    started = time.monotonic()
    scores = {}
    seen = {}
    best = None

    for generation in range(generations + 1):
        if generation == 0:
            trees, counts = initialize_population(seeds, population_size, pset, max_depth, seen)
        else:
            selection_fitness = shared_fitness(trees, scores, sampled_signal, max_correlation) if sampled_signal else scores
            trees, counts = next_generation(trees, scores, population_size, pset, max_depth, tournament_size, elite_size, selection_fitness, seen)
        new_alphas, fitness_undefined = evaluate(trees, scores, fitness)
        if len(trees) < population_size:
            logger.warning("population_underfilled generation=%d size=%d target=%d", generation, len(trees), population_size)
        leader = max(scores, key=scores.get)
        elapsed = time.monotonic() - started
        logger.info(
            "generation_done generation=%d/%d population=%d new_alphas=%d reused_alphas=%d rejected_invalid=%d rejected_duplicate=%d alphas_tried=%d fitness_undefined=%d best_fitness=%.4f elapsed_s=%.1f",
            generation, generations, len(trees), new_alphas, len(trees) - new_alphas, counts["rejected_invalid"], counts["rejected_duplicate"], len(scores), fitness_undefined, scores[leader], elapsed,
        )
        if leader != best:
            best = leader
            logger.info('best_improved generation=%d fitness=%.4f expression="%s"', generation, scores[best], best)

    return scores

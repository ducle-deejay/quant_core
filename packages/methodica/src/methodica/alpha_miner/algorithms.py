import logging
import random
from collections import Counter

import numpy as np

from methodica.alpha_miner.adapter import to_alpha, to_tree
from methodica.alpha_miner.genetic_operators import crossover, mutate, random_tree
from methodica.core.dsl.rewriter import dedup_key, simplify
from methodica.core.dsl.validator import validate

logger = logging.getLogger(__name__)


def _simplified_tree(alpha, pset):
    try:
        validate(alpha)
    except (ValueError, TypeError):
        return None
    return to_tree(simplify(alpha), pset)


def _fill(trees, size, new_alpha, pset, seen):
    """Population of distinct alphas and rejection counts; an alpha seen earlier in the run reuses its first tree, so it is scored once."""
    population = {}
    for tree in trees:
        key = dedup_key(to_alpha(tree))
        population[key] = seen.setdefault(key, tree)
    counts = Counter(rejected_invalid=0, rejected_duplicate=0)
    for _ in range(size * 10):
        if len(population) >= size:
            break
        tree = _simplified_tree(new_alpha(), pset)
        if tree is None:
            counts["rejected_invalid"] += 1
            continue
        key = dedup_key(to_alpha(tree))
        if key in population:
            counts["rejected_duplicate"] += 1
            continue
        population[key] = seen.setdefault(key, tree)
    return list(population.values()), counts


def _rank(trees, fitness_by_alpha):
    return sorted(trees, key=lambda tree: fitness_by_alpha[to_alpha(tree)], reverse=True)


def initialize_population(seeds, size, pset, max_depth, seen):
    seed_trees = [tree for tree in (_simplified_tree(alpha, pset) for alpha in seeds) if tree is not None]
    return _fill(seed_trees, size, lambda: to_alpha(random_tree(pset, pset.ret, max_depth)), pset, seen)


def evaluate(trees, fitness_by_alpha, fitness):
    """Score alphas not scored yet, a non-finite fitness counting as 0; returns the new alphas and the undefined fitness count."""
    new_alphas = fitness_undefined = 0
    for tree in trees:
        alpha = to_alpha(tree)
        if alpha in fitness_by_alpha:
            continue
        try:
            value = fitness(alpha)
        except Exception:
            logger.exception('fitness_failed alpha="%s"', alpha)
            raise
        if not np.isfinite(value):
            fitness_undefined += 1
            value = 0.0
        fitness_by_alpha[alpha] = value
        new_alphas += 1
        logger.debug('alpha_scored fitness=%.4f alpha="%s"', value, alpha)
    return new_alphas, fitness_undefined


def select_tournament(trees, fitness_by_alpha, tournament_size):
    contestants = random.choices(trees, k=tournament_size)
    return max(contestants, key=lambda tree: fitness_by_alpha[to_alpha(tree)])


def next_generation(trees, fitness_by_alpha, size, pset, max_depth, tournament_size, elite_size, seen):
    def breed():
        if random.random() < 0.5:
            parent_a = select_tournament(trees, fitness_by_alpha, tournament_size)
            parent_b = select_tournament(trees, fitness_by_alpha, tournament_size)
            return to_alpha(crossover(parent_a, parent_b, max_depth))
        return to_alpha(mutate(select_tournament(trees, fitness_by_alpha, tournament_size), pset, max_depth))

    return _fill(_rank(trees, fitness_by_alpha)[:elite_size], size, breed, pset, seen)


def evolve(fitness, pset, seeds=(), population_size=100, max_depth=3, random_seed=0, tournament_size=3, elite_size=2, generations=20):
    random.seed(random_seed)
    fitness_by_alpha = {}
    seen = {}
    best = None

    for generation in range(generations + 1):
        if generation == 0:
            trees, counts = initialize_population(seeds, population_size, pset, max_depth, seen)
        else:
            trees, counts = next_generation(trees, fitness_by_alpha, population_size, pset, max_depth, tournament_size, elite_size, seen)
        new_alphas, fitness_undefined = evaluate(trees, fitness_by_alpha, fitness)
        if len(trees) < population_size:
            logger.warning("population_underfilled generation=%d size=%d target=%d", generation, len(trees), population_size)
        leader = max(fitness_by_alpha, key=fitness_by_alpha.get)
        logger.info(
            "generation_done generation=%d/%d population=%d new_alphas=%d reused_alphas=%d rejected_invalid=%d rejected_duplicate=%d alphas_tested=%d fitness_undefined=%d best_fitness=%.4f",
            generation, generations, len(trees), new_alphas, len(trees) - new_alphas, counts["rejected_invalid"], counts["rejected_duplicate"], len(fitness_by_alpha), fitness_undefined, fitness_by_alpha[leader],
        )
        if leader != best:
            best = leader
            logger.info('best_improved generation=%d fitness=%.4f alpha="%s"', generation, fitness_by_alpha[best], best)

    return fitness_by_alpha

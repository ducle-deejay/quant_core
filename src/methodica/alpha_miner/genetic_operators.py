import copy
import random

from deap import gp

from methodica.alpha_miner.adapter import to_expression
from methodica.core.dsl.rewriter import depth


def random_tree(pset, type_, max_depth):
    nodes = []

    def grow(node_type, depth):
        primitives, terminals = pset.primitives[node_type], pset.terminals[node_type]
        terminal_ratio = len(terminals) / (len(terminals) + len(primitives))
        if not primitives or depth >= max_depth or (depth > 0 and random.random() < terminal_ratio):
            terminal = random.choice(terminals)
            nodes.append(terminal() if isinstance(terminal, gp.MetaEphemeral) else terminal)
        else:
            primitive = random.choice(primitives)
            nodes.append(primitive)
            for argument_type in primitive.args:
                grow(argument_type, depth + 1)

    grow(type_, 0)
    return gp.PrimitiveTree(nodes)


def _limit_depth(child, parent, max_depth):
    try:
        acceptable = depth(to_expression(child)) <= max(max_depth, depth(to_expression(parent)))
    except ValueError:
        acceptable = False
    return child if acceptable else copy.deepcopy(parent)


def crossover(receiver, donor, max_depth):
    child, _ = gp.cxOnePoint(copy.deepcopy(receiver), copy.deepcopy(donor))
    return _limit_depth(child, receiver, max_depth)


def mutate(tree, pset, max_depth):
    child = copy.deepcopy(tree)
    if random.random() < 0.5:
        (child,) = gp.mutUniform(child, expr=lambda pset, type_: random_tree(pset, type_, random.randrange(max_depth)), pset=pset)
    else:
        (child,) = gp.mutNodeReplacement(child, pset=pset)
    return _limit_depth(child, tree, max_depth)

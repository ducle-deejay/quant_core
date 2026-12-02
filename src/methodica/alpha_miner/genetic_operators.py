import copy
import random
from collections import defaultdict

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


def _one_point_crossover(receiver, donor):
    """gp.cxOnePoint picks the node type from a set of classes, whose order differs between processes (deap/gp.py); this picks it from a sorted list."""
    receiver_nodes, donor_nodes = defaultdict(list), defaultdict(list)
    for index, node in enumerate(receiver[1:], 1):
        receiver_nodes[node.ret].append(index)
    for index, node in enumerate(donor[1:], 1):
        donor_nodes[node.ret].append(index)
    types = sorted(receiver_nodes.keys() & donor_nodes.keys(), key=lambda type_: type_.__name__)
    if not types:
        return receiver
    type_ = random.choice(types)
    receiver_subtree = receiver.searchSubtree(random.choice(receiver_nodes[type_]))
    donor_subtree = donor.searchSubtree(random.choice(donor_nodes[type_]))
    receiver[receiver_subtree] = donor[donor_subtree]
    return receiver


def crossover(receiver, donor, max_depth):
    child = _one_point_crossover(copy.deepcopy(receiver), copy.deepcopy(donor))
    return _limit_depth(child, receiver, max_depth)


def mutate(tree, pset, max_depth):
    child = copy.deepcopy(tree)
    if random.random() < 0.5:
        (child,) = gp.mutUniform(child, expr=lambda pset, type_: random_tree(pset, type_, random.randrange(max_depth)), pset=pset)
    else:
        (child,) = gp.mutNodeReplacement(child, pset=pset)
    return _limit_depth(child, tree, max_depth)

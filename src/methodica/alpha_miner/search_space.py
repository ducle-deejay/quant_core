import random
from functools import partial

from deap import gp

from methodica.alpha_miner.adapter import DEAP_TYPES
from methodica.alpha_miner.adapter import Window
from methodica.alpha_miner.adapter import deap_name
from methodica.common.resampling import bars_per_day
from methodica.core.dsl.features import FEATURES
from methodica.core.dsl.types import OPERATOR_TYPES
from methodica.core.dsl.types import RESULT_TYPE
from methodica.core.dsl.types import SERIES
from methodica.instruments.vn30f1m import VN30F1M_SESSIONS


def placeholder_implementation(*args):
    raise NotImplementedError("primitive set trees are not compiled")


def window_lengths(horizon, sessions=VN30F1M_SESSIONS):
    shortest = max(1, horizon // 2)
    longest_needed = bars_per_day("1-MINUTE", sessions)

    lengths = [shortest]
    while lengths[-1] < longest_needed:
        next_length = lengths[-1] * 2
        lengths.append(next_length)

    return tuple(lengths)


def _random_window(lengths):
    return random.choice(lengths)


def build_primitive_set(horizon, sessions=VN30F1M_SESSIONS):
    input_types = [DEAP_TYPES[SERIES] for _ in FEATURES]
    output_type = DEAP_TYPES[RESULT_TYPE]
    pset = gp.PrimitiveSetTyped("alpha", input_types, output_type)

    feature_names = {f"ARG{index}": name for index, name in enumerate(FEATURES)}
    pset.renameArguments(**feature_names)

    for operator_name, (argument_types, result_type) in OPERATOR_TYPES.items():
        deap_argument_types = [DEAP_TYPES[argument_type] for argument_type in argument_types]
        deap_result_type = DEAP_TYPES[result_type]
        pset.addPrimitive(
            placeholder_implementation,
            deap_argument_types,
            deap_result_type,
            name=deap_name(operator_name),
        )

    random_window = partial(_random_window, window_lengths(horizon, sessions))
    pset.addEphemeralConstant("window", random_window, Window)

    return pset

import logging
import multiprocessing

from methodica.alpha_miner.pool import evolve_run
from methodica.common.logs import receive_logs, send_logs

logger = logging.getLogger(__name__)

_run_data = {}
_run_label = ""


def _label_record(record):
    record.msg = f"{_run_label} {record.msg}"
    return True


def _init_worker(run_data, log_queue, log_level):
    _run_data.update(run_data)
    send_logs(log_queue, log_level).addFilter(_label_record)


def _evolve_run(run):
    global _run_label
    search_mode, random_seed = run
    _run_label = f"search_mode={search_mode} random_seed={random_seed}"
    test_statistics, candidate_signals = evolve_run(run, _run_data)
    logger.info("run_done alphas_tested=%d", len(test_statistics))
    return test_statistics, candidate_signals


def search_runs(pairs, random_seed):
    return [(search_mode, random_seed + index) for index, search_mode in enumerate(["explore", "exploit"] * pairs)]


def batch_results(results, test_statistics):
    new_test_statistics, candidate_signals = {}, {}
    for run_test_statistics, run_candidate_signals in results:
        candidate_signals.update(run_candidate_signals)
        for alpha, test_statistic in run_test_statistics.items():
            if alpha not in test_statistics and alpha not in new_test_statistics:
                new_test_statistics[alpha] = test_statistic
    return new_test_statistics, candidate_signals


def run_batch(runs, run_data, workers):
    context = multiprocessing.get_context("spawn")
    with receive_logs(context) as (log_queue, log_level), context.Pool(workers, _init_worker, (run_data, log_queue, log_level)) as processes:
        results = processes.map(_evolve_run, runs)
        processes.close()
        processes.join()
    return results

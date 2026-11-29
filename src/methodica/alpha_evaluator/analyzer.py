from tabulate import tabulate


def render_metrics(metrics):
    print(tabulate(metrics, headers="keys", tablefmt="fancy_grid", floatfmt=".4f"))


def analyze(metrics, fit_start, fit_end):
    print(f"\nPeriod: FIT ({fit_start.date()} → {fit_end.date()})\n")
    render_metrics(metrics)

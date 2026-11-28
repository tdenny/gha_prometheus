"""
Convert historical GitHub Actions workflow runs to OpenMetrics, for use with
``promtool tsdb create-blocks-from openmetrics``.
"""

from collections import defaultdict
from datetime import datetime

from gha_prometheus.metrics import (workflow_runs,
                                    workflow_failures,
                                    workflow_successes,
                                    workflow_duration)
from gha_prometheus.workflow_run_consumer import calculate_workflow_duration

# Match the labels Prometheus adds when scraping with tests/prometheus.yml
TARGET_LABELS = 'job="gha_prometheus",instance="gha_prometheus:80"'

def runs_to_openmetrics(runs, step=60):
    """
    Yield the lines of an OpenMetrics document describing the completed runs.

    ``runs`` holds workflow run objects as returned by the GitHub REST API.
    Each series is sampled every ``step`` seconds. A workflow's series begin
    just before its first run completes, so that the counters start at zero,
    and all series end together after the last run completes.
    """
    completed_runs = defaultdict(list)
    for run in runs:
        if run['status'] == 'completed':
            item = (_completion_time(run), run)
            completed_runs[run['workflow_id']].append(item)

    for workflow_runs_list in completed_runs.values():
        workflow_runs_list.sort(key=lambda item: item[0])

    if completed_runs:
        last = max(items[-1][0] for items in completed_runs.values())
        # Round up to the next step so the final run is included
        end = -(-last // step) * step

        metrics = [
            (workflow_runs, lambda total, run: total + 1),
            (workflow_successes,
             lambda total, run: total + (run['conclusion'] == 'success')),
            (workflow_failures,
             lambda total, run: total + (run['conclusion'] == 'failure')),
            (workflow_duration,
             lambda _, run: calculate_workflow_duration({'workflow_run': run})),
        ]

        for metric, update in metrics:
            yield from _metric_lines(metric, update, completed_runs, step, end)

    yield '# EOF\n'

def _completion_time(run):
    """
    Unix time at which a completed run finished
    """
    return int(datetime.fromisoformat(run['updated_at']).timestamp())

def _metric_lines(metric, update, completed_runs, step, end):
    """
    Yield the metadata and samples of one metric for every workflow
    """
    family = metric.describe()[0]
    is_counter = family.type == 'counter'
    sample_name = f'{family.name}_total' if is_counter else family.name

    yield f'# HELP {family.name} {family.documentation}\n'
    yield f'# TYPE {family.name} {family.type}\n'

    for workflow_id, items in sorted(completed_runs.items()):
        labels = f'workflow_id="{workflow_id}",{TARGET_LABELS}'
        # Counters start at zero, gauges have no value before the first run
        value = 0 if is_counter else None
        next_item = 0
        # The last step strictly before the first completion
        start = (items[0][0] - 1) // step * step

        for timestamp in range(start, end + 1, step):
            while next_item < len(items) and items[next_item][0] <= timestamp:
                value = update(value, items[next_item][1])
                next_item += 1

            if value is not None:
                yield f'{sample_name}{{{labels}}} {value} {timestamp}\n'

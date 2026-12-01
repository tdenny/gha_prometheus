"""
Import historical GitHub Actions workflow runs and jobs as OpenMetrics, for use
with ``promtool tsdb create-blocks-from openmetrics``.

They are fetched with the GitHub CLI, ``gh``::

    python -m gha_prometheus.backfill --repo owner/name
"""

import argparse
import json
import subprocess
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from gha_prometheus.metrics import (job_runs,
                                    job_successes,
                                    job_failures,
                                    workflow_runs,
                                    workflow_failures,
                                    workflow_successes,
                                    workflow_duration)
from gha_prometheus.workflow_run_consumer import calculate_workflow_duration

# Match the labels Prometheus adds when scraping with tests/prometheus.yml
TARGET_LABELS = 'job="gha_prometheus",instance="gha_prometheus:80"'

DEFAULT_DAYS = 90
# Prometheus only looks back 5 minutes for a sample when evaluating a query
MAX_STEP = 299
# Exit code gh uses when authentication is required
GH_AUTH_EXIT_CODE = 4

class BackfillError(Exception):
    """
    A failure to report to the user without a traceback
    """

def fetch_runs(since, repo=None):
    """
    Fetch the workflow runs created on or after the date ``since``.

    Completed runs gain their ``jobs``, which costs at least one request per
    run, and a ``completed_at`` time taken from those jobs.

    ``repo`` is an ``owner/name`` string. By default, ``gh`` determines the
    repository from the current directory.
    """
    # gh fills in the {owner}/{repo} placeholder itself
    repo = repo or '{owner}/{repo}'
    pages = _gh_api(f'repos/{repo}/actions/runs'
                    f'?per_page=100&created=%3E%3D{since.isoformat()}')
    runs = [run for page in pages for run in page['workflow_runs']]

    # GitHub limits the number of results of a filtered query
    total = pages[0]['total_count']
    if len(runs) < total:
        print(f'Warning: GitHub returned {len(runs)} of {total} runs. '
              'Use a later --since date to import a complete range.',
              file=sys.stderr)

    for run in runs:
        if run['status'] == 'completed':
            run['jobs'] = _fetch_jobs(repo, run['id'])
            completed_at = _last_completion_time(run['jobs'])
            if completed_at:
                run['completed_at'] = completed_at

    return runs

def _fetch_jobs(repo, run_id):
    """
    The jobs of the latest attempt of a run
    """
    pages = _gh_api(f'repos/{repo}/actions/runs/{run_id}/jobs?per_page=100')
    return [job for page in pages for job in page['jobs']]

def _last_completion_time(jobs):
    """
    The time the last of the jobs completed, or None if no job reports one.

    A run's ``updated_at`` can change long after the run has finished.
    """
    # Timestamps share one format, so they sort chronologically as strings
    return max((job['completed_at'] for job in jobs if job['completed_at']),
               default=None)

def _gh_api(endpoint):
    """
    Return every page of a GitHub REST API response
    """
    command = ['gh', 'api', '--paginate', '--slurp', endpoint]

    try:
        result = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError:
        raise BackfillError('The GitHub CLI, gh, is not installed. '
                            'See https://cli.github.com')

    if result.returncode != 0:
        raise BackfillError(_gh_error_message(result))

    return json.loads(result.stdout)

def _gh_error_message(result):
    """
    Describe why a gh command failed
    """
    error = result.stderr.strip()
    if result.returncode == GH_AUTH_EXIT_CODE:
        return 'gh is not logged in. Run: gh auth login'
    if 'HTTP 404' in error:
        return ('Repository not found. Check the name and that your gh '
                'account has access to it.')
    if 'rate limit' in error.lower():
        return 'GitHub API rate limit reached. Try again later.'
    return f'gh failed: {error}'

def runs_to_openmetrics(runs, step=60):
    """
    Yield the lines of an OpenMetrics document describing the completed runs
    and their jobs.

    ``runs`` holds workflow run objects as returned by the GitHub REST API,
    each with an optional list of its job objects under ``jobs``. Each series
    is sampled every ``step`` seconds. A series begins just before its first
    run or job completes, so that the counters start at zero, and all series
    end together after the last completion.
    """
    # Both map a series' labels to its (completion time, run or job) tuples
    completed_runs = defaultdict(list)
    completed_jobs = defaultdict(list)
    for run in runs:
        if run['status'] != 'completed':
            continue

        workflow = ('workflow_id', run['workflow_id'])
        item = (_unix_time(_completed_at(run)), run)
        completed_runs[workflow,].append(item)

        for job in run.get('jobs', []):
            if job['completed_at']:
                item = (_unix_time(job['completed_at']), job)
                completed_jobs[workflow, ('job_name', job['name'])].append(item)

    all_series = [*completed_runs.values(), *completed_jobs.values()]
    for items in all_series:
        items.sort(key=lambda item: item[0])

    if all_series:
        last = max(items[-1][0] for items in all_series)
        # Round up to the next step so the final completion is included
        end = -(-last // step) * step

        def count(total, _):
            return total + 1

        def count_successes(total, item):
            return total + (item['conclusion'] == 'success')

        def count_failures(total, item):
            return total + (item['conclusion'] == 'failure')

        metrics = [
            (workflow_runs, count, completed_runs),
            (workflow_successes, count_successes, completed_runs),
            (workflow_failures, count_failures, completed_runs),
            (workflow_duration, lambda _, run: _duration(run), completed_runs),
            (job_runs, count, completed_jobs),
            (job_successes, count_successes, completed_jobs),
            (job_failures, count_failures, completed_jobs),
        ]

        for metric, update, series in metrics:
            yield from _metric_lines(metric, update, series, step, end)

    yield '# EOF\n'

def _completed_at(run):
    """
    Timestamp at which a completed run finished. ``updated_at`` is the fallback
    for runs without a completion time from their jobs.
    """
    return run.get('completed_at', run['updated_at'])

def _unix_time(timestamp):
    """
    Unix time, in whole seconds, of a GitHub timestamp
    """
    return int(datetime.fromisoformat(timestamp).timestamp())

def _duration(run):
    """
    Duration of a run, calculated as it is for webhook events
    """
    finished_run = {**run, 'updated_at': _completed_at(run)}
    return calculate_workflow_duration({'workflow_run': finished_run})

def _metric_lines(metric, update, series, step, end):
    """
    Yield the metadata and samples of one metric for every series
    """
    family = metric.describe()[0]
    is_counter = family.type == 'counter'
    sample_name = f'{family.name}_total' if is_counter else family.name

    yield f'# HELP {family.name} {family.documentation}\n'
    yield f'# TYPE {family.name} {family.type}\n'

    for series_labels, items in sorted(series.items()):
        labels = ','.join([f'{name}="{_escape(value)}"'
                           for name, value in series_labels]
                          + [TARGET_LABELS])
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

def _escape(value):
    """
    Escape a label value as OpenMetrics requires
    """
    return (str(value)
            .replace('\\', '\\\\')
            .replace('"', '\\"')
            .replace('\n', '\\n'))

def _step(value):
    step = int(value)
    if not 1 <= step <= MAX_STEP:
        raise argparse.ArgumentTypeError(
            f'must be between 1 and {MAX_STEP} seconds')
    return step

def parse_args(argv=None):
    default_since = (datetime.now(timezone.utc).date()
                     - timedelta(days=DEFAULT_DAYS))
    parser = argparse.ArgumentParser(
        prog='python -m gha_prometheus.backfill',
        description='Export GitHub Actions workflow run and job history as '
                    'OpenMetrics.')
    parser.add_argument('--repo', metavar='OWNER/NAME',
                        help='repository to import (default: the repository '
                             'of the current directory)')
    parser.add_argument('--since', type=date.fromisoformat,
                        default=default_since, metavar='YYYY-MM-DD',
                        help='import runs created on or after this date '
                             f'(default: {DEFAULT_DAYS} days ago)')
    parser.add_argument('--step', type=_step, default=60, metavar='SECONDS',
                        help='interval between samples (default: %(default)s)')
    parser.add_argument('--output', default='openmetrics.txt', metavar='FILE',
                        help='file to write (default: %(default)s)')
    return parser.parse_args(argv)

def main(argv=None):
    args = parse_args(argv)

    try:
        runs = fetch_runs(args.since, args.repo)
    except BackfillError as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1

    completed = [run for run in runs if run['status'] == 'completed']
    if not completed:
        print(f'Error: no completed runs found since {args.since}. '
              'Try an earlier --since date.', file=sys.stderr)
        return 1

    with open(args.output, 'w') as f:
        f.writelines(runs_to_openmetrics(completed, args.step))

    workflows = {run['workflow_id'] for run in completed}
    jobs = [job for run in completed for job in run['jobs']
            if job['completed_at']]
    times = [_completed_at(run) for run in completed]
    print(f'Wrote {args.output}')
    print(f'  Completed runs: {len(completed)}')
    print(f'  Workflows: {len(workflows)}')
    print(f'  Completed jobs: {len(jobs)}')
    print(f'  First completion: {min(times)}')
    print(f'  Last completion: {max(times)}')
    print('\nCreate Prometheus blocks with:')
    print(f'  promtool tsdb create-blocks-from openmetrics {args.output}')
    return 0

if __name__ == '__main__':
    sys.exit(main())

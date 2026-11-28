import pytest
import json
from datetime import datetime
from gha_prometheus.backfill import runs_to_openmetrics
from prometheus_client.openmetrics.parser import text_string_to_metric_families

def unix_time(time):
    return datetime.fromisoformat(f'2025-07-21T{time}Z').timestamp()

@pytest.fixture()
def runs():
    with open('tests/payloads/workflow_runs.json', 'r') as f:
        return json.load(f)

@pytest.fixture()
def series(runs):
    """
    Map (sample name, workflow_id) to a list of (timestamp, value) tuples
    """
    document = ''.join(runs_to_openmetrics(runs, step=60))
    result = {}
    for family in text_string_to_metric_families(document):
        for sample in family.samples:
            key = (sample.name, sample.labels['workflow_id'])
            result.setdefault(key, []).append(
                (float(sample.timestamp), sample.value))
    return result

def values(samples):
    return [value for _, value in samples]

def test_counters(series):
    # Samples at 14:57 through 15:03
    assert values(series['githubactions_workflow_run_total', '1']) == \
        [0, 1, 2, 2, 3, 3, 3]
    assert values(series['githubactions_workflow_run_success_total', '1']) == \
        [0, 0, 1, 1, 1, 1, 1]
    assert values(series['githubactions_workflow_run_failure_total', '1']) == \
        [0, 0, 0, 0, 1, 1, 1]

def test_duration(series):
    samples = series['githubactions_workflow_run_duration_seconds', '1']

    assert samples[0][0] == unix_time('14:58:00')
    assert values(samples) == [60, 19, 19, 30, 30, 30]

def test_series_time_range(series):
    first_workflow = series['githubactions_workflow_run_total', '1']
    second_workflow = series['githubactions_workflow_run_total', '2']

    assert first_workflow[0] == (unix_time('14:57:00'), 0)
    assert second_workflow[0] == (unix_time('15:02:00'), 0)
    assert first_workflow[-1][0] == unix_time('15:03:00')
    assert second_workflow[-1] == (unix_time('15:03:00'), 1)

def test_target_labels(runs):
    document = ''.join(runs_to_openmetrics(runs))

    for family in text_string_to_metric_families(document):
        for sample in family.samples:
            assert sample.labels['job'] == 'gha_prometheus'
            assert sample.labels['instance'] == 'gha_prometheus:80'

def test_no_completed_runs():
    assert list(runs_to_openmetrics([])) == ['# EOF\n']

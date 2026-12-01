import json

import pytest
from prometheus_client import generate_latest
from prometheus_client.parser import text_string_to_metric_families

from gha_prometheus.collector import StoreCollector
from gha_prometheus.store import InMemoryStore


def render(store):
    return generate_latest(StoreCollector(store)).decode()


def samples(store):
    """
    The value of every rendered sample, keyed by its name and labels
    """
    return {(sample.name, *sorted(sample.labels.items())): sample.value
            for family in text_string_to_metric_families(render(store))
            for sample in family.samples}


@pytest.mark.parametrize('conclusion, counts', [
    ('success', {'successes': 1}),
    ('failure', {'failures': 1}),
    ('cancelled', {}),
])
def test_record_workflow_run(conclusion, counts):
    store = InMemoryStore()

    store.record_workflow_run(1, conclusion, 19)

    assert store.read() == {
        'workflows': {'1': {'runs': 1, 'duration': 19, **counts}},
        'jobs': {},
    }


@pytest.mark.parametrize('conclusion, counts', [
    ('success', {'successes': 1}),
    ('failure', {'failures': 1}),
    ('skipped', {}),
])
def test_record_job(conclusion, counts):
    store = InMemoryStore()

    store.record_job(1, 'Unit tests', conclusion)

    assert store.read() == {
        'workflows': {},
        'jobs': {'1': {'Unit tests': {'runs': 1, **counts}}},
    }


def test_records_accumulate():
    store = InMemoryStore()

    store.record_workflow_run(1, 'success', 19)
    store.record_workflow_run(1, 'failure', 7)
    store.record_job(1, 'Unit tests', 'success')
    store.record_job(1, 'Unit tests', 'success')

    assert store.read() == {
        'workflows': {'1': {'runs': 2, 'successes': 1, 'failures': 1,
                            'duration': 7}},
        'jobs': {'1': {'Unit tests': {'runs': 2, 'successes': 2}}},
    }


def test_state_survives_json():
    store = InMemoryStore()
    store.record_workflow_run(1, 'success', 19)
    store.record_job(1, 'Unit tests', 'failure')

    assert json.loads(json.dumps(store.read())) == store.read()


def test_read_returns_a_copy():
    store = InMemoryStore()
    store.record_workflow_run(1, 'success', 19)

    store.read()['workflows']['1']['runs'] = 100

    assert store.read()['workflows']['1']['runs'] == 1


def test_render_only_recorded_series():
    store = InMemoryStore()
    store.record_workflow_run(1, 'success', 19)
    store.record_job(2, 'Unit tests', 'failure')

    workflow = ('workflow_id', '1')
    job = (('job_name', 'Unit tests'), ('workflow_id', '2'))
    assert samples(store) == {
        ('githubactions_workflow_run_total', workflow): 1,
        ('githubactions_workflow_run_success_total', workflow): 1,
        ('githubactions_workflow_run_duration_seconds', workflow): 19,
        ('githubactions_workflow_job_total', *job): 1,
        ('githubactions_workflow_job_failure_total', *job): 1,
    }


def test_render_empty_store():
    document = render(InMemoryStore())

    assert samples(InMemoryStore()) == {}
    assert '# TYPE githubactions_workflow_run_total counter' in document

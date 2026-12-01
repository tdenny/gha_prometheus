import pytest
from prometheus_client import REGISTRY

from gha_prometheus.store import InMemoryStore


def sample(name, **labels):
    return REGISTRY.get_sample_value(name, labels)


@pytest.mark.parametrize('conclusion, successes, failures', [
    ('success', 1, None),
    ('failure', None, 1),
    ('cancelled', None, None),
])
def test_record_workflow_run(conclusion, successes, failures):
    # The metrics are shared by all tests, so each case needs its own series
    labels = {'workflow_id': f'store-run-{conclusion}'}

    InMemoryStore().record_workflow_run(labels['workflow_id'], conclusion, 19)

    prefix = 'githubactions_workflow_run'
    assert sample(f'{prefix}_total', **labels) == 1
    assert sample(f'{prefix}_success_total', **labels) == successes
    assert sample(f'{prefix}_failure_total', **labels) == failures
    assert sample(f'{prefix}_duration_seconds', **labels) == 19


@pytest.mark.parametrize('conclusion, successes, failures', [
    ('success', 1, None),
    ('failure', None, 1),
    ('skipped', None, None),
])
def test_record_job(conclusion, successes, failures):
    labels = {'workflow_id': f'store-job-{conclusion}',
              'job_name': 'Unit tests'}

    InMemoryStore().record_job(labels['workflow_id'], labels['job_name'],
                               conclusion)

    prefix = 'githubactions_workflow_job'
    assert sample(f'{prefix}_total', **labels) == 1
    assert sample(f'{prefix}_success_total', **labels) == successes
    assert sample(f'{prefix}_failure_total', **labels) == failures

import json

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from prometheus_client import generate_latest
from prometheus_client.parser import text_string_to_metric_families

from gha_prometheus.collector import StoreCollector
from gha_prometheus.dynamodb_store import DynamoDBStore
from gha_prometheus.store import InMemoryStore
from gha_prometheus.store_config import create_store, StoreConfigError

TABLE_NAME = 'metrics'


@pytest.fixture
def table(aws):
    boto3.client('dynamodb').create_table(
        TableName=TABLE_NAME,
        AttributeDefinitions=[
            {'AttributeName': 'workflow_id', 'AttributeType': 'S'},
            {'AttributeName': 'series', 'AttributeType': 'S'}],
        KeySchema=[
            {'AttributeName': 'workflow_id', 'KeyType': 'HASH'},
            {'AttributeName': 'series', 'KeyType': 'RANGE'}],
        BillingMode='PAY_PER_REQUEST')


@pytest.fixture(params=['memory', 'dynamodb'])
def store(request):
    """
    An empty store of each kind
    """
    if request.param == 'memory':
        return InMemoryStore()

    request.getfixturevalue('table')
    return DynamoDBStore(TABLE_NAME)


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
def test_record_workflow_run(store, conclusion, counts):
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
def test_record_job(store, conclusion, counts):
    store.record_job(1, 'Unit tests', conclusion)

    assert store.read() == {
        'workflows': {},
        'jobs': {'1': {'Unit tests': {'runs': 1, **counts}}},
    }


def test_records_accumulate(store):
    store.record_workflow_run(1, 'success', 19)
    store.record_workflow_run(1, 'failure', 7)
    store.record_job(1, 'Unit tests', 'success')
    store.record_job(1, 'Unit tests', 'success')

    assert store.read() == {
        'workflows': {'1': {'runs': 2, 'successes': 1, 'failures': 1,
                            'duration': 7}},
        'jobs': {'1': {'Unit tests': {'runs': 2, 'successes': 2}}},
    }


def test_state_survives_json(store):
    store.record_workflow_run(1, 'success', 19)
    store.record_job(1, 'Unit tests', 'failure')

    assert json.loads(json.dumps(store.read())) == store.read()


def test_read_returns_a_copy(store):
    store.record_workflow_run(1, 'success', 19)

    store.read()['workflows']['1']['runs'] = 100

    assert store.read()['workflows']['1']['runs'] == 1


def test_render_only_recorded_series(store):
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


def test_read_empty_store(store):
    assert store.read() == {'workflows': {}, 'jobs': {}}


def test_render_empty_store(store):
    document = render(store)

    assert samples(store) == {}
    assert '# TYPE githubactions_workflow_run_total counter' in document


def test_job_name_is_kept_whole(store):
    store.record_job(1, 'Build #1 / job#2', 'success')

    assert list(store.read()['jobs']['1']) == ['Build #1 / job#2']


def test_dynamodb_state_is_shared(table):
    DynamoDBStore(TABLE_NAME).record_workflow_run(1, 'success', 19)

    assert DynamoDBStore(TABLE_NAME).read()['workflows']['1']['runs'] == 1


def test_dynamodb_reads_every_page(aws):
    store = DynamoDBStore(TABLE_NAME)
    key = {'workflow_id': {'S': '1'}, 'series': {'S': 'run'}}
    request = {'TableName': TABLE_NAME, 'ConsistentRead': True}

    with Stubber(store._client) as stubber:
        stubber.add_response(
            'scan',
            {'Items': [{**key, 'runs': {'N': '2'}}], 'LastEvaluatedKey': key},
            request)
        stubber.add_response(
            'scan',
            {'Items': [{'workflow_id': {'S': '2'}, 'series': {'S': 'run'},
                        'runs': {'N': '3'}}]},
            {**request, 'ExclusiveStartKey': key})

        assert store.read()['workflows'] == {'1': {'runs': 2},
                                             '2': {'runs': 3}}
        stubber.assert_no_pending_responses()


@pytest.mark.parametrize('operation', [
    lambda store: store.record_workflow_run(1, 'success', 19),
    lambda store: store.record_job(1, 'Unit tests', 'success'),
    lambda store: store.read(),
    render,
])
def test_dynamodb_failure_raises(aws, operation):
    # The table does not exist
    with pytest.raises(ClientError):
        operation(DynamoDBStore(TABLE_NAME))


@pytest.mark.parametrize('kind', [None, '', 'memory'])
def test_create_memory_store(monkeypatch, kind):
    if kind is None:
        monkeypatch.delenv('GHA_PROMETHEUS_STORE', raising=False)
    else:
        monkeypatch.setenv('GHA_PROMETHEUS_STORE', kind)

    assert isinstance(create_store(), InMemoryStore)


def test_create_dynamodb_store(aws, monkeypatch):
    monkeypatch.setenv('GHA_PROMETHEUS_STORE', 'dynamodb')
    monkeypatch.setenv('GHA_PROMETHEUS_DYNAMODB_TABLE', TABLE_NAME)

    store = create_store()

    assert isinstance(store, DynamoDBStore)
    assert store.table_name == TABLE_NAME


@pytest.mark.parametrize('table_name', [None, ''])
def test_dynamodb_store_needs_table_name(monkeypatch, table_name):
    monkeypatch.setenv('GHA_PROMETHEUS_STORE', 'dynamodb')
    if table_name is None:
        monkeypatch.delenv('GHA_PROMETHEUS_DYNAMODB_TABLE', raising=False)
    else:
        monkeypatch.setenv('GHA_PROMETHEUS_DYNAMODB_TABLE', table_name)

    with pytest.raises(StoreConfigError,
                       match='GHA_PROMETHEUS_DYNAMODB_TABLE'):
        create_store()


def test_unknown_store(monkeypatch):
    monkeypatch.setenv('GHA_PROMETHEUS_STORE', 's3')

    with pytest.raises(StoreConfigError, match="not 's3'"):
        create_store()

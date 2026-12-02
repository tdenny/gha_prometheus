import hashlib
import hmac
import json
import pytest
from gha_prometheus import workflow_job_consumer, workflow_run_consumer
from gha_prometheus.app import app, collector
from gha_prometheus.dynamodb_store import DynamoDBStore
from gha_prometheus.github_api import GitHubAPIError
from gha_prometheus.webhook_signature import verify_signature
from gha_prometheus.workflow_job_consumer import validate_workflow_job_payload
from gha_prometheus.workflow_run_consumer import calculate_workflow_duration
from gha_prometheus.workflow_run_consumer import validate_workflow_run_payload
from gha_prometheus.exceptions import BadRequestMissingField
from prometheus_client.parser import text_string_to_metric_families

SECRET = 'test-secret'
TOKEN = 'test-token'

def sign(body, secret=SECRET):
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return f'sha256={digest}'

def post_webhook(client, headers=None, **kwargs):
    """
    Post to the webhook endpoint, signing the body as GitHub would
    """
    if 'json' in kwargs:
        kwargs['data'] = json.dumps(kwargs.pop('json'))
    body = kwargs.get('data', '').encode()
    headers = {'X-Hub-Signature-256': sign(body), **(headers or {})}

    return client.post('/webhook', headers=headers, **kwargs)

@pytest.fixture(autouse=True)
def webhook_secret(monkeypatch):
    monkeypatch.setenv('GHA_PROMETHEUS_WEBHOOK_SECRET', SECRET)

@pytest.fixture(autouse=True)
def metrics_token(monkeypatch):
    monkeypatch.setenv('GHA_PROMETHEUS_METRICS_TOKEN', TOKEN)

@pytest.fixture()
def client():
    app.config.update({
        "TESTING": True,
        })
    client = app.test_client()
    # Scrape as Prometheus would. A test can send another header instead
    client.environ_base['HTTP_AUTHORIZATION'] = f'Bearer {TOKEN}'
    return client

@pytest.fixture(autouse=True)
def lookups(monkeypatch):
    """
    Replace the GitHub API lookup with a fake which records its arguments
    """
    calls = []

    def fake_fetch_workflow_id(repository, run_id):
        calls.append((repository, run_id))
        return 1

    monkeypatch.setattr(workflow_job_consumer, 'fetch_workflow_id',
                        fake_fetch_workflow_id)
    return calls

def test_github_example_signature(monkeypatch):
    # The test values from GitHub's documentation on validating deliveries
    monkeypatch.setenv('GHA_PROMETHEUS_WEBHOOK_SECRET',
                       "It's a Secret to Everybody")
    signature = ('sha256=757107ea0eb2509fc211221cce984b8a'
                 '37570b6d7586c22c46f4379c8b043e17')

    assert verify_signature(b'Hello, World!', signature) is None

@pytest.mark.parametrize('signature', [
    None,
    '',
    sign(b'{}', secret='wrong-secret'),
    sign(b'{"another": "body"}'),
    sign(b'{}').removeprefix('sha256='),
    'sha256=\xe9',
])
def test_invalid_signature(client, signature):
    headers = {'X-GitHub-Event': 'ping'}
    if signature is not None:
        headers['X-Hub-Signature-256'] = signature
    response = client.post('/webhook', data=b'{}', headers=headers)

    assert response.status_code == 401
    assert response.json['message'] == \
        'Missing or invalid X-Hub-Signature-256 header'

def test_unsigned_delivery_not_recorded(client, lookups):
    metrics_before = client.get('/metrics').get_data()

    for event in ('workflow_run', 'workflow_job'):
        with open(f'tests/payloads/valid_{event}.json', 'r') as f:
            test_payload = json.load(f)
        response = client.post('/webhook',
                               json=test_payload,
                               headers={'X-GitHub-Event': event})

        assert response.status_code == 401

    assert not lookups
    assert client.get('/metrics').get_data() == metrics_before

@pytest.mark.parametrize('secret', [None, ''])
def test_no_webhook_secret(client, monkeypatch, caplog, secret):
    if secret is None:
        monkeypatch.delenv('GHA_PROMETHEUS_WEBHOOK_SECRET')
    else:
        monkeypatch.setenv('GHA_PROMETHEUS_WEBHOOK_SECRET', secret)
    # A signature made with an empty key must not be accepted
    response = post_webhook(client,
                            data='{}',
                            headers={'X-GitHub-Event': 'ping',
                                     'X-Hub-Signature-256': sign(b'{}', '')})

    assert response.status_code == 500
    assert response.json['message'] == 'Webhook secret is not configured'
    assert 'GHA_PROMETHEUS_WEBHOOK_SECRET' in caplog.text
    assert client.get('/metrics').status_code == 200

@pytest.mark.parametrize('authorization', [
    None,
    '',
    'Bearer',
    'Bearer wrong-token',
    f'Bearer {TOKEN} ',
    f'Bearer  {TOKEN}',
    f'bearer {TOKEN}',
    TOKEN,
    f'Basic {TOKEN}',
    'Bearer \xe9',
])
def test_invalid_metrics_token(monkeypatch, authorization):
    # A client which sends no token unless the test gives one
    client = app.test_client()
    headers = {} if authorization is None else {'Authorization': authorization}
    response = client.get('/metrics', headers=headers)

    assert response.status_code == 401
    assert response.json['message'] == 'Missing or invalid bearer token'
    assert response.headers['WWW-Authenticate'] == 'Bearer'
    assert b'githubactions_' not in response.get_data()

@pytest.mark.parametrize('token', [None, ''])
def test_no_metrics_token(client, monkeypatch, caplog, token):
    if token is None:
        monkeypatch.delenv('GHA_PROMETHEUS_METRICS_TOKEN')
    else:
        monkeypatch.setenv('GHA_PROMETHEUS_METRICS_TOKEN', token)
    # An empty token must not be accepted
    response = client.get('/metrics',
                          headers={'Authorization': f'Bearer {token or ""}'})

    assert response.status_code == 500
    assert response.json['message'] == 'Metrics token is not configured'
    assert 'GHA_PROMETHEUS_METRICS_TOKEN' in caplog.text
    # The webhook does not depend on the token
    assert post_webhook(client, data='{}', content_type='application/json',
                        headers={'X-GitHub-Event': 'ping'}).status_code == 200

def test_no_event_header(client):
    with open('tests/payloads/valid_workflow_run.json', 'r') as f:
        test_payload = json.load(f)
    response = post_webhook(client,
                            json=test_payload,
                            content_type='application/json')

    assert response.status_code == 400
    assert response.json['message'] == 'Missing X-GitHub-Event header'

def test_no_payload(client):
    response = post_webhook(client,
                            content_type='application/json',
                            headers={'X-GitHub-Event': 'workflow_run'})
    assert response.status_code == 400

def test_payload_not_json(client):
    response = post_webhook(client,
                            data="Non-json payload",
                            content_type='text/plain',
                            headers={'X-GitHub-Event': 'workflow_run'})
    response_data = response.get_data()

    assert response.status_code == 415
    assert b"Unsupported Media Type" in response_data

def test_validate_workflow_run_payload_success():
    with open('tests/payloads/valid_workflow_run.json', 'r') as f:
        test_payload = json.load(f)

    assert validate_workflow_run_payload(test_payload) is None

def test_validate_workflow_run_payload_failure():
    with open('tests/payloads/invalid_workflow_run.json', 'r') as f:
        test_payload = json.load(f)

    with pytest.raises(BadRequestMissingField):
        validate_workflow_run_payload(test_payload)

def test_validate_workflow_job_payload_success():
    with open('tests/payloads/valid_workflow_job.json', 'r') as f:
        test_payload = json.load(f)

    assert validate_workflow_job_payload(test_payload) is None

def test_validate_workflow_job_payload_failure():
    with open('tests/payloads/invalid_workflow_job.json', 'r') as f:
        test_payload = json.load(f)

    with pytest.raises(BadRequestMissingField):
        validate_workflow_job_payload(test_payload)

def test_calculate_duration():
    with open('tests/payloads/valid_workflow_run.json', 'r') as f:
        test_payload = json.load(f)

    assert calculate_workflow_duration(test_payload) == 19

def test_workflow_run_metrics_recorded(client):
    with open('tests/payloads/valid_workflow_run.json', 'r') as f:
        test_payload = json.load(f)
    response = post_webhook(client,
                            json=test_payload,
                            content_type='application/json',
                            headers={'X-GitHub-Event': 'workflow_run'})

    assert response.status_code == 200

    response = client.get('/metrics')

    metric_families = text_string_to_metric_families(response.get_data(as_text=True))
    metric_names = []
    for metric in metric_families:
        metric_names.append(metric.name)

    # Note prometheus_client strips the 'total' suffix from the metric name
    assert "githubactions_workflow_run" in metric_names
    assert "githubactions_workflow_run_duration_seconds" in metric_names

def test_workflow_job_metrics_recorded(client, lookups):
    with open('tests/payloads/valid_workflow_job.json', 'r') as f:
        test_payload = json.load(f)
    response = post_webhook(client,
                            json=test_payload,
                            content_type='application/json',
                            headers={'X-GitHub-Event': 'workflow_job'})

    assert response.status_code == 200

    response = client.get('/metrics')

    metric_families = text_string_to_metric_families(response.get_data(as_text=True))
    metric_names = []
    for metric in metric_families:
        metric_names.append(metric.name)

    # Note prometheus_client strips the 'total' suffix from the metric name
    assert "githubactions_workflow_job" in metric_names
    assert "githubactions_workflow_job_success" in metric_names

    assert ('githubactions_workflow_job_total'
            '{job_name="Unit tests",workflow_id="1"}') \
        in response.get_data(as_text=True)
    assert lookups == [('tdenny/gha_prometheus', 30041)]

def test_incomplete_workflow_job_not_looked_up(client, lookups):
    with open('tests/payloads/valid_workflow_job.json', 'r') as f:
        test_payload = {**json.load(f), 'action': 'in_progress'}
    response = post_webhook(client,
                            json=test_payload,
                            content_type='application/json',
                            headers={'X-GitHub-Event': 'workflow_job'})

    assert response.status_code == 200
    assert not lookups

def test_workflow_job_lookup_failure(client, monkeypatch, caplog):
    def fail(repository, run_id):
        raise GitHubAPIError('unreachable')

    monkeypatch.setattr(workflow_job_consumer, 'fetch_workflow_id', fail)
    metrics_before = client.get('/metrics').get_data()

    with open('tests/payloads/valid_workflow_job.json', 'r') as f:
        test_payload = json.load(f)
    response = post_webhook(client,
                            json=test_payload,
                            content_type='application/json',
                            headers={'X-GitHub-Event': 'workflow_job'})

    assert response.status_code == 502
    assert response.json['message'] == 'GitHub API request failed'
    assert 'unreachable' in caplog.text
    assert client.get('/metrics').get_data() == metrics_before

@pytest.fixture()
def failing_store(aws, monkeypatch):
    """
    Replace the store with one whose requests fail, as its table does not exist
    """
    store = DynamoDBStore('missing')
    for module in (workflow_run_consumer, workflow_job_consumer):
        monkeypatch.setattr(module, 'metric_store', store)
    monkeypatch.setattr(collector, 'store', store)
    # Respond as the app does outside of tests, rather than raise the error
    monkeypatch.setitem(app.config, 'PROPAGATE_EXCEPTIONS', False)

@pytest.mark.parametrize('event', ['workflow_run', 'workflow_job'])
def test_store_write_failure(client, failing_store, event, caplog):
    with open(f'tests/payloads/valid_{event}.json', 'r') as f:
        test_payload = json.load(f)
    response = post_webhook(client,
                            json=test_payload,
                            content_type='application/json',
                            headers={'X-GitHub-Event': event})

    assert response.status_code == 500
    assert 'ResourceNotFoundException' in caplog.text

def test_store_read_failure(client, failing_store, caplog):
    response = client.get('/metrics')

    assert response.status_code == 500
    assert 'ResourceNotFoundException' in caplog.text

def test_invalid_workflow_run_payload(client):
    with open('tests/payloads/invalid_workflow_run.json', 'r') as f:
        invalid_payload = json.load(f)
    response = post_webhook(client,
                            json=invalid_payload,
                            content_type='application/json',
                            headers={'X-GitHub-Event': 'workflow_run'})

    assert response.status_code == 400
    assert response.json["message"] == "Invalid request payload"
    assert response.json["errors"] == [{"field": "workflow_run",
                                        "message": "Field 'workflow_run' is required."}]

def test_invalid_workflow_job_payload(client):
    with open('tests/payloads/invalid_workflow_job.json', 'r') as f:
        invalid_payload = json.load(f)
    response = post_webhook(client,
                            json=invalid_payload,
                            content_type='application/json',
                            headers={'X-GitHub-Event': 'workflow_job'})

    assert response.status_code == 400
    assert response.json["message"] == "Invalid request payload"
    assert response.json["errors"] == [{"field": "workflow_job",
                                        "message": "Field 'workflow_job' is required."}]

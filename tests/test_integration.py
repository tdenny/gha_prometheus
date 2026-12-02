import hashlib
import hmac
import json
import os
import requests
import shutil
import subprocess
from time import monotonic, sleep

import boto3

from gha_prometheus.dynamodb_store import DynamoDBStore

# Matches docker-compose.test.yml
WEBHOOK_SECRET = b'integration-test-secret'

class PrometheusResponse:
    """
    Helper function to represent a response from a prometheus query.

    In the context of these tests, this class expects a single result object
    from prometheus queries. It also ignores the timestamp returned in the
    results.
    """

    def __init__(self, raw_response):
        self.status = raw_response['status']
        self.result_type = raw_response['data']['resultType']
        self.metric_name = raw_response['data']['result'][0]['metric']['__name__']
        self.metric_value = raw_response['data']['result'][0]['value'][1]

def send_test_payload(payload_file, payload_event):
    webhook_endpoint = 'http://localhost:8080/webhook'

    with open(payload_file, 'rb') as f:
        body = f.read()
    digest = hmac.new(WEBHOOK_SECRET, body, hashlib.sha256).hexdigest()

    app_response = requests.post(webhook_endpoint,
                                 headers={'Content-Type': 'application/json',
                                          'X-GitHub-Event': payload_event,
                                          'X-Hub-Signature-256':
                                              f'sha256={digest}'},
                                 data=body)

    app_response.raise_for_status()

def query_prometheus(query, expected_value, timeout=30):
    """
    Query prometheus until the result has the expected value, since it only
    sees new values at its next scrape. After ``timeout`` seconds, fail.
    """
    deadline = monotonic() + timeout
    while True:
        try:
            response = requests.get('http://localhost:9090/api/v1/query',
                                    params=query, timeout=5)
            response.raise_for_status()
            result = response.json()['data']['result']
            if result and result[0]['value'][1] == expected_value:
                return PrometheusResponse(response.json())
            last_outcome = f'result {result}'
        except requests.RequestException as error:
            # Prometheus may still be starting
            last_outcome = repr(error)

        assert monotonic() < deadline, (
            f'{query["query"]} did not reach {expected_value} within '
            f'{timeout} seconds. Last {last_outcome}')
        sleep(0.5)

def compose_command():
    """
    The compose command for the stack the tests run against. Set
    ``COMPOSE_COMMAND`` (for example ``podman compose``) to override the
    default, which is ``docker compose`` or else ``podman compose``.
    """
    command = os.environ.get('COMPOSE_COMMAND')
    if command:
        return command.split()
    runtime = 'docker' if shutil.which('docker') else 'podman'
    return [runtime, 'compose']

def fetch_samples():
    """
    The ``githubactions_`` sample lines which the app reports, sorted
    """
    response = requests.get('http://localhost:8080/metrics',
                            headers={'Authorization':
                                     'Bearer integration-test-token'},
                            timeout=5)
    response.raise_for_status()
    return sorted(line for line in response.text.splitlines()
                  if line.startswith('githubactions_'))

def wait_for_metrics(timeout=60):
    """
    Wait until the app responds to a request for ``/metrics``
    """
    deadline = monotonic() + timeout
    while True:
        try:
            return fetch_samples()
        except requests.RequestException as error:
            assert monotonic() < deadline, (
                f'The app did not respond within {timeout} seconds: '
                f'{error!r}')
            sleep(0.5)

def read_dynamodb_local(monkeypatch):
    """
    The state which the app has stored in DynamoDB Local
    """
    monkeypatch.setenv('AWS_ENDPOINT_URL_DYNAMODB', 'http://localhost:8000')
    monkeypatch.setenv('AWS_DEFAULT_REGION', 'us-east-1')
    monkeypatch.setenv('AWS_ACCESS_KEY_ID', 'local')
    monkeypatch.setenv('AWS_SECRET_ACCESS_KEY', 'local')
    # Use a new session, which reads these variables
    monkeypatch.setattr(boto3, 'DEFAULT_SESSION', None)

    return DynamoDBStore('gha_prometheus').read()

def test_metrics_require_token():
    url = 'http://localhost:8080/metrics'

    assert requests.get(url).status_code == 401
    assert requests.get(url, headers={'Authorization': 'Bearer wrong'}
                        ).status_code == 401
    assert requests.get(url, headers={'Authorization':
                                      'Bearer integration-test-token'}
                        ).status_code == 200

def test_prometheus_scrapes_metrics(monkeypatch):
    send_test_payload('tests/payloads/valid_workflow_run.json', 'workflow_run')
    send_test_payload('tests/payloads/valid_workflow_run_failed.json', 'workflow_run')
    send_test_payload('tests/payloads/valid_workflow_job.json', 'workflow_job')
    send_test_payload('tests/payloads/valid_workflow_job_failed.json', 'workflow_job')

    prom_query = {"query": 'githubactions_workflow_run_total{workflow_id="1"}'}
    prometheus_response = query_prometheus(prom_query, "2")

    assert prometheus_response.metric_name == "githubactions_workflow_run_total"
    assert prometheus_response.metric_value == "2"

    prom_query = {"query": 'githubactions_workflow_run_success_total{workflow_id="1"}'}
    prometheus_response = query_prometheus(prom_query, "1")

    assert prometheus_response.metric_name == "githubactions_workflow_run_success_total"
    assert prometheus_response.metric_value == "1"

    prom_query = {"query": 'githubactions_workflow_run_failure_total{workflow_id="1"}'}
    prometheus_response = query_prometheus(prom_query, "1")

    assert prometheus_response.metric_name == "githubactions_workflow_run_failure_total"
    assert prometheus_response.metric_value == "1"

    prom_query = {"query": 'githubactions_workflow_job_total{workflow_id="1",job_name="Unit tests"}'}
    prometheus_response = query_prometheus(prom_query, "2")

    assert prometheus_response.metric_name == "githubactions_workflow_job_total"
    assert prometheus_response.metric_value == "2"

    prom_query = {"query": 'githubactions_workflow_job_success_total{workflow_id="1",job_name="Unit tests"}'}
    prometheus_response = query_prometheus(prom_query, "1")

    assert prometheus_response.metric_name == "githubactions_workflow_job_success_total"
    assert prometheus_response.metric_value == "1"

    prom_query = {"query": 'githubactions_workflow_job_failure_total{workflow_id="1",job_name="Unit tests"}'}
    prometheus_response = query_prometheus(prom_query, "1")

    assert prometheus_response.metric_name == "githubactions_workflow_job_failure_total"
    assert prometheus_response.metric_value == "1"

    # The app would pass the checks above with the in memory store too
    state = read_dynamodb_local(monkeypatch)

    assert state['workflows']['1']['runs'] == 2
    assert state['jobs']['1']['Unit tests']['runs'] == 2

def test_metrics_survive_app_restart():
    send_test_payload('tests/payloads/valid_workflow_run.json', 'workflow_run')
    before = fetch_samples()

    # Without it the comparison below would pass for an app that reports
    # nothing
    assert any(line.startswith('githubactions_workflow_run_total')
               for line in before)

    # Only the app restarts. DynamoDB Local keeps its table
    subprocess.run([*compose_command(),
                    '-f', 'docker-compose.yml',
                    '-f', 'docker-compose.test.yml',
                    'restart', 'gha_prometheus'],
                   check=True, timeout=120)

    # With the in memory store, the app would report nothing here
    assert wait_for_metrics() == before

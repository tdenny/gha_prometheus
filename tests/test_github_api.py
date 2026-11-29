import pytest
import requests
from gha_prometheus.github_api import GitHubAPIError, fetch_workflow_id

@pytest.fixture()
def api(monkeypatch):
    """
    Replace requests.get with a fake which records calls and returns a canned
    response
    """
    class FakeAPI:
        def __init__(self):
            self.calls = []
            self.status_code = 200
            self.body = b'{"workflow_id": 1}'
            self.error = None

        def get(self, url, headers, timeout):
            self.calls.append((url, headers))
            if self.error:
                raise self.error
            response = requests.Response()
            response.status_code = self.status_code
            response._content = self.body
            return response

    fake = FakeAPI()
    monkeypatch.setattr(requests, 'get', fake.get)
    monkeypatch.delenv('GITHUB_TOKEN', raising=False)
    # GitHub Actions sets this variable
    monkeypatch.delenv('GITHUB_API_URL', raising=False)
    fetch_workflow_id.cache_clear()
    return fake

def test_fetch_workflow_id(api):
    assert fetch_workflow_id('owner/name', 30041) == 1
    url, headers = api.calls[0]
    assert url == 'https://api.github.com/repos/owner/name/actions/runs/30041'
    assert 'Authorization' not in headers

def test_token(api, monkeypatch):
    monkeypatch.setenv('GITHUB_TOKEN', 'secret')
    fetch_workflow_id('owner/name', 30041)

    _, headers = api.calls[0]
    assert headers['Authorization'] == 'Bearer secret'

def test_api_url(api, monkeypatch):
    monkeypatch.setenv('GITHUB_API_URL', 'http://github_stub')
    fetch_workflow_id('owner/name', 30041)

    url, _ = api.calls[0]
    assert url == 'http://github_stub/repos/owner/name/actions/runs/30041'

def test_results_are_cached(api):
    fetch_workflow_id('owner/name', 30041)
    fetch_workflow_id('owner/name', 30041)

    assert len(api.calls) == 1

def test_failures_are_not_cached(api):
    api.error = requests.ConnectionError('unreachable')

    with pytest.raises(GitHubAPIError, match='unreachable'):
        fetch_workflow_id('owner/name', 30041)

    api.error = None

    assert fetch_workflow_id('owner/name', 30041) == 1

def test_error_status(api):
    api.status_code = 404

    with pytest.raises(GitHubAPIError, match='404'):
        fetch_workflow_id('owner/name', 30041)

@pytest.mark.parametrize('body', [b'not json', b'{}'])
def test_unexpected_response(api, body):
    api.body = body

    with pytest.raises(GitHubAPIError):
        fetch_workflow_id('owner/name', 30041)

@pytest.mark.parametrize('repository', [
    'name', 'owner/name/extra', 'owner/name?query', ''
])
def test_invalid_repository(api, repository):
    with pytest.raises(GitHubAPIError, match='Invalid repository'):
        fetch_workflow_id(repository, 30041)

    assert not api.calls

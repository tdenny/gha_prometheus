"""
Look up data which webhook payloads do not include, using the GitHub REST API
"""

import os
import re
from functools import lru_cache

import requests

DEFAULT_API_URL = 'https://api.github.com'
# GitHub gives up on a webhook delivery after 10 seconds
TIMEOUT = 5
REPOSITORY_PATTERN = re.compile(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+')

class GitHubAPIError(Exception):
    """
    A request to the GitHub API did not provide the expected data
    """

@lru_cache(maxsize=1024)
def fetch_workflow_id(repository, run_id):
    """
    The ID of the workflow which the run ``run_id`` belongs to.

    ``repository`` is an ``owner/name`` string. Private repositories need a
    token in the ``GITHUB_TOKEN`` environment variable. The
    ``GITHUB_API_URL`` environment variable overrides the API address.

    Results are cached, since the jobs of a run share a workflow. Failures are
    not cached.
    """
    # Both values come from a webhook payload and become part of the URL
    if not REPOSITORY_PATTERN.fullmatch(repository):
        raise GitHubAPIError(f'Invalid repository name: {repository!r}')

    api_url = os.environ.get('GITHUB_API_URL', DEFAULT_API_URL)
    url = f'{api_url}/repos/{repository}/actions/runs/{int(run_id)}'
    headers = {'Accept': 'application/vnd.github+json'}

    token = os.environ.get('GITHUB_TOKEN')
    if token:
        headers['Authorization'] = f'Bearer {token}'

    try:
        response = requests.get(url, headers=headers, timeout=TIMEOUT)
        response.raise_for_status()
        return response.json()['workflow_id']
    except (requests.RequestException, KeyError) as error:
        raise GitHubAPIError(f'Could not get {url}: {error!r}') from error

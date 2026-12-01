import logging

from gha_prometheus.exceptions import (BadGatewayGitHubAPI,
                                       BadRequestMissingField)
from gha_prometheus.github_api import GitHubAPIError, fetch_workflow_id
from gha_prometheus.store_config import metric_store

logger = logging.getLogger(__name__)

def consume_workflow_job_event(payload):
    validate_workflow_job_payload(payload)

    if payload['action'] == 'completed':
        workflow_id = look_up_workflow_id(payload)
        job_name = payload['workflow_job']['name']
        conclusion = payload['workflow_job']['conclusion']
        metric_store.record_job(workflow_id, job_name, conclusion)

def look_up_workflow_id(payload):
    """
    The workflow ID of a job, which workflow_job payloads do not include
    """
    try:
        return fetch_workflow_id(payload['repository']['full_name'],
                                 payload['workflow_job']['run_id'])
    except GitHubAPIError as error:
        logger.error(error)
        raise BadGatewayGitHubAPI()

def validate_workflow_job_payload(payload):
    """
    Validate that the workflow_job payload contains required fields
    """
    fields = payload.keys()
    missing_fields = []
    if "workflow_job" not in fields:
        missing_fields.append("workflow_job")
    if "repository" not in fields:
        missing_fields.append("repository")

    if missing_fields:
        raise BadRequestMissingField(missing_fields)

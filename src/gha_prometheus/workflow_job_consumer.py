import logging

from gha_prometheus.exceptions import (BadGatewayGitHubAPI,
                                       BadRequestMissingField)
from gha_prometheus.github_api import GitHubAPIError, fetch_workflow_id
from gha_prometheus.metrics import (job_runs,
                                    job_successes,
                                    job_failures)

logger = logging.getLogger(__name__)

def consume_workflow_job_event(payload):
    validate_workflow_job_payload(payload)

    if payload['action'] == 'completed':
        workflow_id = look_up_workflow_id(payload)
        job_name = payload['workflow_job']['name']
        increment_job_run(workflow_id, job_name)
        if payload['workflow_job']['conclusion'] == 'success':
            increment_job_success(workflow_id, job_name)
        elif payload['workflow_job']['conclusion'] == 'failure':
            increment_job_failure(workflow_id, job_name)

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

def increment_job_run(workflow_id, job_name):
    job_runs.labels(
        workflow_id=workflow_id,
        job_name=job_name
    ).inc()

def increment_job_success(workflow_id, job_name):
    job_successes.labels(
        workflow_id=workflow_id,
        job_name=job_name
    ).inc()

def increment_job_failure(workflow_id, job_name):
    job_failures.labels(
        workflow_id=workflow_id,
        job_name=job_name
    ).inc()

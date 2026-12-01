from datetime import datetime
from gha_prometheus.exceptions import BadRequestMissingField
from gha_prometheus.store_config import metric_store

def consume_workflow_run_event(payload):
    validate_workflow_run_payload(payload)

    if payload['action'] == 'completed':
        workflow_id = payload['workflow']['id']
        duration = calculate_workflow_duration(payload)
        conclusion = payload['workflow_run']['conclusion']
        metric_store.record_workflow_run(workflow_id, conclusion, duration)

def validate_workflow_run_payload(payload):
    """
    Validate that the webhook payload contains all required fields
    """
    fields = payload.keys()
    missing_fields = []
    if "workflow" not in fields:
        missing_fields.append("workflow")
    if "workflow_run" not in fields:
        missing_fields.append("workflow_run")

    if missing_fields:
        raise BadRequestMissingField(missing_fields)

def calculate_workflow_duration(payload):
    time_format = '%Y-%m-%dT%H:%M:%SZ'
    start_time = datetime.strptime(payload['workflow_run']['run_started_at'], time_format)
    end_time = datetime.strptime(payload['workflow_run']['updated_at'], time_format)
    return (end_time - start_time).seconds


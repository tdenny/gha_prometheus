"""
Keep metric state in a DynamoDB table.

The table needs a string partition key named ``workflow_id`` and a string sort
key named ``series``. It holds one item per series, and nothing else:

================  ===============  =====================================
``series``        Item records     Attributes
================  ===============  =====================================
``run``           A workflow       ``runs``, ``successes``, ``failures``
                                   and ``duration``
``job#<name>``    A workflow job   ``runs``, ``successes`` and
                                   ``failures``
================  ===============  =====================================
"""

import boto3
from botocore.config import Config

from gha_prometheus.store import CONCLUSION_COUNTS, empty_state, Store

RUN_SERIES = 'run'
JOB_SERIES_PREFIX = 'job#'

# GitHub gives up on a webhook delivery after 10 seconds, and looking up a
# workflow ID on the GitHub API may use 5 seconds. That leaves less than 5s to
# connect and write to DynamoDB. Two attempts and the wait between them take
# about 4 seconds at most.
CLIENT_CONFIG = Config(connect_timeout=0.5,
                       read_timeout=1,
                       retries={'mode': 'standard', 'total_max_attempts': 2})


class DynamoDBStore(Store):
    """
    Keeps state in the DynamoDB table ``table_name``, which must exist. The
    region and credentials are configured the usual way for AWS.

    A failed request raises an exception from ``botocore``. A retried write can
    count a completion twice, if only the response to the first attempt was
    lost.
    """

    def __init__(self, table_name):
        self.table_name = table_name
        # Unlike a resource, a client can be shared between threads
        self._client = boto3.client('dynamodb', config=CLIENT_CONFIG)

    def record_workflow_run(self, workflow_id, conclusion, duration):
        self._record(workflow_id, RUN_SERIES, conclusion, duration)

    def record_job(self, workflow_id, job_name, conclusion):
        self._record(workflow_id, JOB_SERIES_PREFIX + job_name, conclusion)

    def read(self):
        state = empty_state()
        # An out of date count would look like a counter reset to Prometheus,
        # so reads must be strongly consistent
        pages = self._client.get_paginator('scan').paginate(
            TableName=self.table_name, ConsistentRead=True)

        for page in pages:
            for item in page['Items']:
                workflow_id = item.pop('workflow_id')['S']
                series = item.pop('series')['S']
                values = {name: int(value['N'])
                          for name, value in item.items()}

                if series == RUN_SERIES:
                    state['workflows'][workflow_id] = values
                else:
                    job_name = series.removeprefix(JOB_SERIES_PREFIX)
                    jobs = state['jobs'].setdefault(workflow_id, {})
                    jobs[job_name] = values

        return state

    def _record(self, workflow_id, series, conclusion, duration=None):
        """
        Add one completion to an item, creating it if necessary, in a single
        atomic update
        """
        counts = ['runs']
        if conclusion in CONCLUSION_COUNTS:
            counts.append(CONCLUSION_COUNTS[conclusion])

        # Attribute names are substituted, since some are reserved words
        names = {f'#{count}': count for count in counts}
        values = {':one': {'N': '1'}}
        expression = 'ADD ' + ', '.join(f'#{count} :one' for count in counts)

        if duration is not None:
            names['#duration'] = 'duration'
            values[':duration'] = {'N': str(duration)}
            expression += ' SET #duration = :duration'

        self._client.update_item(
            TableName=self.table_name,
            Key={'workflow_id': {'S': str(workflow_id)},
                 'series': {'S': series}},
            UpdateExpression=expression,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values)

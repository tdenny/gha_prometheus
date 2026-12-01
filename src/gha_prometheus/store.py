"""
Where metric state is recorded
"""

from abc import ABC, abstractmethod

from gha_prometheus.metrics import (job_runs,
                                    job_successes,
                                    job_failures,
                                    workflow_runs,
                                    workflow_failures,
                                    workflow_successes,
                                    workflow_duration)


class Store(ABC):
    """
    Records completed workflow runs and jobs. Each method records one
    completion as a single operation.
    """

    @abstractmethod
    def record_workflow_run(self, workflow_id, conclusion, duration):
        """
        Record a completed workflow run which took ``duration`` seconds
        """

    @abstractmethod
    def record_job(self, workflow_id, job_name, conclusion):
        """
        Record a completed workflow job
        """


class InMemoryStore(Store):
    """
    Keeps state in the ``prometheus_client`` objects of this process
    """

    def record_workflow_run(self, workflow_id, conclusion, duration):
        workflow_runs.labels(workflow_id).inc()
        if conclusion == 'success':
            workflow_successes.labels(workflow_id).inc()
        elif conclusion == 'failure':
            workflow_failures.labels(workflow_id).inc()
        workflow_duration.labels(workflow_id).set(duration)

    def record_job(self, workflow_id, job_name, conclusion):
        job_runs.labels(workflow_id=workflow_id, job_name=job_name).inc()
        if conclusion == 'success':
            job_successes.labels(workflow_id=workflow_id,
                                 job_name=job_name).inc()
        elif conclusion == 'failure':
            job_failures.labels(workflow_id=workflow_id,
                                job_name=job_name).inc()


metric_store = InMemoryStore()

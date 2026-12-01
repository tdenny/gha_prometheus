"""
Render the state of a store as Prometheus metrics
"""

from prometheus_client.registry import Collector

from gha_prometheus.metrics import (job_runs,
                                    job_successes,
                                    job_failures,
                                    workflow_runs,
                                    workflow_failures,
                                    workflow_successes,
                                    workflow_duration)

# Each metric with the key of its value in the state
WORKFLOW_METRICS = [(workflow_runs, 'runs'),
                    (workflow_failures, 'failures'),
                    (workflow_successes, 'successes'),
                    (workflow_duration, 'duration')]
JOB_METRICS = [(job_runs, 'runs'),
               (job_successes, 'successes'),
               (job_failures, 'failures')]


class StoreCollector(Collector):
    """
    Reads the store each time metrics are collected
    """

    def __init__(self, store):
        self.store = store

    def collect(self):
        state = self.store.read()

        workflows = [((workflow_id,), values)
                     for workflow_id, values in state['workflows'].items()]
        jobs = [((workflow_id, job_name), values)
                for workflow_id, names in state['jobs'].items()
                for job_name, values in names.items()]

        yield from _families(WORKFLOW_METRICS, workflows)
        yield from _families(JOB_METRICS, jobs)


def _families(metrics, series):
    """
    Yield one family per metric. ``series`` holds (label values, values) pairs.
    """
    for metric, key in metrics:
        family = metric.describe()[0]
        for label_values, values in series:
            # A series appears only once it has a value
            if key in values:
                family.add_metric(label_values, values[key])
        yield family

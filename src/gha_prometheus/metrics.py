from dataclasses import dataclass

from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily


@dataclass(frozen=True)
class MetricDefinition:
    """
    The name, type and labels of a metric. Values are kept in a store.
    """

    family_class: type
    name: str
    documentation: str
    labels: tuple

    def new_family(self):
        """
        A metric family which has no samples
        """
        return self.family_class(self.name, self.documentation,
                                 labels=self.labels)


workflow_runs = MetricDefinition(
    CounterMetricFamily,
    'githubactions_workflow_run_total',
    'Number of workflow executions',
    ('workflow_id',))
workflow_failures = MetricDefinition(
    CounterMetricFamily,
    'githubactions_workflow_run_failure_total',
    'Number of failed workflow runs',
    ('workflow_id',))
workflow_successes = MetricDefinition(
    CounterMetricFamily,
    'githubactions_workflow_run_success_total',
    'Number of successful workflow runs',
    ('workflow_id',))
workflow_duration = MetricDefinition(
    GaugeMetricFamily,
    'githubactions_workflow_run_duration_seconds',
    'Duration of a workflow run in seconds',
    ('workflow_id',))
job_runs = MetricDefinition(
    CounterMetricFamily,
    'githubactions_workflow_job_total',
    'Number of workflow job executions',
    ('workflow_id', 'job_name'))
job_successes = MetricDefinition(
    CounterMetricFamily,
    'githubactions_workflow_job_success_total',
    'Number of successful workflow job runs',
    ('workflow_id', 'job_name'))
job_failures = MetricDefinition(
    CounterMetricFamily,
    'githubactions_workflow_job_failure_total',
    'Number of failed workflow job runs',
    ('workflow_id', 'job_name'))

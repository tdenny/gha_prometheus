"""
Where metric state is kept.

The state is plain data which can be represented as JSON::

    {"workflows": {workflow_id: {"runs": 2, "successes": 1, "duration": 19}},
     "jobs": {workflow_id: {job_name: {"runs": 1, "failures": 1}}}}

A key is absent until something is first recorded for it.
"""

from abc import ABC, abstractmethod
from copy import deepcopy
from threading import Lock

# The count which a conclusion adds to, besides the number of runs
CONCLUSION_COUNTS = {'success': 'successes', 'failure': 'failures'}


def empty_state():
    return {'workflows': {}, 'jobs': {}}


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

    @abstractmethod
    def read(self):
        """
        A copy of the current state
        """


class InMemoryStore(Store):
    """
    Keeps state in the memory of this process
    """

    def __init__(self):
        self._state = empty_state()
        # Requests may be handled by concurrent threads
        self._lock = Lock()

    def record_workflow_run(self, workflow_id, conclusion, duration):
        with self._lock:
            workflows = self._state['workflows']
            workflow = workflows.setdefault(str(workflow_id), {})
            self._count(workflow, conclusion)
            workflow['duration'] = duration

    def record_job(self, workflow_id, job_name, conclusion):
        with self._lock:
            jobs = self._state['jobs'].setdefault(str(workflow_id), {})
            self._count(jobs.setdefault(job_name, {}), conclusion)

    def read(self):
        with self._lock:
            return deepcopy(self._state)

    @staticmethod
    def _count(counts, conclusion):
        counts['runs'] = counts.get('runs', 0) + 1
        key = CONCLUSION_COUNTS.get(conclusion)
        if key:
            counts[key] = counts.get(key, 0) + 1


metric_store = InMemoryStore()

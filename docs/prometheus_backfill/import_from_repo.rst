==========================
Import Data From Your Repo
==========================

Seed a local Prometheus with the workflow run and job history of a GitHub
repository.

You need:

* Python 3.12 or later
* the `gh <https://cli.github.com>`__ CLI, logged in with ``gh auth login`` and
  recent enough to support ``gh api --slurp``
* Docker with Compose. These steps have not been tested with Podman.

Run these commands from the root of the project.

Install the app:

.. code-block::

   pip install -r requirements.txt
   pip install -e .

Fetch the run and job history:

.. code-block::

   python -m gha_prometheus.backfill --repo owner/name --output backfill/openmetrics.txt

Load it and start the test stack:

.. code-block::

   docker compose -f docker-compose.yml -f docker-compose.backfill.yml up

Query the imported metrics, such as ``githubactions_workflow_run_total`` or
``githubactions_workflow_job_total``, at http://localhost:9090. Set the time
range to cover the dates printed by the import. To graph them in Grafana, see
`Running Grafana <../../README.rst#running-grafana>`__.

Data is imported only once. To import a new file, first remove the existing
data. **This deletes everything stored by this Prometheus instance.**

.. code-block::

   docker compose -f docker-compose.yml -f docker-compose.backfill.yml down -v

Options
-------

``--repo OWNER/NAME``
   Repository to import. Defaults to the repository of the current directory.

``--since YYYY-MM-DD``
   Import runs created on or after this date. Defaults to 90 days ago.

``--step SECONDS``
   Interval between samples, from 1 to 299. Defaults to 60. A larger step
   creates a smaller file.

``--output FILE``
   File to write. Defaults to ``openmetrics.txt``. The Compose setup reads
   ``backfill/openmetrics.txt``.

Limitations
-----------

* Only the latest attempt of a re-run workflow is counted, along with the jobs
  of that attempt.
* Jobs of runs which have not completed are not imported.
* The file can be large. It grows with the date range and with the number of
  workflows and distinct job names, including each matrix combination. To make
  it smaller, use a later ``--since`` date or a larger ``--step``.
* A run completes when its last job does, so durations may differ slightly from
  those recorded from webhooks. A run with no job completion time falls back to
  its last update time, which can be much later.
* Fetching takes at least one API request per completed run. If you reach the
  GitHub rate limit, no file is written. Use a later ``--since`` date.
* GitHub may return only part of a large date range. The import prints a warning
  when this happens.
* Prometheus is configured to keep one year of data. Older data is not kept.
* Importing a period which Prometheus has already scraped can produce
  conflicting data.
* These steps are for the local Prometheus, not managed Prometheus services.

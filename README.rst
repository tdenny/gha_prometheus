========================================
GitHub Actions Workflow Metrics Listener
========================================

This app listens to webhook events issued from GitHub Actions and publishes
select metrics on an endpoint for Prometheus to harvest.

.. image:: docs/images/demo.png
   :alt: Grafana demo of the metrics graphed

Test Locally
------------

Try it out locally by starting the Flask app or Docker container, then forward
the webhooks with the `GitHub CLI`_.

.. _GitHub CLI: https://docs.github.com/en/webhooks/testing-and-troubleshooting-webhooks/using-the-github-cli-to-forward-webhooks-for-testing#receiving-webhooks-with-github-cli

.. code-block::

   flask --app gha_prometheus.app run --port 8080

.. code-block::

   gh webhook forward --repo tdenny/gha_prometheus \
      --events workflow_run,workflow_job --url "http://localhost:8080/webhook"

Now, ``workflow_run`` and ``workflow_job`` webhook events will be forwarded to
your locally running ``gha_prometheus``. You can inspect the metrics page at
http://localhost:8080/metrics.

GitHub Token
------------

``workflow_job`` events do not include a workflow ID, so the app requests it
from the GitHub API when a job completes. Set ``GITHUB_TOKEN`` in the
environment of the app before starting it:

.. code-block::

   export GITHUB_TOKEN=<your token>

Private repositories require a token. A fine-grained token needs read access to
the repository's Actions. Public repositories work without one, but GitHub then
allows only 60 requests an hour. ``docker-compose.yml`` passes the variable on
to the app.

If a lookup fails, the app records nothing for the job and responds with a 502.
You can redeliver the event from GitHub.

Metrics
-------

Workflow run metrics are labelled with ``workflow_id``:

* ``githubactions_workflow_run_total``
* ``githubactions_workflow_run_success_total``
* ``githubactions_workflow_run_failure_total``
* ``githubactions_workflow_run_duration_seconds``

Workflow job metrics are labelled with ``workflow_id`` and ``job_name``:

* ``githubactions_workflow_job_total``
* ``githubactions_workflow_job_success_total``
* ``githubactions_workflow_job_failure_total``

Import Data From Your Repo
--------------------------

You can seed a local Prometheus with the workflow run and job history of a
GitHub repository. See `backfilling from a repository
<docs/prometheus_backfill/import_from_repo.rst>`__.

Contributing
------------

Install dependencies:

.. code-block::

   pip install -r requirements.txt
   pip install -r requirements-dev.txt
   pip install -e .

Execute unit tests:

.. code-block::

   pytest tests/test_app.py tests/test_backfill.py tests/test_github_api.py tests/test_store.py

Execute integration tests:

.. code-block::

   podman compose -f docker-compose.yml -f docker-compose.test.yml up -d --build
   pytest tests/test_integration.py

Running Grafana
---------------

Execute docker or podman composer to bring up the test stack defined in
``docker-composer.yml``

.. code-block::

   podman compose -f docker-compose.yml up

Run a grafana image in the same container network.

.. code-block::

   podman run --network gha_prometheus_test-network -p 3000:3000 --name grafana grafana/grafana-enterprise

In the Grafana UI, create a datasource to ``http://prometheus:9090``.

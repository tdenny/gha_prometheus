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

   gh webhook forward --repo tdenny/gha_prometheus --events workflow_run --url
   "http://localhost:8080/webhook

Now, `workflow_run` webhook events will be forwarded to your locally running
`gha_prometheus`. You can inspect the metrics page at
http://localhost:8080/metrics.

Import Data From Your Repo
--------------------------

You can seed a local Prometheus with the workflow run history of a GitHub
repository. See `backfilling from a repository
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

   pytest tests/test_app.py tests/test_backfill.py tests/test_github_api.py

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

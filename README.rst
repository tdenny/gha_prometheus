========================================
GitHub Actions Workflow Metrics Listener
========================================

This app listens to webhook events issued from GitHub Actions and publishes
select metrics on an endpoint for Prometheus to harvest.

.. image:: docs/images/demo.png
   :alt: Grafana demo of the metrics graphed

Deployment
----------

To run the app on your own infrastructure, see the `deployment guide
<docs/deployment/index.rst>`__.

Test Locally
------------

Try it out locally by starting the Flask app or Docker container, then forward
the webhooks with the `GitHub CLI`_. The app requires a `webhook secret`_, so
set one in the environment of both commands below, along with a
`metrics token`_.

.. _GitHub CLI: https://docs.github.com/en/webhooks/testing-and-troubleshooting-webhooks/using-the-github-cli-to-forward-webhooks-for-testing#receiving-webhooks-with-github-cli

.. code-block::

   export GHA_PROMETHEUS_WEBHOOK_SECRET=<your secret>
   export GHA_PROMETHEUS_METRICS_TOKEN=<your token>

.. code-block::

   flask --app gha_prometheus.app run --port 8080

.. code-block::

   gh webhook forward --repo tdenny/gha_prometheus \
      --events workflow_run,workflow_job --url "http://localhost:8080/webhook" \
      --secret "$GHA_PROMETHEUS_WEBHOOK_SECRET"

Now, ``workflow_run`` and ``workflow_job`` webhook events will be forwarded to
your locally running ``gha_prometheus``. You can inspect the metrics page at
http://localhost:8080/metrics, sending the `metrics token`_ as a bearer token:

.. code-block::

   curl -H "Authorization: Bearer $GHA_PROMETHEUS_METRICS_TOKEN" \
      http://localhost:8080/metrics

Webhook Secret
--------------

The app checks the ``X-Hub-Signature-256`` header of each delivery against the
secret in ``GHA_PROMETHEUS_WEBHOOK_SECRET``. Use a long random value, such as
the output of ``openssl rand -hex 32``, and give GitHub the same value as the
secret of the webhook. ``docker-compose.yml`` passes the variable on to the
app.

The app responds with a 401 to a delivery which is unsigned or signed with
another secret. If the variable is unset, it responds to every delivery with a
500. In both cases nothing is recorded.

Metrics Token
-------------

The app serves ``/metrics`` only to a request with the header
``Authorization: Bearer <token>``, where the token is the value of
``GHA_PROMETHEUS_METRICS_TOKEN``. Use a long random value, such as the output
of ``openssl rand -hex 32``, and give Prometheus the same value, for example
with ``authorization: credentials:`` in its scrape configuration.
``docker-compose.yml`` passes the variable on to the app. The scrape
configuration in ``tests/prometheus.yml`` which it uses sends the token
``integration-test-token``, so set that value to see metrics in the bundled
Prometheus.

The app responds with a 401 to a request without the token or with another
one. If the variable is unset, it responds to every request for ``/metrics``
with a 500, while ``/webhook`` keeps working.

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

Storage
-------

The app keeps its counts in memory by default, so they are lost when it stops.
To keep them in a DynamoDB table instead, create a table with a string
partition key named ``workflow_id`` and a string sort key named ``series``. The
app does not create the table, and the table should hold nothing else. For
example, with the AWS CLI:

.. code-block::

   aws dynamodb create-table --table-name gha_prometheus \
      --attribute-definitions AttributeName=workflow_id,AttributeType=S \
         AttributeName=series,AttributeType=S \
      --key-schema AttributeName=workflow_id,KeyType=HASH \
         AttributeName=series,KeyType=RANGE \
      --billing-mode PAY_PER_REQUEST

Then set these variables in the environment of the app before starting it:

.. code-block::

   export GHA_PROMETHEUS_STORE=dynamodb
   export GHA_PROMETHEUS_DYNAMODB_TABLE=gha_prometheus

``GHA_PROMETHEUS_STORE`` accepts ``memory`` or ``dynamodb``. Configure the
region and credentials the usual way for AWS, for example with
``AWS_DEFAULT_REGION`` and ``AWS_PROFILE``. The app needs permission for
``dynamodb:UpdateItem`` and ``dynamodb:Scan`` on the table.
``docker-compose.yml`` does not pass any of these variables on to the app.

If a request to the table fails, the app responds with a 500. After a failed
webhook delivery, you can redeliver the event from GitHub. A completion can be
counted twice if it was written but the response from DynamoDB was lost.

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

``docker-compose.test.yml`` runs the app with the ``dynamodb`` store, backed by
DynamoDB Local on port 8000, and creates its table. The table is held in
memory, so its counts are lost when the stack is removed. The integration tests
expect an empty table, so remove the stack before running them again. One test
restarts the app container to check that its metrics are unchanged. It runs
``docker compose``, or ``podman compose`` if ``docker`` is not installed. Set
``COMPOSE_COMMAND`` to use another command.

.. code-block::

   podman compose -f docker-compose.yml -f docker-compose.test.yml down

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

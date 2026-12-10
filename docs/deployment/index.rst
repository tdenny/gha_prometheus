==========
Deployment
==========

``gha_prometheus`` is a container image which you run in your own
infrastructure, such as AWS Lambda, ECS or Kubernetes. This page covers what
every deployment has in common. Guides for particular platforms build on it:

* `AWS serverless deployment <lambda_dynamodb.rst>`__, on Lambda with a
  DynamoDB table

This repository does not contain templates for any platform.

Image
-----

Each release is published to the GitHub Container Registry, for ``linux/amd64``
and ``linux/arm64``.

Requirements
------------

The app serves two endpoints, and both must be reachable over HTTPS:

* ``POST /webhook``, which GitHub calls with each ``workflow_run`` and
  ``workflow_job`` delivery. GitHub must be able to reach it from the
  internet, and gives up on a delivery after 10 seconds.
* ``GET /metrics``, which Prometheus, or a hosted service such as Grafana
  Cloud, scrapes. A hosted service reaches it from the internet too.

Neither endpoint is open. See `Configuration`_ for the secrets which protect
them.

The image listens on port 8080, runs as an unprivileged user and works with a
read-only root filesystem.

Configuration
-------------

The app is configured with environment variables.

``GHA_PROMETHEUS_WEBHOOK_SECRET``
   Required. The secret of the GitHub webhook, used to check the
   ``X-Hub-Signature-256`` header of each delivery. Use a long random value,
   such as the output of ``openssl rand -hex 32``. Without it, the app
   responds to every delivery with a 500.

``GHA_PROMETHEUS_METRICS_TOKEN``
   Required. The bearer token which a scraper must send to ``/metrics``. Use
   a long random value. Without it, the app responds to every request for
   ``/metrics`` with a 500.

``GITHUB_TOKEN``
   A GitHub token used to look up the workflow ID of a job. Required for
   private repositories, where it needs read access to Actions. Public
   repositories work without it, but GitHub allows only 60 requests an hour.

``GHA_PROMETHEUS_STORE``
   Where the counts are kept: ``memory`` (the default) or ``dynamodb``.

``GHA_PROMETHEUS_DYNAMODB_TABLE``
   Required with the ``dynamodb`` store. The name of the table.

Keep the three secrets in the secret store of your platform, not in the image
or in version control.

GitHub Webhook
--------------

In the settings of the repository or organization, add a webhook with:

* Payload URL: the public HTTPS address of the app, ending in ``/webhook``
* Content type: ``application/json``
* Secret: the value of ``GHA_PROMETHEUS_WEBHOOK_SECRET``
* Events: ``Workflow runs`` and ``Workflow jobs``

You can also add the webhook of a repository with the `GitHub CLI
<https://cli.github.com/>`__. Replace ``OWNER/REPO`` and the address, and set
``GHA_PROMETHEUS_WEBHOOK_SECRET`` in your shell first:

.. code-block::

   gh api repos/OWNER/REPO/hooks --input - <<EOF
   {
     "name": "web",
     "active": true,
     "events": ["workflow_run", "workflow_job"],
     "config": {
       "url": "https://gha-prometheus.example.com/webhook",
       "content_type": "json",
       "secret": "$GHA_PROMETHEUS_WEBHOOK_SECRET"
     }
   }
   EOF

This needs admin access to the repository. A classic token needs the
``admin:repo_hook`` scope, and a fine-grained token needs read and write access
to Webhooks. For an organization webhook, use ``orgs/ORG/hooks``, which needs
the ``admin:org_hook`` scope.

Scraping
--------

Point the scraper at ``/metrics`` over HTTPS and send the metrics token as a
bearer token. In a Prometheus scrape configuration, that looks like this:

.. code-block:: yaml

   scrape_configs:
     - job_name: gha_prometheus
       scheme: https
       metrics_path: /metrics
       authorization:
         credentials: <the value of GHA_PROMETHEUS_METRICS_TOKEN>
       static_configs:
         - targets: ['gha-prometheus.example.com']

To use Grafana Cloud as the scraper, see the `Grafana Cloud guide
<grafana_cloud.rst>`__.


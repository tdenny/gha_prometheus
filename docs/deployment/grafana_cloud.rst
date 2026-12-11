=============
Grafana Cloud
=============

This guide connects a deployed ``gha_prometheus`` to Grafana Cloud. GitHub
sends webhook deliveries to the app, and the `Metrics Endpoint integration`_ of
Grafana Cloud scrapes ``/metrics``, so you run no Prometheus of your own.

.. _Metrics Endpoint integration: https://grafana.com/docs/grafana-cloud/monitor-infrastructure/integrations/integration-reference/integration-metrics-endpoint/

You need a Grafana Cloud stack, and the app deployed as described in the
`deployment overview <index.rst>`__. The integration requires a public HTTPS
address with a valid certificate. It does not follow redirects and does not
accept an IP address.

GitHub Webhook
--------------

Add the webhook as described under `GitHub Webhook
<index.rst#github-webhook>`__. Then run a workflow, and check that the app has
recorded it:

.. code-block::

   curl -H "Authorization: Bearer $GHA_PROMETHEUS_METRICS_TOKEN" \
      https://gha-prometheus.example.com/metrics

The response has lines starting with ``githubactions_`` which carry values. A
series appears only after the app has recorded something for it.

Scrape Job
----------

In your Grafana Cloud stack, open **Connections** in the menu, find the
**Metrics Endpoint** tile and add a scrape job with:

* Name: ``gha_prometheus``. Only letters, numbers, dashes and underscores are
  allowed.
* URL: the address of the app, ending in ``/metrics``
* Authentication: ``Bearer``, with the value of
  ``GHA_PROMETHEUS_METRICS_TOKEN``. Enter the token alone, without the
  ``Bearer`` prefix.
* Scrape interval: one minute, which is the default. A shorter interval sends
  more data points per minute, which may affect what you pay.

Test the connection, then save the scrape job. Grafana Cloud starts scraping
once it is saved.

Check the Data
--------------

Wait a few minutes, then run this query in **Explore** with the Prometheus data
source of your stack:

.. code-block::

   githubactions_workflow_run_total

Grafana Cloud adds the name of the scrape job to each series. The integration
reference gives the label as ``job``, while some other Grafana guides use
``scrape_job``, so check the labels in the result before you filter on them.

If the query returns nothing, check that the ``curl`` command above returns
values and that the scrape job passes its connection test. A 401 means the
token is wrong, and a 500 means the app has no ``GHA_PROMETHEUS_METRICS_TOKEN``
or cannot read its store.

Dashboard
---------

`grafana-dashboard.json <../grafana-dashboard.json>`__ is an example to adapt,
not one which works unchanged:

* Its queries select the workflow IDs of one particular repository. Replace
  them with your own, which are the values of the ``workflow_id`` label.
* The panels which rename the duration series match them by their full set of
  labels, including ``job="gha_prometheus"`` and
  ``instance="gha_prometheus:80"``. Your labels differ, so change or remove
  those overrides.

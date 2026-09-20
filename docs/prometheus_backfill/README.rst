Prometheus backfill
===================

Here are the steps to backfill or seed the Prometheus TSDB with historical data
in order to test or explore the visualizations one can create with the metrics
gathered by ``gha_prometheus``.

Generation script
-----------------

``generate_metrics.py`` generates a week's worth of workflow run metrics in
openmetrics format.

**NOTE** the script does create a large text file. (~25M)

.. code-block::

   python generate_metrics.py

Backfill with promtool
----------------------

Use the ``promtool tsdb create-blocks-from openmetrics`` command to backfill the
data. This should be executed in the prometheus working directory. That, or the
``data`` directory created should be copied to the prometheus working directory.

Example execution:

.. code-block::

   $ promtool tsdb create-blocks-from openmetrics /openmetrics.txt
   BLOCK ULID                  MIN TIME       MAX TIME       DURATION     NUM SAMPLES  NUM CHUNKS   NUM SERIES   SIZE
   01M2ZNCSZXM85ZT0B1SPQYZJM1  1789405200000  1789408795001  59m55.001s   2160         18           3            1971
   01M2ZNCT21Q7BCV6D6R4HFZBTF  1789408800000  1789415995001  1h59m55.001s  4320         36           3            3036
   01M2ZNCT3Z3CMTR5D76F6EF9NS  1789416000000  1789423195001  1h59m55.001s  4320         36           3            3040
   ...

After the tsdb data blocks are created, prometheus needs to be restarted.

Testing locally with the `prom/prometheus
<https://hub.docker.com/r/prom/prometheus>`__, I like to run the backfill, then
start `prometheus`.

.. code-block::

   podman run -it \
              --network gha_prometheus_test-network \
              -v ./tests/prometheus.yml:/etc/prometheus/prometheus.yml:Z \
              -v ./openmetrics.txt:/openmetrics.txt \
              -p 9090:9090 \
              --entrypoint /bin/sh \
              prom/prometheus

.. code-block::

   promtool tsdb create-blocks-from openmetrics /openmetrics.txt

.. code-block::

   prometheus --config.file=/etc/prometheus/prometheus.yml

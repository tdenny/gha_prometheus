=========================
AWS Serverless Deployment
=========================

This guide runs ``gha_prometheus`` on AWS Lambda behind a function URL, with the
counts kept in DynamoDB. Read the `deployment overview <index.rst>`__ first, for
the requirements and the configuration which every deployment shares.

The commands use the AWS CLI and Docker. They use the region ``us-east-1``, the
account ``123456789012``, the ``arm64`` architecture and the name
``gha_prometheus``, so replace these with your own. Check that the CLI uses the
same region as the commands, for example by setting ``AWS_DEFAULT_REGION``.

Configuration
-------------

Set ``GHA_PROMETHEUS_STORE=dynamodb`` and ``GHA_PROMETHEUS_DYNAMODB_TABLE``
as described in the overview.

The DynamoDB store reads its region, credentials and any endpoint override from
the standard AWS variables, for example ``AWS_DEFAULT_REGION``. On AWS, prefer
the role of the function or task over access keys.

DynamoDB Table
--------------

The app does not create its table, so create it before the first delivery. It
needs a string partition key named ``workflow_id`` and a string sort key named
``series``. Keep nothing else in the table, because the app scans all of it on
each scrape.

.. code-block::

   aws dynamodb create-table --table-name gha_prometheus \
      --attribute-definitions AttributeName=workflow_id,AttributeType=S \
         AttributeName=series,AttributeType=S \
      --key-schema AttributeName=workflow_id,KeyType=HASH \
         AttributeName=series,KeyType=RANGE \
      --billing-mode PAY_PER_REQUEST

The table holds one item per workflow and one per job. Its size grows only with
the number of workflows and job names, not with the number of runs, so a
repository's worth of data is small. On-demand capacity (``PAY_PER_REQUEST``)
suits the traffic, which is a few writes per workflow run and one scan per
scrape, and it needs no capacity planning. Check the current DynamoDB pricing
and free tier for your account.

Permissions
-----------

The app needs only ``dynamodb:UpdateItem`` to record a completion and
``dynamodb:Scan`` to render ``/metrics``. Save a policy like this as
``dynamodb-policy.json``, replacing the region, account and table name:

.. code-block:: json

   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": ["dynamodb:UpdateItem", "dynamodb:Scan"],
         "Resource": "arn:aws:dynamodb:us-east-1:123456789012:table/gha_prometheus"
       }
     ]
   }

Create a role for the function to run as. Save its trust policy as
``trust-policy.json``:

.. code-block:: json

   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Principal": {"Service": "lambda.amazonaws.com"},
         "Action": "sts:AssumeRole"
       }
     ]
   }

Then create the role, allow it to write logs and attach the table policy:

.. code-block::

   aws iam create-role --role-name gha_prometheus \
      --assume-role-policy-document file://trust-policy.json
   aws iam attach-role-policy --role-name gha_prometheus \
      --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
   aws iam put-role-policy --role-name gha_prometheus \
      --policy-name dynamodb --policy-document file://dynamodb-policy.json

Container Image
---------------

Lambda runs images only from an ECR repository in the region of the function,
and it needs the `AWS Lambda Web Adapter`_ in the image to pass requests to the
app. Build an image which adds the adapter to the published one, and push it to
your own repository.

.. _AWS Lambda Web Adapter: https://github.com/aws/aws-lambda-web-adapter

Save this as ``Dockerfile`` in an empty directory:

.. code-block:: dockerfile

   FROM ghcr.io/tdenny/gha_prometheus:0.1.0

   COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:1.1.0 \
      /lambda-adapter /opt/extensions/lambda-adapter

   # Lambda has no /dev/shm, so keep the worker heartbeat files in /tmp
   CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "8", \
        "--no-control-socket", "--worker-tmp-dir", "/tmp", "gha_prometheus.app:app"]

The adapter forwards requests to port 8080 by default, which is where the app
listens.

In that directory, create the repository, then build and push the image:

.. code-block::

   REGISTRY=123456789012.dkr.ecr.us-east-1.amazonaws.com
   IMAGE=$REGISTRY/gha_prometheus:0.1.0

   aws ecr create-repository --repository-name gha_prometheus
   aws ecr get-login-password |
      docker login --username AWS --password-stdin $REGISTRY
   docker build --platform linux/arm64 --provenance=false -t $IMAGE .
   docker push $IMAGE

Lambda does not accept multi-architecture images, so build for one platform:
``linux/arm64`` or ``linux/amd64``. ``--provenance=false`` stops Docker from
adding an attestation, which would turn the image into an image index.

Log Group
---------

Lambda keeps logs forever unless told otherwise. Create the log group of the
function yourself, with a retention period:

.. code-block::

   aws logs create-log-group --log-group-name /aws/lambda/gha_prometheus
   aws logs put-retention-policy --log-group-name /aws/lambda/gha_prometheus \
      --retention-in-days 30

Function
--------

Set the three secrets in your shell, as described in the overview, then create
the function:

.. code-block::

   aws lambda create-function --function-name gha_prometheus \
      --package-type Image --code ImageUri=$IMAGE \
      --architectures arm64 \
      --role arn:aws:iam::123456789012:role/gha_prometheus \
      --timeout 9 --memory-size 512 \
      --environment "Variables={
         GHA_PROMETHEUS_STORE=dynamodb,
         GHA_PROMETHEUS_DYNAMODB_TABLE=gha_prometheus,
         GHA_PROMETHEUS_WEBHOOK_SECRET=$GHA_PROMETHEUS_WEBHOOK_SECRET,
         GHA_PROMETHEUS_METRICS_TOKEN=$GHA_PROMETHEUS_METRICS_TOKEN,
         GITHUB_TOKEN=$GITHUB_TOKEN}"

* ``--architectures`` is ``arm64`` for a ``linux/arm64`` image and ``x86_64``
  for a ``linux/amd64`` one.
* The timeout is below the 10 seconds which GitHub waits for a delivery.
* Memory also sets the share of CPU, which affects how long a cold start takes.
  512 MB is a starting point.

Lambda encrypts environment variables at rest, but anyone allowed to read the
configuration of the function can see them.

Function URL
------------

Give the function a public HTTPS address. GitHub and the scraper cannot sign
requests for AWS, so the auth type is ``NONE``, and the app checks the webhook
signature and metrics token itself. A public URL needs both of these
permissions:

.. code-block::

   aws lambda create-function-url-config --function-name gha_prometheus \
      --auth-type NONE
   aws lambda add-permission --function-name gha_prometheus \
      --statement-id url --action lambda:InvokeFunctionUrl \
      --principal '*' --function-url-auth-type NONE
   aws lambda add-permission --function-name gha_prometheus \
      --statement-id url-invoke --action lambda:InvokeFunction \
      --principal '*' --invoked-via-function-url

The first command prints the ``FunctionUrl``. Anyone can send requests to it,
and each one is an invocation which you pay for, even when the app rejects it.

Check that the app responds:

.. code-block::

   curl -H "Authorization: Bearer $GHA_PROMETHEUS_METRICS_TOKEN" \
      <FunctionUrl>metrics

Then add the `GitHub webhook <index.rst#github-webhook>`__ with
``<FunctionUrl>webhook`` as its payload URL, and point your scraper at
``<FunctionUrl>metrics``.

Upgrading
---------

Change the version in the ``Dockerfile`` and in ``IMAGE``, build and push as
above, then update the function:

.. code-block::

   aws lambda update-function-code --function-name gha_prometheus \
      --image-uri $IMAGE

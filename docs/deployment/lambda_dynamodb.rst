=========================
AWS Serverless Deployment
=========================

This guide covers the AWS resources for keeping the counts of ``gha_prometheus``
in DynamoDB. Read the `deployment overview <index.rst>`__ first, for the
requirements and the configuration which every deployment shares.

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
``dynamodb:Scan`` to render ``/metrics``. Attach a policy like this to the role
which the app runs as, replacing the region, account and table name:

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

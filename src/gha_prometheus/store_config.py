"""
Select the store from the environment
"""

import os

from gha_prometheus.dynamodb_store import DynamoDBStore
from gha_prometheus.store import InMemoryStore

STORE_VARIABLE = 'GHA_PROMETHEUS_STORE'
TABLE_VARIABLE = 'GHA_PROMETHEUS_DYNAMODB_TABLE'


class StoreConfigError(Exception):
    """
    The environment does not describe a usable store
    """


def create_store():
    """
    The kind of store named by ``GHA_PROMETHEUS_STORE``: ``memory``, which is
    the default, or ``dynamodb``. The latter needs the name of its table in
    ``GHA_PROMETHEUS_DYNAMODB_TABLE``.
    """
    # An empty variable counts as unset
    kind = os.environ.get(STORE_VARIABLE) or 'memory'

    if kind == 'memory':
        return InMemoryStore()

    if kind == 'dynamodb':
        table_name = os.environ.get(TABLE_VARIABLE)
        if not table_name:
            raise StoreConfigError(
                f'{TABLE_VARIABLE} must be set to use the dynamodb store')
        return DynamoDBStore(table_name)

    raise StoreConfigError(
        f"{STORE_VARIABLE} must be 'memory' or 'dynamodb', not {kind!r}")


# The store which the app records to and reads from
metric_store = create_store()

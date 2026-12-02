"""
Check that a request for the metrics carries the shared bearer token
"""

import hmac
import logging
import os

from gha_prometheus.exceptions import (InternalServerErrorNoMetricsToken,
                                       UnauthorizedMetricsToken)

TOKEN_VARIABLE = 'GHA_PROMETHEUS_METRICS_TOKEN'

logger = logging.getLogger(__name__)

def verify_metrics_token(authorization):
    """
    Raise unless ``authorization``, the ``Authorization`` header of a request,
    is ``Bearer`` followed by the token.

    The token is read from ``GHA_PROMETHEUS_METRICS_TOKEN``. Without one,
    every request is rejected.
    """
    token = os.environ.get(TOKEN_VARIABLE)
    if not token:
        logger.error('%s must be set to serve metrics', TOKEN_VARIABLE)
        raise InternalServerErrorNoMetricsToken()

    # Compare in constant time. As bytes, since a header may not be ASCII
    if not hmac.compare_digest(f'Bearer {token}'.encode(),
                               (authorization or '').encode()):
        raise UnauthorizedMetricsToken()

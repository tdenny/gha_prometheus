"""
Check that a webhook delivery was signed with the shared secret
"""

import hashlib
import hmac
import logging
import os

from gha_prometheus.exceptions import (InternalServerErrorNoWebhookSecret,
                                       UnauthorizedSignature)

SECRET_VARIABLE = 'GHA_PROMETHEUS_WEBHOOK_SECRET'

logger = logging.getLogger(__name__)

def verify_signature(body, signature):
    """
    Raise unless ``signature``, the ``X-Hub-Signature-256`` header of a
    delivery, is that of the bytes ``body``.

    The secret is read from ``GHA_PROMETHEUS_WEBHOOK_SECRET``. Without one,
    every delivery is rejected.
    """
    secret = os.environ.get(SECRET_VARIABLE)
    if not secret:
        logger.error('%s must be set to receive webhooks', SECRET_VARIABLE)
        raise InternalServerErrorNoWebhookSecret()

    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    # Compare in constant time. As bytes, since a header may not be ASCII
    if not hmac.compare_digest(f'sha256={digest}'.encode(),
                               (signature or '').encode()):
        raise UnauthorizedSignature()

import json
from flask import Response
from werkzeug.exceptions import (BadGateway, BadRequest, InternalServerError,
                                 Unauthorized)

class BadRequestMissingField(BadRequest):
    """
    Bad Request with contextual information on missing fields
    """

    def __init__(self, missing_fields=[]):
        rendered_missing_fields = []
        for missing_field in missing_fields:
            rendered_missing_fields.append({
                "field": missing_field,
                "message": f"Field '{missing_field}' is required."
                })

        json_response = json.dumps(
                {
                    "status_code": self.code,
                    "message": "Invalid request payload",
                    "errors": rendered_missing_fields
                }
            )
        response = Response(json_response,
                            self.code,
                            content_type="application/json")
        super().__init__(response=response)

class BadGatewayGitHubAPI(BadGateway):
    """
    Bad Gateway for a failed GitHub API request
    """

    def __init__(self):
        json_response = json.dumps(
                {
                    "status_code": self.code,
                    "message": "GitHub API request failed"
                }
            )
        response = Response(json_response,
                            self.code,
                            content_type="application/json")
        super().__init__(response=response)

class UnauthorizedSignature(Unauthorized):
    """
    Unauthorized for a missing or incorrect webhook signature
    """

    def __init__(self):
        json_response = json.dumps(
                {
                    "status_code": self.code,
                    "message": "Missing or invalid X-Hub-Signature-256 header"
                }
            )
        response = Response(json_response,
                            self.code,
                            content_type="application/json")
        super().__init__(response=response)

class InternalServerErrorNoWebhookSecret(InternalServerError):
    """
    Internal Server Error for an app without a webhook secret
    """

    def __init__(self):
        json_response = json.dumps(
                {
                    "status_code": self.code,
                    "message": "Webhook secret is not configured"
                }
            )
        response = Response(json_response,
                            self.code,
                            content_type="application/json")
        super().__init__(response=response)

class UnauthorizedMetricsToken(Unauthorized):
    """
    Unauthorized for a missing or incorrect bearer token on the metrics
    """

    def __init__(self):
        json_response = json.dumps(
                {
                    "status_code": self.code,
                    "message": "Missing or invalid bearer token"
                }
            )
        response = Response(json_response,
                            self.code,
                            content_type="application/json",
                            headers={"WWW-Authenticate": "Bearer"})
        super().__init__(response=response)

class InternalServerErrorNoMetricsToken(InternalServerError):
    """
    Internal Server Error for an app without a metrics token
    """

    def __init__(self):
        json_response = json.dumps(
                {
                    "status_code": self.code,
                    "message": "Metrics token is not configured"
                }
            )
        response = Response(json_response,
                            self.code,
                            content_type="application/json")
        super().__init__(response=response)

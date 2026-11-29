import json
from flask import Response
from werkzeug.exceptions import BadGateway, BadRequest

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

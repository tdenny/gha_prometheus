import pytest
from moto import mock_aws


@pytest.fixture
def aws(monkeypatch):
    """
    Replace AWS with moto, ignoring any AWS configuration of this machine
    """
    for name in ('AWS_PROFILE', 'AWS_ENDPOINT_URL',
                 'AWS_ENDPOINT_URL_DYNAMODB'):
        monkeypatch.delenv(name, raising=False)
    for name, value in (('AWS_ACCESS_KEY_ID', 'testing'),
                        ('AWS_SECRET_ACCESS_KEY', 'testing'),
                        ('AWS_SESSION_TOKEN', 'testing'),
                        ('AWS_DEFAULT_REGION', 'us-east-1')):
        monkeypatch.setenv(name, value)

    with mock_aws():
        yield

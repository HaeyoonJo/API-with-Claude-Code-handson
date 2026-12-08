"""Shared fixtures.

Both Lambda functions build their clients at import time: the CRUD function creates a
boto3 DynamoDB resource, and the authorizer creates a PyJWKClient. So the region,
dummy credentials, and the mocked table all have to be in place *before* the module
under test is imported, which is why each handler is loaded inside its fixture.

Both files are named handler.py, so they are loaded by path under distinct module
names rather than through sys.path.
"""

import importlib.util
import os
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

TABLE_NAME = "workshop-users"
# Mirrors the index in infrastructure/dynamodb.tf and EMAIL_INDEX_NAME in the handler.
EMAIL_INDEX_NAME = "email-index"

USER_POOL_ID = "us-west-2_testpool"
ISSUER = f"https://cognito-idp.us-west-2.amazonaws.com/{USER_POOL_ID}"
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"
APP_CLIENT_ID = "test-app-client-id"

SRC = Path(__file__).resolve().parents[2] / "src"

# The function creates its boto3 resource at import time, so a region must be set.
if not os.environ.get("AWS_DEFAULT_REGION"):
    os.environ["AWS_DEFAULT_REGION"] = os.environ.get("AWS_REGION", "us-east-1")

# Never let a test reach a real account.
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ.setdefault("AWS_SESSION_TOKEN", "testing")
os.environ.setdefault("AWS_SECURITY_TOKEN", "testing")


def _load(module_name, path):
    """Import a handler by file path, so the two handler.py files cannot collide."""
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _create_table():
    boto3.resource("dynamodb").create_table(
        TableName=TABLE_NAME,
        KeySchema=[{"AttributeName": "userid", "KeyType": "HASH"}],
        AttributeDefinitions=[
            {"AttributeName": "userid", "AttributeType": "S"},
            # Key of email-index, so it needs a declaration.
            {"AttributeName": "email", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
        GlobalSecondaryIndexes=[
            {
                "IndexName": EMAIL_INDEX_NAME,
                "KeySchema": [{"AttributeName": "email", "KeyType": "HASH"}],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )


@pytest.fixture
def users(monkeypatch):
    """The CRUD handler, bound to a freshly mocked, empty workshop-users table."""
    monkeypatch.setenv("USERS_TABLE_NAME", TABLE_NAME)
    with mock_aws():
        _create_table()
        yield _load("users_handler", SRC / "users" / "handler.py")
    sys.modules.pop("users_handler", None)


@pytest.fixture
def authorizer(monkeypatch):
    """The authorizer handler. No network: the JWKS client is patched by each test."""
    monkeypatch.setenv("COGNITO_JWKS_URL", JWKS_URL)
    monkeypatch.setenv("COGNITO_ISSUER", ISSUER)
    monkeypatch.setenv("COGNITO_APP_CLIENT_ID", APP_CLIENT_ID)
    yield _load("authorizer_handler", SRC / "authorizer" / "handler.py")
    sys.modules.pop("authorizer_handler", None)


@pytest.fixture(scope="session")
def rsa_private_key():
    """Signing key generated in-process, so no test ever calls Cognito."""
    from cryptography.hazmat.primitives.asymmetric import rsa

    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="session")
def other_rsa_private_key():
    """A second key, for producing a token whose signature cannot verify."""
    from cryptography.hazmat.primitives.asymmetric import rsa

    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def sign_token(rsa_private_key):
    """Build and sign an access token, overriding any claim."""
    import jwt

    def _sign(key=None, **overrides):
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        claims = {
            "sub": "11111111-2222-3333-4444-555555555555",
            "iss": ISSUER,
            "client_id": APP_CLIENT_ID,
            "token_use": "access",
            "scope": "aws.cognito.signin.user.admin",
            "iat": now,
            "exp": now + timedelta(hours=1),
        }
        claims.update(overrides)
        return jwt.encode(claims, key or rsa_private_key, algorithm="RS256")

    return _sign


@pytest.fixture
def patch_jwks(rsa_private_key):
    """Point the module-level JWKS client at the locally generated public key."""

    def _patch(monkeypatch, module, key=None):
        class _SigningKey:
            def __init__(self, k):
                self.key = k

        public_key = (key or rsa_private_key).public_key()
        monkeypatch.setattr(
            module.JWKS_CLIENT,
            "get_signing_key_from_jwt",
            lambda token: _SigningKey(public_key),
        )

    return _patch


def proxy_event(method, resource, body=None, userid=None, query=None):
    """Minimal API Gateway REST proxy event.

    pathParameters and queryStringParameters are None, not {}, when the request
    carries neither — that is what API Gateway actually sends, and the handler
    has to cope with it.
    """
    return {
        "httpMethod": method,
        "resource": resource,
        "pathParameters": {"userid": userid} if userid else None,
        "queryStringParameters": query,
        "body": body,
    }


class Context:
    """Stand-in for the Lambda context object."""

    aws_request_id = "test-request-id"


@pytest.fixture
def context():
    return Context()

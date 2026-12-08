"""Unit tests for the Lambda TOKEN authorizer.

Tokens are signed with an RSA key generated inside the test process and the
module-level JWKS client is patched, so no test calls Cognito or any network service.
"""

from datetime import datetime, timedelta, timezone

import jwt
import pytest

from conftest import APP_CLIENT_ID, ISSUER

METHOD_ARN = "arn:aws:execute-api:us-west-2:123456789012:abc123xyz/prod/GET/users"
EXPECTED_RESOURCE = "arn:aws:execute-api:us-west-2:123456789012:abc123xyz/prod/*/*"


def event(token):
    return {"type": "TOKEN", "authorizationToken": token, "methodArn": METHOD_ARN}


# --- the allow path ---------------------------------------------------------


def test_valid_access_token_returns_allow_policy(authorizer, sign_token, patch_jwks, monkeypatch, context):
    patch_jwks(monkeypatch, authorizer)

    result = authorizer.lambda_handler(event(sign_token()), context)

    statement = result["policyDocument"]["Statement"][0]
    assert statement["Effect"] == "Allow"
    assert statement["Action"] == "execute-api:Invoke"
    assert result["principalId"] == "11111111-2222-3333-4444-555555555555"
    assert result["policyDocument"]["Version"] == "2012-10-17"


def test_policy_covers_every_method_in_the_stage(authorizer, sign_token, patch_jwks, monkeypatch, context):
    patch_jwks(monkeypatch, authorizer)

    result = authorizer.lambda_handler(event(sign_token()), context)

    resource = result["policyDocument"]["Statement"][0]["Resource"]
    assert resource == EXPECTED_RESOURCE
    assert resource.endswith("/prod/*/*")
    # The verb and path from the incoming methodArn are not carried through.
    assert "/GET/" not in resource
    assert not resource.endswith("/users")


@pytest.mark.parametrize(
    "arn,expected",
    [
        (
            "arn:aws:execute-api:us-west-2:123456789012:abc123xyz/prod/DELETE/users/abc-123",
            "arn:aws:execute-api:us-west-2:123456789012:abc123xyz/prod/*/*",
        ),
        (
            "arn:aws:execute-api:eu-west-1:999999999999:zzz999/prod/POST/users",
            "arn:aws:execute-api:eu-west-1:999999999999:zzz999/prod/*/*",
        ),
    ],
)
def test_policy_resource_is_derived_from_the_method_arn(
    authorizer, sign_token, patch_jwks, monkeypatch, context, arn, expected
):
    patch_jwks(monkeypatch, authorizer)

    result = authorizer.lambda_handler(
        {"type": "TOKEN", "authorizationToken": sign_token(), "methodArn": arn}, context
    )

    assert result["policyDocument"]["Statement"][0]["Resource"] == expected


def test_context_carries_sub_and_client_id(authorizer, sign_token, patch_jwks, monkeypatch, context):
    patch_jwks(monkeypatch, authorizer)

    result = authorizer.lambda_handler(event(sign_token()), context)

    assert result["context"]["sub"] == "11111111-2222-3333-4444-555555555555"
    assert result["context"]["client_id"] == APP_CLIENT_ID


def test_bearer_prefix_is_accepted(authorizer, sign_token, patch_jwks, monkeypatch, context):
    patch_jwks(monkeypatch, authorizer)

    token = sign_token()
    for header in (f"Bearer {token}", f"bearer {token}", f"  Bearer   {token}  "):
        result = authorizer.lambda_handler(event(header), context)
        assert result["policyDocument"]["Statement"][0]["Effect"] == "Allow"


# --- the deny paths ---------------------------------------------------------


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(None, id="missing"),
        pytest.param("", id="empty"),
        pytest.param("   ", id="whitespace"),
        pytest.param("Bearer", id="bearer-with-no-token"),
        pytest.param("Bearer ", id="bearer-with-trailing-space"),
    ],
)
def test_missing_token_is_unauthorized(authorizer, context, token):
    with pytest.raises(Exception, match="Unauthorized"):
        authorizer.lambda_handler(event(token), context)


def test_malformed_token_is_unauthorized(authorizer, patch_jwks, monkeypatch, context):
    patch_jwks(monkeypatch, authorizer)

    with pytest.raises(Exception, match="Unauthorized"):
        authorizer.lambda_handler(event("not.a.jwt"), context)


def test_wrong_signature_is_unauthorized(
    authorizer, sign_token, patch_jwks, monkeypatch, context, other_rsa_private_key
):
    # Verify against the real key, but sign with a different one.
    patch_jwks(monkeypatch, authorizer)
    token = sign_token(key=other_rsa_private_key)

    with pytest.raises(Exception, match="Unauthorized"):
        authorizer.lambda_handler(event(token), context)


def test_expired_token_is_unauthorized(authorizer, sign_token, patch_jwks, monkeypatch, context):
    patch_jwks(monkeypatch, authorizer)
    past = datetime.now(timezone.utc) - timedelta(hours=2)
    token = sign_token(iat=past, exp=past + timedelta(hours=1))

    with pytest.raises(Exception, match="Unauthorized"):
        authorizer.lambda_handler(event(token), context)


def test_id_token_is_unauthorized(authorizer, sign_token, patch_jwks, monkeypatch, context):
    """Only access tokens are accepted, so token_use must be 'access'."""
    patch_jwks(monkeypatch, authorizer)

    with pytest.raises(Exception, match="Unauthorized"):
        authorizer.lambda_handler(event(sign_token(token_use="id")), context)


def test_missing_token_use_is_unauthorized(authorizer, sign_token, patch_jwks, monkeypatch, context):
    patch_jwks(monkeypatch, authorizer)

    with pytest.raises(Exception, match="Unauthorized"):
        authorizer.lambda_handler(event(sign_token(token_use=None)), context)


def test_wrong_client_id_is_unauthorized(authorizer, sign_token, patch_jwks, monkeypatch, context):
    patch_jwks(monkeypatch, authorizer)

    with pytest.raises(Exception, match="Unauthorized"):
        authorizer.lambda_handler(event(sign_token(client_id="some-other-client")), context)


def test_wrong_issuer_is_unauthorized(authorizer, sign_token, patch_jwks, monkeypatch, context):
    patch_jwks(monkeypatch, authorizer)

    with pytest.raises(Exception, match="Unauthorized"):
        authorizer.lambda_handler(
            event(sign_token(iss="https://cognito-idp.us-west-2.amazonaws.com/us-west-2_someoneelse")),
            context,
        )


def test_signing_key_not_found_is_unauthorized(authorizer, sign_token, monkeypatch, context):
    def boom(token):
        raise jwt.exceptions.PyJWKClientError("no key for kid")

    monkeypatch.setattr(authorizer.JWKS_CLIENT, "get_signing_key_from_jwt", boom)

    with pytest.raises(Exception, match="Unauthorized"):
        authorizer.lambda_handler(event(sign_token()), context)


# --- logging ----------------------------------------------------------------


def test_rejection_logs_a_reason_and_never_the_token(authorizer, sign_token, patch_jwks, monkeypatch, context, caplog):
    patch_jwks(monkeypatch, authorizer)
    token = sign_token(token_use="id")

    with caplog.at_level("WARNING"):
        with pytest.raises(Exception, match="Unauthorized"):
            authorizer.lambda_handler(event(token), context)

    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert record.reason == "wrong_token_use"
    assert record.effect == "Deny"

    rendered = record.getMessage() + str(record.__dict__)
    assert token not in rendered
    assert token[:20] not in rendered


def test_acceptance_logs_one_line_without_the_token(authorizer, sign_token, patch_jwks, monkeypatch, context, caplog):
    patch_jwks(monkeypatch, authorizer)
    token = sign_token()

    with caplog.at_level("INFO"):
        authorizer.lambda_handler(event(token), context)

    lines = [r for r in caplog.records if r.name == "root"]
    assert len(lines) == 1
    assert lines[0].effect == "Allow"
    assert lines[0].client_id == APP_CLIENT_ID
    assert token[:20] not in str(lines[0].__dict__)


def test_jwks_client_is_created_once_at_module_level(authorizer, sign_token, patch_jwks, monkeypatch, context):
    """A warm container must reuse the module-level client rather than refetch the key set."""
    calls = []
    original = authorizer.JWKS_CLIENT

    patch_jwks(monkeypatch, authorizer)
    real = authorizer.JWKS_CLIENT.get_signing_key_from_jwt

    def counting(token):
        calls.append(token)
        return real(token)

    monkeypatch.setattr(authorizer.JWKS_CLIENT, "get_signing_key_from_jwt", counting)

    for _ in range(3):
        authorizer.lambda_handler(event(sign_token()), context)

    # Same client object across requests, and the URL came from the environment.
    assert authorizer.JWKS_CLIENT is original
    assert "jwks.json" in authorizer.JWKS_URL
    assert len(calls) == 3

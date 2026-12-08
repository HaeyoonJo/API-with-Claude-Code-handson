"""Lambda TOKEN authorizer for the Users Service.

Accepts only Cognito access tokens issued for this app client. The JWKS client is
created at module level so a warm container never refetches the key set.

Nothing here ever logs the token, any part of it, or the Authorization header.
"""

import logging
import os

import jwt
from jwt import PyJWKClient

logger = logging.getLogger()
logger.setLevel(logging.INFO)

JWKS_URL = os.environ["COGNITO_JWKS_URL"]
ISSUER = os.environ["COGNITO_ISSUER"]
CLIENT_ID = os.environ["COGNITO_APP_CLIENT_ID"]

# Module level: reused by every request this execution environment handles.
JWKS_CLIENT = PyJWKClient(JWKS_URL)

BEARER_PREFIX = "bearer "


def _reject(reason):
    """Log why the token was refused, then raise what API Gateway turns into a 401."""
    logger.warning("token rejected", extra={"reason": reason, "effect": "Deny"})
    raise Exception("Unauthorized")


def _extract_token(event):
    raw = event.get("authorizationToken") or ""
    raw = raw.strip()

    if raw.lower().startswith(BEARER_PREFIX):
        raw = raw[len(BEARER_PREFIX):].strip()

    if not raw:
        _reject("missing_token")

    return raw


def _policy(method_arn, principal_id, claims):
    """Allow policy covering every method and path in this stage.

    methodArn is arn:aws:execute-api:<region>:<account>:<api-id>/<stage>/<VERB>/<path>,
    so the verb and path are replaced with wildcards.
    """
    arn_parts = method_arn.split(":")
    api_id, stage = arn_parts[5].split("/")[0:2]
    resource = f"{':'.join(arn_parts[0:5])}:{api_id}/{stage}/*/*"

    return {
        "principalId": principal_id,
        "policyDocument": {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Action": "execute-api:Invoke",
                    "Effect": "Allow",
                    "Resource": resource,
                }
            ],
        },
        "context": {
            "sub": principal_id,
            "client_id": claims.get("client_id", ""),
        },
    }


def lambda_handler(event, context):
    token = _extract_token(event)

    try:
        signing_key = JWKS_CLIENT.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=ISSUER,
            # Access tokens carry client_id rather than aud, so audience is checked below.
            options={"verify_aud": False},
        )
    except jwt.ExpiredSignatureError:
        _reject("expired")
    except jwt.InvalidIssuerError:
        _reject("invalid_issuer")
    except jwt.InvalidSignatureError:
        _reject("invalid_signature")
    except jwt.exceptions.PyJWKClientError:
        _reject("signing_key_not_found")
    except jwt.DecodeError:
        _reject("malformed_token")
    except jwt.InvalidTokenError:
        _reject("invalid_token")

    if claims.get("token_use") != "access":
        _reject("wrong_token_use")

    if claims.get("client_id") != CLIENT_ID:
        _reject("wrong_client_id")

    principal_id = claims.get("sub", "unknown")
    logger.info(
        "token accepted",
        extra={
            "sub": principal_id,
            "client_id": claims.get("client_id"),
            "effect": "Allow",
            "request_id": getattr(context, "aws_request_id", None),
        },
    )

    return _policy(event["methodArn"], principal_id, claims)

"""CRUD Lambda function for the Users Service.

Standard library and boto3 only, so this function has no requirements.txt.
"""

import json
import logging
import os
import uuid
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Keep the SDK's own INFO chatter out of the log, so each request really is one line.
logging.getLogger("boto3").setLevel(logging.WARNING)
logging.getLogger("botocore").setLevel(logging.WARNING)

TABLE_NAME = os.environ["USERS_TABLE_NAME"]
table = boto3.resource("dynamodb").Table(TABLE_NAME)

# The email GSI backing GET /users/search. Defined in infrastructure/dynamodb.tf;
# the name is part of that contract, so it is a constant rather than a setting.
EMAIL_INDEX_NAME = "email-index"

CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
}

NOT_FOUND_MESSAGE = "User not found"

# Generic on purpose: the response never carries AWS error text, the table name,
# or a stack trace. Those go to the log line instead.
INTERNAL_ERROR_MESSAGE = "Internal server error"

# Only these attributes are accepted from a client; anything else is dropped.
EDITABLE_FIELDS = ("name", "email")


class ValidationError(Exception):
    """The request body is missing, malformed, or fails field validation."""


def _response(status, body):
    """Build an API Gateway proxy response carrying the CORS header."""
    return {
        "statusCode": status,
        "headers": dict(CORS_HEADERS),
        "body": json.dumps(body, default=str),
    }


def _parse_body(event):
    """Return the request body as a dict, or raise ValidationError."""
    raw = event.get("body")
    if raw is None or raw == "":
        raise ValidationError("Request body is required")

    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        raise ValidationError("Request body must be valid JSON")

    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object")

    return payload


def _validate(payload):
    """Return the accepted (name, email), or raise ValidationError.

    Attributes outside EDITABLE_FIELDS are ignored and never persisted.
    """
    values = []
    for field in EDITABLE_FIELDS:
        value = payload.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValidationError(f"'{field}' must be a non-empty string")
        values.append(value.strip())

    return tuple(values)


def _now():
    """Current time as an ISO 8601 string in UTC."""
    return datetime.now(timezone.utc).isoformat()


def list_users(event):
    """GET /users — one scan page; pagination is out of MVP scope."""
    result = table.scan()
    return _response(200, result.get("Items", []))


def search_users(event):
    """GET /users/search?email=<value> — exact-match lookup on the email GSI.

    Queries email-index instead of scanning the table. API Gateway omits
    queryStringParameters entirely (null) when the request carries no query
    string, so the fallback to {} comes before reading the parameter.

    One query page, like list_users: pagination is out of MVP scope.
    """
    email = (event.get("queryStringParameters") or {}).get("email")
    if not isinstance(email, str) or not email.strip():
        raise ValidationError("'email' query parameter is required")

    # create_user and update_user store the stripped value, so the search term is
    # stripped too; otherwise a padded query string could never match a record.
    result = table.query(
        IndexName=EMAIL_INDEX_NAME,
        KeyConditionExpression=Key("email").eq(email.strip()),
    )

    # No match is an empty list with a 200, not a 404: this is a collection.
    return _response(200, result.get("Items", []))


def create_user(event):
    """POST /users — the userid is generated here, never taken from the client."""
    name, email = _validate(_parse_body(event))

    now = _now()
    item = {
        "userid": str(uuid.uuid4()),
        "name": name,
        "email": email,
        "createdAt": now,
        "updatedAt": now,
    }
    table.put_item(Item=item)

    return _response(201, item)


def _path_userid(event):
    """Return the {userid} path parameter, or raise ValidationError."""
    userid = (event.get("pathParameters") or {}).get("userid")
    if not isinstance(userid, str) or not userid.strip():
        raise ValidationError("'userid' path parameter is required")
    return userid


def get_user(event):
    """GET /users/{userid}."""
    userid = _path_userid(event)

    item = table.get_item(Key={"userid": userid}).get("Item")
    if item is None:
        return _response(404, {"message": NOT_FOUND_MESSAGE})

    return _response(200, item)


def update_user(event):
    """PUT /users/{userid} — a full replace via put_item.

    The role does not allow dynamodb:UpdateItem, so the stored createdAt is read
    first and carried into the replacement item. The body is validated before the
    read, so a malformed request costs no DynamoDB call.
    """
    userid = _path_userid(event)
    name, email = _validate(_parse_body(event))

    existing = table.get_item(Key={"userid": userid}).get("Item")
    if existing is None:
        return _response(404, {"message": NOT_FOUND_MESSAGE})

    item = {
        "userid": userid,
        "name": name,
        "email": email,
        "createdAt": existing["createdAt"],
        "updatedAt": _now(),
    }
    table.put_item(Item=item)

    return _response(200, item)


def delete_user(event):
    """DELETE /users/{userid} — confirms the record exists, so an unknown id is a 404."""
    userid = _path_userid(event)

    if table.get_item(Key={"userid": userid}).get("Item") is None:
        return _response(404, {"message": NOT_FOUND_MESSAGE})

    table.delete_item(Key={"userid": userid})

    return _response(200, {})


ROUTES = {
    ("GET", "/users"): list_users,
    ("POST", "/users"): create_user,
    # API Gateway matches the literal "search" segment ahead of the {userid}
    # variable, so this resource never collides with GET /users/{userid}.
    ("GET", "/users/search"): search_users,
    ("GET", "/users/{userid}"): get_user,
    ("PUT", "/users/{userid}"): update_user,
    ("DELETE", "/users/{userid}"): delete_user,
}


def _log_fields(event, context, status):
    """Fields for the one log line this request emits.

    The event itself and the Authorization header are deliberately absent.
    """
    return {
        "http_method": event.get("httpMethod"),
        "resource": event.get("resource"),
        "userid": (event.get("pathParameters") or {}).get("userid"),
        "status_code": status,
        "request_id": getattr(context, "aws_request_id", None),
    }


def lambda_handler(event, context):
    handler = ROUTES.get((event.get("httpMethod"), event.get("resource")))

    try:
        if handler is None:
            response = _response(404, {"message": "Not found"})
        else:
            response = handler(event)
    except ValidationError as exc:
        response = _response(400, {"message": str(exc)})
    except ClientError:
        # logger.exception is this request's single log line: it carries the AWS
        # error and the traceback, neither of which reaches the client.
        logger.exception("request failed", extra=_log_fields(event, context, 500))
        return _response(500, {"message": INTERNAL_ERROR_MESSAGE})

    logger.info("request handled", extra=_log_fields(event, context, response["statusCode"]))

    return response

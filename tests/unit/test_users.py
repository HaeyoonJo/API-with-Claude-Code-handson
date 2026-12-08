"""Unit tests for the CRUD function, against a moto-mocked DynamoDB table."""

import json

import pytest
from botocore.exceptions import ClientError

from conftest import EMAIL_INDEX_NAME, TABLE_NAME, Context, proxy_event

COLLECTION = "/users"
ITEM = "/users/{userid}"
SEARCH = "/users/search"
UNKNOWN_ID = "00000000-0000-4000-8000-000000000000"


def body_of(response):
    return json.loads(response["body"])


def create(users, context, name="Ada Lovelace", email="ada@example.com"):
    response = users.lambda_handler(
        proxy_event("POST", COLLECTION, json.dumps({"name": name, "email": email})), context
    )
    assert response["statusCode"] == 201
    return body_of(response)


# --- responses carry CORS on every path -------------------------------------


def test_every_response_carries_cors_and_no_credentials(users, context):
    record = create(users, context)
    responses = [
        users.lambda_handler(proxy_event("GET", COLLECTION), context),
        users.lambda_handler(proxy_event("GET", ITEM, userid=record["userid"]), context),
        users.lambda_handler(proxy_event("GET", ITEM, userid=UNKNOWN_ID), context),
        users.lambda_handler(proxy_event("POST", COLLECTION, "{"), context),
        users.lambda_handler(proxy_event("GET", SEARCH, query={"email": record["email"]}), context),
        users.lambda_handler(proxy_event("GET", SEARCH), context),
        users.lambda_handler(proxy_event("PATCH", "/nope"), context),
    ]
    for response in responses:
        assert response["headers"]["Access-Control-Allow-Origin"] == "*"
        assert response["headers"]["Content-Type"] == "application/json"
        assert "Access-Control-Allow-Credentials" not in response["headers"]


# --- create -----------------------------------------------------------------


def test_create_generates_uuid4_and_matching_timestamps(users, context):
    record = create(users, context)

    import uuid

    assert str(uuid.UUID(record["userid"], version=4)) == record["userid"]
    assert record["createdAt"] == record["updatedAt"]
    assert record["createdAt"].endswith("+00:00")
    assert set(record) == {"userid", "name", "email", "createdAt", "updatedAt"}


def test_create_persists_the_record(users, context):
    record = create(users, context)

    stored = users.table.get_item(Key={"userid": record["userid"]})["Item"]
    assert stored["name"] == "Ada Lovelace"
    assert stored["email"] == "ada@example.com"


def test_create_drops_unknown_attributes(users, context):
    response = users.lambda_handler(
        proxy_event(
            "POST",
            COLLECTION,
            json.dumps({"name": "Ada", "email": "ada@example.com", "admin": True, "userid": "mine"}),
        ),
        context,
    )

    record = body_of(response)
    assert "admin" not in record
    assert record["userid"] != "mine"


def test_create_strips_surrounding_whitespace(users, context):
    record = body_of(
        users.lambda_handler(
            proxy_event("POST", COLLECTION, json.dumps({"name": "  Ada  ", "email": " a@b.c "})),
            context,
        )
    )
    assert record["name"] == "Ada"
    assert record["email"] == "a@b.c"


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(None, id="no-body"),
        pytest.param("", id="empty-body"),
        pytest.param("{", id="malformed-json"),
        pytest.param("[]", id="json-array"),
        pytest.param('"a string"', id="json-string"),
        pytest.param(json.dumps({}), id="empty-object"),
        pytest.param(json.dumps({"name": "Ada"}), id="missing-email"),
        pytest.param(json.dumps({"email": "a@b.c"}), id="missing-name"),
        pytest.param(json.dumps({"name": "", "email": "a@b.c"}), id="empty-name"),
        pytest.param(json.dumps({"name": "   ", "email": "a@b.c"}), id="whitespace-name"),
        pytest.param(json.dumps({"name": "Ada", "email": ""}), id="empty-email"),
        pytest.param(json.dumps({"name": 1, "email": "a@b.c"}), id="non-string-name"),
        pytest.param(json.dumps({"name": "Ada", "email": None}), id="null-email"),
    ],
)
def test_create_rejects_invalid_bodies(users, context, body):
    response = users.lambda_handler(proxy_event("POST", COLLECTION, body), context)

    assert response["statusCode"] == 400
    assert "message" in body_of(response)
    # Nothing was written.
    assert users.table.scan()["Count"] == 0


# --- list -------------------------------------------------------------------


def test_list_is_empty_array_when_table_is_empty(users, context):
    response = users.lambda_handler(proxy_event("GET", COLLECTION), context)

    assert response["statusCode"] == 200
    assert body_of(response) == []


def test_list_returns_every_record(users, context):
    created = {create(users, context, name=f"User {n}", email=f"u{n}@example.com")["userid"] for n in range(3)}

    response = users.lambda_handler(proxy_event("GET", COLLECTION), context)

    assert response["statusCode"] == 200
    assert {record["userid"] for record in body_of(response)} == created


# --- search by email --------------------------------------------------------


def test_search_returns_the_matching_record(users, context):
    record = create(users, context, email="ada@example.com")
    create(users, context, name="Grace Hopper", email="grace@example.com")

    response = users.lambda_handler(
        proxy_event("GET", SEARCH, query={"email": "ada@example.com"}), context
    )

    assert response["statusCode"] == 200
    assert body_of(response) == [record]


def test_search_returns_every_record_sharing_an_email(users, context):
    """email is a GSI partition key, not a unique constraint: duplicates all come back."""
    first = create(users, context, name="Ada", email="shared@example.com")
    second = create(users, context, name="Ada Again", email="shared@example.com")

    response = users.lambda_handler(
        proxy_event("GET", SEARCH, query={"email": "shared@example.com"}), context
    )

    assert response["statusCode"] == 200
    assert {r["userid"] for r in body_of(response)} == {first["userid"], second["userid"]}


def test_search_without_a_match_is_200_and_an_empty_list(users, context):
    create(users, context, email="ada@example.com")

    response = users.lambda_handler(
        proxy_event("GET", SEARCH, query={"email": "nobody@example.com"}), context
    )

    assert response["statusCode"] == 200
    assert body_of(response) == []


def test_search_on_an_empty_table_is_200_and_an_empty_list(users, context):
    response = users.lambda_handler(
        proxy_event("GET", SEARCH, query={"email": "nobody@example.com"}), context
    )

    assert response["statusCode"] == 200
    assert body_of(response) == []


@pytest.mark.parametrize(
    "query",
    [
        pytest.param(None, id="no-query-string"),
        pytest.param({}, id="empty-query-string"),
        pytest.param({"name": "Ada"}, id="wrong-parameter"),
        pytest.param({"email": ""}, id="empty-email"),
        pytest.param({"email": "   "}, id="whitespace-email"),
        pytest.param({"email": None}, id="null-email"),
    ],
)
def test_search_without_a_usable_email_parameter_is_400(users, context, query):
    response = users.lambda_handler(proxy_event("GET", SEARCH, query=query), context)

    assert response["statusCode"] == 400
    assert "message" in body_of(response)


def test_search_strips_whitespace_so_it_matches_the_stored_value(users, context):
    """create stores the stripped email, so the search term is stripped to match."""
    record = create(users, context, email="ada@example.com")

    response = users.lambda_handler(
        proxy_event("GET", SEARCH, query={"email": "  ada@example.com  "}), context
    )

    assert response["statusCode"] == 200
    assert body_of(response) == [record]


def test_search_queries_the_index_and_never_scans(users, context, monkeypatch):
    """Acceptance criterion 5: the search uses the GSI, not a full table scan."""
    create(users, context, email="ada@example.com")

    def fail(*args, **kwargs):
        raise AssertionError("search must query email-index, never scan the table")

    monkeypatch.setattr(users.table, "scan", fail)

    queried = {}
    real_query = users.table.query

    def spy(**kwargs):
        queried.update(kwargs)
        return real_query(**kwargs)

    monkeypatch.setattr(users.table, "query", spy)

    response = users.lambda_handler(
        proxy_event("GET", SEARCH, query={"email": "ada@example.com"}), context
    )

    assert response["statusCode"] == 200
    assert queried["IndexName"] == EMAIL_INDEX_NAME


def test_search_dynamodb_failure_is_a_generic_500(users, context, monkeypatch):
    def boom(*args, **kwargs):
        raise ClientError(
            {"Error": {"Code": "AccessDeniedException", "Message": "no index for you"}}, "Query"
        )

    monkeypatch.setattr(users.table, "query", boom)

    response = users.lambda_handler(
        proxy_event("GET", SEARCH, query={"email": "ada@example.com"}), context
    )

    assert response["statusCode"] == 500
    assert body_of(response) == {"message": "Internal server error"}
    assert "no index for you" not in response["body"]


# --- read -------------------------------------------------------------------


def test_get_returns_the_record(users, context):
    record = create(users, context)

    response = users.lambda_handler(proxy_event("GET", ITEM, userid=record["userid"]), context)

    assert response["statusCode"] == 200
    assert body_of(response) == record


def test_get_unknown_userid_is_404(users, context):
    response = users.lambda_handler(proxy_event("GET", ITEM, userid=UNKNOWN_ID), context)

    assert response["statusCode"] == 404
    assert body_of(response) == {"message": "User not found"}


# --- update -----------------------------------------------------------------


def test_put_replaces_fields_and_preserves_created_at(users, context):
    record = create(users, context)

    response = users.lambda_handler(
        proxy_event(
            "PUT",
            ITEM,
            json.dumps({"name": "Ada L.", "email": "new@example.com"}),
            userid=record["userid"],
        ),
        context,
    )

    updated = body_of(response)
    assert response["statusCode"] == 200
    assert updated["userid"] == record["userid"]
    assert updated["name"] == "Ada L."
    assert updated["email"] == "new@example.com"
    assert updated["createdAt"] == record["createdAt"]
    assert updated["updatedAt"] != record["updatedAt"]


def test_put_result_is_persisted(users, context):
    record = create(users, context)

    users.lambda_handler(
        proxy_event("PUT", ITEM, json.dumps({"name": "X", "email": "x@y.z"}), userid=record["userid"]),
        context,
    )

    stored = users.table.get_item(Key={"userid": record["userid"]})["Item"]
    assert stored["name"] == "X"
    assert stored["createdAt"] == record["createdAt"]


def test_put_unknown_userid_is_404_and_writes_nothing(users, context):
    response = users.lambda_handler(
        proxy_event("PUT", ITEM, json.dumps({"name": "X", "email": "x@y.z"}), userid=UNKNOWN_ID),
        context,
    )

    assert response["statusCode"] == 404
    assert users.table.scan()["Count"] == 0


def test_put_invalid_body_is_400_and_leaves_record_untouched(users, context):
    record = create(users, context)

    response = users.lambda_handler(
        proxy_event("PUT", ITEM, json.dumps({"name": "", "email": "x@y.z"}), userid=record["userid"]),
        context,
    )

    assert response["statusCode"] == 400
    stored = users.table.get_item(Key={"userid": record["userid"]})["Item"]
    assert stored["name"] == "Ada Lovelace"


def test_update_item_is_never_called(users, context, monkeypatch):
    """The execution role does not allow dynamodb:UpdateItem."""
    record = create(users, context)

    def fail(*args, **kwargs):
        raise AssertionError("update_item must never be called")

    monkeypatch.setattr(users.table, "update_item", fail)

    response = users.lambda_handler(
        proxy_event("PUT", ITEM, json.dumps({"name": "X", "email": "x@y.z"}), userid=record["userid"]),
        context,
    )
    assert response["statusCode"] == 200


# --- delete -----------------------------------------------------------------


def test_delete_returns_200_and_empty_object(users, context):
    record = create(users, context)

    response = users.lambda_handler(proxy_event("DELETE", ITEM, userid=record["userid"]), context)

    assert response["statusCode"] == 200
    assert body_of(response) == {}
    assert users.table.scan()["Count"] == 0


def test_delete_then_get_is_404(users, context):
    record = create(users, context)
    users.lambda_handler(proxy_event("DELETE", ITEM, userid=record["userid"]), context)

    response = users.lambda_handler(proxy_event("GET", ITEM, userid=record["userid"]), context)
    assert response["statusCode"] == 404


def test_delete_unknown_userid_is_404(users, context):
    response = users.lambda_handler(proxy_event("DELETE", ITEM, userid=UNKNOWN_ID), context)

    assert response["statusCode"] == 404
    assert body_of(response) == {"message": "User not found"}


# --- routing and failures ---------------------------------------------------


@pytest.mark.parametrize(
    "method,resource",
    [("PATCH", COLLECTION), ("GET", "/nope"), ("HEAD", ITEM), ("POST", ITEM)],
)
def test_unmatched_route_is_404(users, context, method, resource):
    response = users.lambda_handler(proxy_event(method, resource, userid=UNKNOWN_ID), context)
    assert response["statusCode"] == 404


def test_dynamodb_failure_is_a_generic_500(users, context, monkeypatch, caplog):
    error = ClientError(
        {"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "slow down"}},
        "Scan",
    )

    def boom(*args, **kwargs):
        raise error

    monkeypatch.setattr(users.table, "scan", boom)

    with caplog.at_level("ERROR"):
        response = users.lambda_handler(proxy_event("GET", COLLECTION), context)

    assert response["statusCode"] == 500
    assert body_of(response) == {"message": "Internal server error"}

    # The response leaks neither the AWS error text nor the table name.
    assert "slow down" not in response["body"]
    assert "ProvisionedThroughputExceededException" not in response["body"]
    assert TABLE_NAME not in response["body"]

    # ...but the failure was logged with a traceback.
    assert any(record.exc_info for record in caplog.records)


def test_dynamodb_failure_on_write_is_a_generic_500(users, context, monkeypatch):
    def boom(*args, **kwargs):
        raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "nope"}}, "PutItem")

    monkeypatch.setattr(users.table, "put_item", boom)

    response = users.lambda_handler(
        proxy_event("POST", COLLECTION, json.dumps({"name": "Ada", "email": "a@b.c"})), context
    )

    assert response["statusCode"] == 500
    assert body_of(response) == {"message": "Internal server error"}


def test_one_log_line_per_request(users, context, caplog):
    with caplog.at_level("INFO"):
        users.lambda_handler(proxy_event("GET", COLLECTION), context)

    lines = [r for r in caplog.records if r.name == "root"]
    assert len(lines) == 1
    assert lines[0].http_method == "GET"
    assert lines[0].resource == COLLECTION
    assert lines[0].status_code == 200
    assert lines[0].request_id == Context.aws_request_id


def test_log_line_never_contains_the_event_or_a_token(users, context, caplog):
    event = proxy_event("GET", COLLECTION)
    event["headers"] = {"Authorization": "Bearer super-secret-token"}

    with caplog.at_level("INFO"):
        users.lambda_handler(event, context)

    for record in caplog.records:
        rendered = record.getMessage() + json.dumps(record.__dict__, default=str)
        assert "super-secret-token" not in rendered
        assert "Authorization" not in rendered

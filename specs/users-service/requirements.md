# Users Service — Requirements

## Introduction

The Users Service is a serverless REST API for CRUD operations on user records. A user record
holds a server-generated `userid`, a `name`, an `email`, a `createdAt` timestamp, and an
`updatedAt` timestamp. The API runs on Amazon API Gateway (REST, v1) in front of a single
Python 3.13 Lambda function backed by one DynamoDB table. Callers authenticate with Amazon
Cognito access tokens, validated by a Lambda TOKEN authorizer. Terraform defines all
infrastructure.

### MVP scope

In scope: `GET /users`, `POST /users`, `GET /users/{userid}`, `PUT /users/{userid}`,
`DELETE /users/{userid}`; Cognito authentication; the logging, tracing, CORS, packaging,
naming, tagging, and IAM conventions in `CLAUDE.md`; unit tests for both Lambda functions.

Out of scope: a search endpoint, secondary indexes, pagination of `GET /users`, admin-only
rules or role-based authorization, a user-profile or self-service registration flow, API keys,
usage plans, throttling, custom domains, and HTTPS certificates.

---

## Requirement 1 — Create and list user records

**User story:** As an API consumer, I want to create user records and list the existing ones,
so that I can populate and inspect the user directory.

### Acceptance criteria

1.1 WHEN a client sends `POST /users` with a JSON body whose `name` and `email` are both
non-empty strings, THEN the service SHALL generate a `userid` as a uuid4 string, set
`createdAt` and `updatedAt` to the same ISO 8601 timestamp in UTC, persist the item with
`put_item`, and return `201` with the complete record as JSON.

1.2 WHEN a `POST /users` body omits `name` or `email`, or either value is not a string, is
empty, or is whitespace only, THEN the service SHALL return `400` with a JSON body
`{"message": "<reason>"}` and SHALL NOT write to DynamoDB.

1.3 WHEN a `POST /users` body is absent or is not valid JSON, THEN the service SHALL return
`400` with a JSON message and SHALL NOT write to DynamoDB.

1.4 WHEN a `POST /users` body carries attributes other than `name` and `email`, THEN the
service SHALL ignore them and SHALL NOT persist them.

1.5 WHEN a client sends `GET /users`, THEN the service SHALL read the table with `scan` and
return `200` with a JSON array of records, which SHALL be an empty array when the table holds
no items.

---

## Requirement 2 — Read, update, and delete a single user record

**User story:** As an API consumer, I want to read, change, and remove one user record by its
id, so that I can maintain individual users.

### Acceptance criteria

2.1 WHEN a client sends `GET /users/{userid}` for a record that exists, THEN the service SHALL
read it with `get_item` and return `200` with the record as JSON.

2.2 WHEN a client sends `GET /users/{userid}` for a `userid` that has no record, THEN the
service SHALL return `404` with a JSON body `{"message": "User not found"}`.

2.3 WHEN a client sends `PUT /users/{userid}` for a record that exists with a body whose
`name` and `email` are both non-empty strings, THEN the service SHALL replace `name` and
`email`, preserve the original `userid` and `createdAt`, set `updatedAt` to the current ISO
8601 UTC timestamp, persist the whole item with `put_item`, and return `200` with the updated
record.

2.4 WHEN a client sends `PUT /users/{userid}`, THEN the service SHALL NOT call
`dynamodb:UpdateItem`, because the execution role does not allow it.

2.5 WHEN a client sends `PUT /users/{userid}` for a `userid` that has no record, THEN the
service SHALL return `404` and SHALL NOT write to DynamoDB; WHEN the body fails the validation
in 1.2 or 1.3, THEN the service SHALL return `400` and SHALL NOT write to DynamoDB.

2.6 WHEN a client sends `DELETE /users/{userid}` for a record that exists, THEN the service
SHALL confirm the record with `get_item`, remove it with `delete_item`, and return `200` with
an empty JSON object `{}`.

2.7 WHEN a client sends `DELETE /users/{userid}` for a `userid` that has no record, THEN the
service SHALL return `404` with a JSON message and SHALL NOT call `delete_item`.

2.8 WHEN any DynamoDB call raises an error, THEN the service SHALL log the details with
`logger.exception` and return `500` with a generic JSON message that SHALL NOT include the
AWS error text, the table name, or a stack trace.

2.9 WHEN the function receives an event whose `httpMethod` and `resource` pair matches no
route, THEN the service SHALL return `404` with a JSON message.

---

## Requirement 3 — Authenticated access only

**User story:** As the owner of the API, I want every data-bearing request to carry a valid
Cognito access token issued for this app client, so that the user directory is never readable
or writable anonymously.

### Acceptance criteria

3.1 WHEN the API is deployed before the Lambda authorizer exists, THEN every method except
`OPTIONS` SHALL use `AWS_IAM` authorization, and a request without a SigV4 signature SHALL
receive `403`. No method SHALL ever use `NONE` authorization.

3.2 WHEN the Lambda authorizer exists, THEN every method except `OPTIONS` SHALL use `CUSTOM`
authorization referencing the TOKEN authorizer, whose identity source is the `Authorization`
header.

3.3 WHEN a request carries a Cognito access token whose signature verifies against the pool's
JWKS, whose `token_use` claim is `access`, whose `client_id` claim equals the configured app
client id, whose `iss` claim equals the configured pool issuer, and which has not expired,
THEN the authorizer SHALL return an `Allow` policy whose resource covers every method and path
in the `prod` stage, and the request SHALL reach the CRUD function.

3.4 WHEN the `Authorization` header is missing or malformed, or the token's signature fails to
verify, or the token is expired, or `token_use` is not `access`, or `client_id` does not match
the app client, THEN the authorizer SHALL `raise Exception('Unauthorized')` so that API Gateway
returns `401`.

3.5 WHEN the authorizer rejects a token, THEN it SHALL log the reason for the rejection and
SHALL NOT log the token, any part of it, or the `Authorization` header.

3.6 WHEN the authorizer handles a second request in the same execution environment, THEN it
SHALL reuse a JWKS client created at module level and SHALL NOT refetch the JWKS on every
request.

3.7 WHEN a client sends `OPTIONS` to any path, THEN the request SHALL be served without
authorization and SHALL return `200` with the CORS headers from Requirement 4.

---

## Requirement 4 — Operable, conventional infrastructure

**User story:** As the engineer who runs this service, I want it deployed and instrumented the
way `CLAUDE.md` prescribes, so that it is debuggable, reproducible, and allowed by the account's
guardrails.

### Acceptance criteria

4.1 WHEN any resource is created, THEN its name SHALL begin with the `workshop` prefix derived
from the Terraform variable `workshop_stack_base_name` (default `workshop`), and the create
call SHALL carry the tags `Name`, `Environment = "Workshop"`, and
`Project = "Serverless with AI"` via the provider's `default_tags`.

4.2 WHEN Terraform needs an execution role, THEN it SHALL look up a pre-created role with an
`aws_iam_role` data source — `workshop-users-lambda-role` for the CRUD function,
`workshop-authorizer-lambda-role` for the authorizer, `workshop-apigw-cloudwatch-role` for
`aws_api_gateway_account` — and SHALL NOT declare any IAM role, policy, or policy attachment
resource.

4.3 WHEN Terraform needs the region, THEN it SHALL read `data.aws_region.current.region` with
the hashicorp/aws provider at 6.0 or later; the provider block SHALL NOT set `region` and the
configuration SHALL NOT define a region variable or hardcode a region string.

4.4 WHEN either Lambda function is created, THEN it SHALL use the `python3.13` runtime on
`arm64`, SHALL have active X-Ray tracing, and SHALL have `logging_config` with
`log_format = "JSON"`, `application_log_level = "INFO"`, and `system_log_level = "WARN"`
pointing at a CloudWatch log group that Terraform creates with 30-day retention.

4.5 WHEN either function handles a request, THEN it SHALL emit exactly one log line for that
request through `logging.getLogger()` at INFO with its fields passed in `extra={...}`, and
SHALL NOT log the whole event or any token.

4.6 WHEN the CRUD function runs, THEN it SHALL read its table name from the
`USERS_TABLE_NAME` environment variable, SHALL call only `get_item`, `put_item`,
`delete_item`, and `scan`, and SHALL import only the standard library and boto3 so that it has
no `requirements.txt`.

4.7 WHEN the authorizer is packaged, THEN its third-party dependencies SHALL be installed into
`build/authorizer` with
`python3.13 -m pip install -r src/authorizer/requirements.txt -t build/authorizer` as arm64
builds, and `src/` SHALL contain only first-party code.

4.8 WHEN the API is created, THEN it SHALL be a REST API (v1) with a regional endpoint defined
by an OpenAPI 3.0 `body` in `infrastructure/api-gateway.tf`, with `put_rest_api_mode = "merge"`,
and a `prod` stage that has active X-Ray tracing and JSON access logs to a log group with
30-day retention; `aws_api_gateway_account` SHALL point at `workshop-apigw-cloudwatch-role` and
the stage SHALL depend on it.

4.9 WHEN any response leaves the API, including `DEFAULT_4XX` and `DEFAULT_5XX` gateway
responses, THEN it SHALL carry `Access-Control-Allow-Origin: *` and SHALL NOT carry
`Access-Control-Allow-Credentials`; the gateway responses SHALL use API Gateway's default
response template `{"message":$context.error.messageString}`.

4.10 WHEN `terraform plan` runs immediately after a successful `terraform apply`, THEN it SHALL
report no changes, because the deployment's redeployment triggers are built from the OpenAPI
body hash and from individual resource IDs and single attributes, never from whole resource
objects.

4.11 WHEN the DynamoDB table is created, THEN it SHALL have `userid` (String) as its partition
key, `PAY_PER_REQUEST` billing, no secondary index, and no deletion protection or
`prevent_destroy` lifecycle block.

4.12 WHEN the unit tests run, THEN they SHALL execute under `python3.13 -m pytest` from
`tests/unit/` using moto 5's `mock_aws`, a `conftest.py` SHALL set `AWS_DEFAULT_REGION` from
`AWS_REGION` when it is unset, authorizer tests SHALL sign tokens with locally generated RSA
keys, and no test SHALL call Cognito or any other AWS endpoint.

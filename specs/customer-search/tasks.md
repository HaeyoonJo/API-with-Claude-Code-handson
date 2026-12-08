# Tasks: Customer Search Feature

## Task 1: DynamoDB GSI

- [x] 1.1 Update `infrastructure/ddb.tf` to add a GSI on the `email` attribute (index name: `email-index`)
      — the file is `infrastructure/dynamodb.tf`; also added the `email` attribute definition the index key needs
- [x] 1.2 Run `terraform apply` to add the GSI to the existing table — plan was 0 add, 1 change,
      0 destroy (in-place table update, existing data preserved)
- [x] 1.3 Verify the GSI appears in the DynamoDB console as ACTIVE — verified with
      `aws dynamodb describe-table` instead of the console: `email-index`, HASH `email`,
      projection ALL, status ACTIVE, backfill complete

## Task 2: Search Handler

- [x] 2.1 Update `src/users/lambda_function.py` to add the `GET /users/search` route — the file is
        `src/users/handler.py`; added `search_users` plus a `("GET", "/users/search")` entry in `ROUTES`
        (REST API v1 keys on `(httpMethod, resource)`, not a v2 `route_key`)
- [x] 2.2 Add `boto3.dynamodb.conditions.Key` import for the query expression
- [x] 2.3 Confirm with the AWS CLI that the pre-created role `workshop-users-lambda-role` allows
        `dynamodb:Query` on the index ARN (`<users table ARN>/index/email-index`); no IAM change
        — `aws iam simulate-principal-policy` returns `allowed` for `dynamodb:Query` on
        `.../table/workshop-users/index/email-index`. No IAM change made
- [x] 2.4 Run `terraform apply` to redeploy the Lambda — 0 add, 1 change, 0 destroy
- [x] 2.5 Test the search route directly with the AWS CLI (invoke the Lambda with a
        `GET /users/search` event) — search hit returns 200 with the record; a missing `email`
        parameter returns 400 `{"message": "'email' query parameter is required"}`

## Task 3: API Gateway Update

- [x] 3.1 Add `/users/search` GET endpoint to the OpenAPI body in `infrastructure/api-gateway.tf`
      — secured with the MVP's `CognitoTokenAuthorizer` scheme, plus an OPTIONS preflight and an
      `email` query parameter declaration
- [x] 3.2 Run `terraform apply` to redeploy the API stage — 1 add, 2 change, 1 destroy; the
      destroy is `aws_api_gateway_deployment` being replaced under `create_before_destroy`,
      which is the normal redeploy. A plan straight after the apply showed no changes
- [x] 3.3 Test `GET /users/search?email=test@example.com` with a JWT token — 200 with the matching
      record. The first attempt hit the previous deployment and returned `/users/{userid}`'s 404
      (the transient CLAUDE.md warns about); it passed on retry

## Task 4: Verification

- [x] 4.1 Create a user with a known email address via `POST /users` — 201
- [x] 4.2 Search for the user via `GET /users/search?email=<the email>` — 200
- [x] 4.3 Verify the response contains the created user — exactly one item, with the same
      `userid`, `name`, and `email` as the created record
- [x] 4.4 Search for a non-existent email and verify empty list response — 200 with `[]`

Also checked against the live API, beyond the listed subtasks: a missing `email` returns 400;
no token and an invalid token both return 401 (criterion 4); the search response carries
`Access-Control-Allow-Origin: *`; OPTIONS preflight returns 200; and `GET /users/{userid}` and
`GET /users` still work, so the literal `search` segment has not shadowed the path variable.

## Task 5: Unit Tests

- [x] 5.1 Add `email-index` GSI definition to the moto mock table in test fixtures — plus the
      `email` attribute definition, and a `query=` argument on `proxy_event` so an event can
      carry a query string
- [x] 5.2 Write test for successful email search — single match, and duplicate emails returning
      both records
- [x] 5.3 Write test for missing email parameter (expect 400) — parametrized over a null query
      string, an empty one, a wrong parameter name, and empty/whitespace/null values
- [x] 5.4 Write test for no matching results (expect 200 + empty list) — both with other records
      present and on an empty table
- [x] 5.5 Run `python3.13 -m pytest tests/unit/` and verify all tests pass — 73 passed
      (13 new search tests, 60 pre-existing)

Two tests added beyond the list: one asserting the search passes `IndexName=email-index` and
never calls `scan` (acceptance criterion 5), and one asserting a failed `query` becomes a
generic 500 that leaks no AWS error text.
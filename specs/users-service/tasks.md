# Users Service — Implementation Tasks

Six task groups, in order. Every group that adds infrastructure ends with
`terraform plan -out=tfplan`, a summary of the adds, changes, and destroys, `terraform apply
tfplan`, and a check against the deployed resources with the AWS CLI or `curl`. Unit tests
arrive in Task 6, so no earlier verification step runs pytest. All Terraform commands run in
`infrastructure/`; all Python runs as `python3.13`.

If a check fails within ~30 seconds of a deployment, wait 30 seconds and retry before drawing a
conclusion — a request can still reach the previous deployment.

## Task 1: Infrastructure Foundation

- [ ] Write `infrastructure/providers.tf` and `infrastructure/variables.tf`: hashicorp/aws
      `~> 6.0`, a provider block with **no** `region` and `default_tags` for `Name`,
      `Environment = "Workshop"`, `Project = "Serverless with AI"`, plus
      `data "aws_region" "current"`, `data "aws_caller_identity" "current"`, and the
      `workshop_stack_base_name` variable (default `workshop`).
- [ ] Write `infrastructure/iam.tf` with `aws_iam_role` **data sources** for
      `workshop-users-lambda-role`, `workshop-authorizer-lambda-role`, and
      `workshop-apigw-cloudwatch-role` — no IAM resources anywhere in the project.
- [ ] Write `infrastructure/dynamodb.tf`: table `workshop-users`, partition key `userid` (S),
      `PAY_PER_REQUEST`, no secondary index, no deletion protection, no `prevent_destroy`.
- [ ] Write `infrastructure/cognito.tf`: user pool `workshop-users-pool`, app client
      `workshop-users-client` with `USER_PASSWORD_AUTH` enabled and no client secret, and a test
      user with a permanent password; add `outputs.tf` for the pool id, client id, and table
      name.
- [ ] Run `terraform init`, then `terraform plan -out=tfplan`, summarize what it adds, changes,
      and destroys, then run `terraform apply tfplan`.
- [ ] Verify against the deployed resources: `aws dynamodb describe-table --table-name
      workshop-users` shows the `userid` HASH key and `PAY_PER_REQUEST`;
      `aws dynamodb list-tags-of-resource` shows the three tags;
      `aws cognito-idp describe-user-pool-client` shows `USER_PASSWORD_AUTH` on the client.

## Task 2: Business Logic (CRUD Lambda)

Each of the first five subtasks is checked on the workstation by invoking `lambda_handler`
directly against the table Task 1 deployed, with
`USERS_TABLE_NAME=workshop-users python3.13 -c '...'` from the project root. These are
throwaway one-liners, not tests — pytest still arrives in Task 6.

- [ ] **Skeleton and response contract.** Write `src/users/handler.py` with
      `logger = logging.getLogger()` at INFO, `TABLE_NAME = os.environ["USERS_TABLE_NAME"]`, the
      module-level `boto3.resource("dynamodb").Table(...)`, a `_response(status, body)` helper
      that JSON-encodes the body and sets `Content-Type: application/json` plus
      `Access-Control-Allow-Origin: *`, and a `lambda_handler` that dispatches on
      `(httpMethod, resource)` with a catch-all returning `404`. Stub the five route functions.
      *Verify:* invoke with `{"httpMethod": "PATCH", "resource": "/nope"}` and confirm `404`,
      the CORS header, and a JSON body.
- [ ] **Body parsing and validation.** Add `_parse_body` (raising a validation error for a
      missing or malformed body) and `_validate` (returning `(name, email)`, rejecting missing,
      non-string, empty, and whitespace-only values, and dropping unknown attributes), and map a
      validation error to `400`. *Verify:* invoke with no body, with `"{"`, with
      `{"name": "  "}`, with `{"name": 1, "email": "a@b.c"}`, and with
      `{"name": "A", "email": "a@b.c", "admin": true}` — the first four give `400`, the last
      parses and drops `admin`.
- [ ] **Create and list.** Implement `create_user` (uuid4 `userid`, `createdAt` and `updatedAt`
      both from one `datetime.now(timezone.utc).isoformat()` call, `put_item`, `201` with the
      record) and `list_users` (`scan`, `200` with an array). *Verify:* invoke create, then
      `aws dynamodb get-item --table-name workshop-users --key '{"userid":{"S":"<id>"}}'` shows
      the stored item with matching timestamps; invoke list and confirm the record appears.
- [ ] **Read, update, and delete.** Implement `get_user`, `update_user` (`get_item`, reuse the
      stored `createdAt`, new `updatedAt`, full `put_item` — never `update_item`), and
      `delete_user` (`get_item` to confirm, then `delete_item`, `200` with `{}`), each returning
      `404` for an unknown `userid`. *Verify:* on the record from the previous subtask, invoke
      get → `200`; update → `200` with a changed `updatedAt` and an unchanged `createdAt`;
      delete → `200 {}`; get again → `404`; and get on a random uuid → `404`.
- [ ] **Error handling and the single log line.** Wrap the DynamoDB calls so a
      `botocore.exceptions.ClientError` is logged with `logger.exception` and returned as a
      generic `500` carrying no AWS error text, table name, or stack trace, and emit exactly one
      INFO line per request with `http_method`, `resource`, `userid`, `status_code`, and
      `request_id` in `extra={...}`. *Verify:* invoke with `USERS_TABLE_NAME=workshop-no-such-table`
      and confirm a generic `500`, one `logger.exception` traceback on stderr, and one INFO line
      per invoke with no event dump and no `Authorization` value anywhere in the output.
- [ ] **Deploy and verify the real function.** Write `infrastructure/lambda-users.tf`: log group
      `/aws/lambda/workshop-users` with 30-day retention, `archive_file` packaging of
      `src/users/` into `build/`, and the function on `python3.13`/`arm64` with the users role
      data source, `USERS_TABLE_NAME`, `tracing_config { mode = "Active" }`, and
      `logging_config` JSON/INFO/WARN. Run `terraform plan -out=tfplan`, summarize the adds,
      changes, and destroys, then `terraform apply tfplan`. *Verify:* `aws lambda invoke` with a
      synthetic proxy event for `POST /users` returns `201` and a uuid4 `userid`; a second
      invoke for `GET /users` returns that record; `aws dynamodb get-item` shows the stored
      item; `aws logs tail /aws/lambda/workshop-users` shows one JSON line per invoke with no
      event dump.

## Task 3: API Gateway

- [ ] Write the OpenAPI 3.0 document in `infrastructure/api-gateway.tf` covering the five
      routes with `aws_proxy` integrations to the CRUD function, an `OPTIONS` operation per path
      with a `mock` integration returning the CORS headers, and a `sigv4` security scheme
      (`x-amazon-apigateway-authtype: awsSigv4`) applied to every non-OPTIONS operation; create
      the REST API with a regional endpoint and `put_rest_api_mode = "merge"`.
- [ ] Add `aws_api_gateway_gateway_response` for `DEFAULT_4XX` and `DEFAULT_5XX` with
      `Access-Control-Allow-Origin: '*'` and the default template
      `{"message":$context.error.messageString}`.
- [ ] Add the access log group with 30-day retention, `aws_api_gateway_account` pointing at
      `workshop-apigw-cloudwatch-role`, and the `prod` stage with JSON access logs,
      `xray_tracing_enabled = true`, and `depends_on` the account resource.
- [ ] Add the deployment with `triggers` built from `sha1` of the OpenAPI body and the two
      gateway response IDs (no whole resource objects) and `create_before_destroy`, plus the
      `aws_lambda_permission` that lets the API invoke the CRUD function; output the invoke URL.
- [ ] Run `terraform plan -out=tfplan`, summarize the adds, changes, and destroys, then
      `terraform apply tfplan`.
- [ ] Verify against the deployed API with `curl`: an unsigned `GET /users` returns `403` with
      `Access-Control-Allow-Origin: *`; the same request with
      `--aws-sigv4 "aws:amz:$AWS_REGION:execute-api"` returns `200`; a signed `POST /users`
      returns `201`; `curl -X OPTIONS` returns `200` with the CORS header and no credentials
      header.

## Task 4: Authentication

- [ ] Write `src/authorizer/handler.py` and `src/authorizer/requirements.txt` (`PyJWT[crypto]`):
      a module-level `PyJWKClient`, signature verification against the pool JWKS, checks on
      `iss`, `token_use == "access"`, `client_id`, and expiry, an `Allow` policy whose resource
      is `<api-id>/prod/*/*`, `raise Exception('Unauthorized')` on every failure, and a log line
      naming the rejection reason but never the token.
- [ ] Write `infrastructure/lambda-authorizer.tf`: the `local-exec` dependency install
      (`python3.13 -m pip install -r src/authorizer/requirements.txt -t build/authorizer`), the
      `archive_file` that depends on it, the log group with 30-day retention, and the function
      on `python3.13`/`arm64` with the authorizer role, the JWKS URL, issuer, and app client id
      in the environment, active tracing, and `logging_config` JSON/INFO/WARN.
- [ ] Switch the OpenAPI body from the `sigv4` scheme to a `CognitoTokenAuthorizer` scheme
      (`x-amazon-apigateway-authtype: custom` with an `x-amazon-apigateway-authorizer` block of
      `type: token`, `identitySource: method.request.header.Authorization`,
      `authorizerResultTtlInSeconds: 0`) on all five data operations, leaving `OPTIONS`
      unsecured, and add the `aws_lambda_permission` that lets API Gateway invoke the authorizer.
- [ ] Run `terraform plan -out=tfplan`, summarize the adds, changes, and destroys — expect the
      body hash change to force a new deployment — then `terraform apply tfplan`.
- [ ] Verify against the deployed API with `curl`: no `Authorization` header returns `401`; a
      garbage token returns `401`; a token obtained with
      `aws cognito-idp initiate-auth --auth-flow USER_PASSWORD_AUTH` returns `200` on
      `GET /users`; `aws logs tail /aws/lambda/workshop-authorizer` shows the rejection reasons
      and no token material.

## Task 5: End-to-End Verification

- [ ] Mint an access token for the Terraform-created test user with
      `aws cognito-idp initiate-auth --auth-flow USER_PASSWORD_AUTH --client-id $(terraform
      output -raw app_client_id)` and export it, along with the invoke URL from
      `terraform output -raw api_invoke_url`.
- [ ] Walk the full CRUD cycle with `curl` and the bearer token: `POST /users` → `201`, capture
      the `userid`; `GET /users` → the record is listed; `GET /users/{userid}` → `200`;
      `PUT /users/{userid}` → `200` with a changed `updatedAt` and an unchanged `createdAt`;
      `DELETE /users/{userid}` → `200 {}`; `GET /users/{userid}` → `404`.
- [ ] Walk the negative cases: `POST /users` with an empty `name` → `400`; `POST` with
      malformed JSON → `400`; `GET`, `PUT`, and `DELETE` on an unknown `userid` → `404`; any
      request with no token → `401`; confirm each error response still carries
      `Access-Control-Allow-Origin: *`.
- [ ] Confirm the observability requirements against the deployed service: `aws logs tail` on
      all three log groups shows JSON lines, one per request, with no event dumps and no tokens;
      `aws xray get-trace-summaries` returns traces covering both functions.
- [ ] Run `terraform plan` and confirm it reports no changes, proving the redeployment triggers
      are built from hashes and IDs rather than whole resource objects.

## Task 6: Unit Tests

- [ ] Install the test dependencies on the workstation:
      `python3.13 -m pip install --user pytest "moto[dynamodb]>=5" "PyJWT[crypto]"` (no virtual
      environment).
- [ ] Write `tests/unit/conftest.py`: set `AWS_DEFAULT_REGION` from `AWS_REGION` when it is
      unset and set dummy credentials before the handlers are imported, plus a `mock_aws`
      fixture that creates the `workshop-users` table with `userid` as its partition key.
- [ ] Write `tests/unit/test_users.py` with moto 5's `mock_aws`: create, list, get, update, and
      delete happy paths; `400` for malformed JSON and for blank, missing, or non-string `name`
      or `email`; `404` for GET, PUT, and DELETE on an unknown `userid`; `200 {}` on a
      successful DELETE; `createdAt` preserved and `updatedAt` changed by PUT; a patched
      `ClientError` producing a generic `500`; and the CORS header on every response.
- [ ] Write `tests/unit/test_authorizer.py`: generate an RSA key pair in the test process, sign
      access tokens locally, patch the module-level JWKS client to return that key, and assert
      an `Allow` policy covering `*/*` in the stage for a valid token and an `Unauthorized`
      exception for a missing header, a bad signature, an expired token, `token_use = "id"`, and
      a wrong `client_id` — no test calls Cognito or any AWS endpoint.
- [ ] Run `python3.13 -m pytest tests/unit -v` and confirm every test passes.

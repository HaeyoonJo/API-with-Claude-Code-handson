# Users Service

A serverless Users Service: a REST API that creates, reads, updates, and deletes user records
(`userid`, `name`, `email`, `createdAt`, `updatedAt`), with Amazon Cognito sign-in. Terraform
defines the infrastructure and Python 3.13 runs the Lambda functions. This directory is the project
root; never create a nested project folder.

**Terraform state, backends, and secrets: see [docs/ONBOARDING.md](docs/ONBOARDING.md).** It is the
authoritative source for where state lives, how to migrate it to a shared backend, and how secrets
are handled; section 11 covers the rules for agents. Every engineer on the project reads it before
running a `terraform` command.

## This workstation and account

- **Region**: never hardcode one. The AWS provider block has no `region` argument and there is no
  region variable; the provider reads `AWS_REGION` from the environment. Terraform code reads the
  region as `data.aws_region.current.region`, which needs the hashicorp/aws provider at 6.0 or later
- **Credentials**: the instance role provides them. Never suggest access keys, a named profile, or
  edits to `~/.bashrc`
- **Python**: run `python3.13`, never plain `python3` (the operating system's own, older Python), in
  every shell and script, including Terraform `local-exec` commands: `python3.13 -m pip install --user`
  for packages (no virtual environment), `python3.13 -m pytest` for tests, and
  `python3.13 -m pip install -r <requirements> -t build/<function>` for Lambda dependencies
- **Architecture**: the workstation is arm64 (Graviton), so packages installed here are arm64 builds.
  Lambda functions use the `python3.13` runtime on `arm64`
- **IAM**: never create IAM roles, policies, or policy attachments; the account doesn't allow it. Use
  the execution roles it pre-created, looked up by name with `aws_iam_role` data sources:
  - `workshop-users-lambda-role` for the users function. It allows `dynamodb:GetItem`,
    `PutItem`, `DeleteItem`, and `Scan` on tables named `workshop*`, `dynamodb:Query` on their
    indexes, CloudWatch Logs, and X-Ray
  - `workshop-authorizer-lambda-role` for the Lambda authorizer (CloudWatch Logs and X-Ray)
  - `workshop-apigw-cloudwatch-role` for API Gateway's account-level logging
    (`aws_api_gateway_account`)
  - For anything beyond the Users Service, these roles exist too. The general-purpose ones carry the
    `workshop-app-permissions` policy (DynamoDB, SQS, SNS, EventBridge, Step Functions, Kinesis, S3,
    parameters and secrets, Bedrock, Cognito, logs, X-Ray, on resources named `workshop*`):
    `workshop-lambda-role` for any other Lambda function, `workshop-ecs-task-role` and
    `workshop-ecs-task-execution-role` for ECS and Fargate, `workshop-apprunner-role` for App Runner,
    `workshop-ec2-role` with instance profile `workshop-ec2-instance-profile` for EC2,
    `workshop-states-role` for Step Functions, `workshop-events-role` for EventBridge rules, Scheduler,
    and Pipes, `workshop-appsync-role` for AppSync, and `workshop-codebuild-role`,
    `workshop-codepipeline-role`, `workshop-codedeploy-role` for CI/CD. Name the resources those roles
    reach (tables, queues, topics, buckets, state machines, parameters, secrets, ECR repositories,
    CodeBuild projects) with the `workshop` prefix
  - Never use the workstation's own role (`WSParticipantRole`) as an execution role
- **Exploring other services**: the account grants a fixed list of actions, so pick within these limits
  - EC2 instance types `t3`, `t3a`, `t4g`, `m8g.medium`, and `m8g.large` only (not `t2.micro`). ECS
    runs on Fargate, because EC2 Auto Scaling groups aren't available
  - Networking goes in a new VPC, or in your own subnets and security groups inside the default VPC.
    Never change the default VPC's subnets, route tables, internet gateway, or default security group
  - CloudFormation and SAM stacks are named with the prefix and can't declare IAM roles; pass the
    pre-created roles in. CDK isn't available, because its bootstrap creates IAM roles
  - Bedrock: Claude models, and models that don't need an AWS Marketplace subscription (Amazon,
    Meta, Mistral, and others)
  - Not available: Route 53, ACM certificates (so no HTTPS listeners or custom domains), Cognito
    identity pools, EKS, OpenSearch, SageMaker, Glue, Athena, and Amplify
  - An `AccessDenied` on a create or change call almost always means a missing prefix or tag. Fix
    the name or the tags; don't look for a way around the policy
- **Cleanup**: everything is removed with `terraform destroy` at the end, so never add
  `lifecycle { prevent_destroy = true }` blocks or deletion protection

## Project layout

- `infrastructure/`: all Terraform files, one per logical component. Run `terraform` commands here.
  Use this name, not `terraform/`, `iac/`, or another
- `src/users/` and `src/authorizer/`: Lambda source code, one folder per function. Only your own
  code lives here; third-party packages never do
- `build/`: Lambda packages that Terraform assembles (source plus dependencies), not committed
- `tests/unit/`: pytest unit tests
- `specs/`: requirements, design, and task specs, when the project uses them

## Conventions

- Resource names start with `workshop` (Terraform variable `workshop_stack_base_name`, default
  `workshop`)
- Tag every resource with `Name`, `Environment` = "Workshop", and `Project` = "Serverless with AI".
  The tags must go out with the create call (the AWS provider's `default_tags` is the easy way):
  the account refuses to create or change VPC networking, EC2 instances, AppSync APIs, CloudFront
  distributions, or KMS keys without `Environment` = "Workshop", and anything else whose name
  doesn't start with the prefix
- Before every `terraform apply`, run `terraform plan -out=tfplan`, summarize what it adds, changes,
  and destroys, then run `terraform apply tfplan`
- The users function reads its table name from the `USERS_TABLE_NAME` environment variable and
  calls only `get_item`, `put_item`, `delete_item`, and `scan` (plus `query` on an index when one
  exists), because its role allows nothing else; never `update_item`. It uses only the standard
  library and boto3, which the Lambda runtime includes, so it has no `requirements.txt`
- `userid` is a uuid4 the function generates on create. Timestamps are ISO 8601 strings in UTC. A
  failed DynamoDB call logs the details with `logger.exception` and returns a generic 500 message
- Logging: Python `logging` (`logging.getLogger()`) at INFO, with each function's `logging_config`
  set to `log_format = "JSON"`, `application_log_level = "INFO"`, `system_log_level = "WARN"`. One
  log line per request, with fields passed in `extra={...}`. Never log a whole event or a token; the
  event carries the `Authorization` header. Create each function's CloudWatch log group in
  Terraform with 30-day retention and point `logging_config` at it
- X-Ray active tracing on every Lambda function and on the API stage
- API Gateway: REST API (v1) with a regional endpoint and a `prod` stage with JSON access logs to a
  log group with 30-day retention. `aws_api_gateway_account` points at the pre-created logging role,
  and the stage depends on it. Every method except OPTIONS is protected: `AWS_IAM` until the Lambda
  TOKEN authorizer exists, then `CUSTOM`, never `NONE`. CORS: `Access-Control-Allow-Origin: *` on
  every response (no `Access-Control-Allow-Credentials`), OPTIONS methods, and gateway responses for
  `DEFAULT_4XX` and `DEFAULT_5XX` with the CORS headers and API Gateway's default response template
  (`{"message":$context.error.messageString}`). Give the deployment redeployment triggers built from
  IDs and single attributes (the resource and method IDs, each method's `authorization`, the
  authorizer ID once it exists, the gateway response IDs), never whole resource objects, so a plan
  after an apply shows no changes. When an OpenAPI `body` defines the API, hash the body instead, and
  set `put_rest_api_mode = "merge"` on the REST API: the default overwrite deletes the gateway
  responses on every body change
- Authorizer: accept only access tokens (`token_use` = `access`, `client_id` = the app client),
  verify the signature against the Cognito JWKS with a client cached at module level, return a
  policy covering every method in the stage, and log why a token was rejected, never the token.
  Reject a missing or invalid token with `raise Exception('Unauthorized')`, which API Gateway turns
  into a `401`
- Tests: pytest with moto 5 (`mock_aws`, not the removed `mock_dynamodb`) in `tests/unit/`.
  Authorizer tests sign tokens locally with RSA keys, so no test calls Cognito. A `conftest.py` sets
  `AWS_DEFAULT_REGION` from `AWS_REGION` when it is unset, because the function creates its boto3
  resource at import time
- After any change to the API (its authorization or its paths), a request can reach the previous
  deployment for a few seconds and get a `403`, or a `404` from a route that no longer matches. If a
  check fails right after a deployment, wait 30 seconds and retry before drawing a conclusion
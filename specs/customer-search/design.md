# Design: Customer Search Feature

## Changes to Existing Resources

### DynamoDB Table (modify `infrastructure/ddb.tf`)

Add a Global Secondary Index on the `email` attribute:

| Property | Value |
|----------|-------|
| Index name | `email-index` |
| Partition key | `email` (String) |
| Projection type | ALL |
| Billing | inherited from table (PAY_PER_REQUEST) |

**Note:** DynamoDB creates one GSI per table update, so add one index per apply. Adding
it keeps the existing data, and DynamoDB fills the new index from the items already in the
table before it turns ACTIVE.

### CRUD Lambda IAM Role (no change)

DynamoDB authorizes a query against a GSI on the index ARN, `<users table ARN>/index/email-index`,
not the table ARN. The pre-created execution role `workshop-users-lambda-role` already allows
`dynamodb:Query` on the table's indexes, so the search needs no permission change.

### Lambda CRUD Function (modify `src/users/lambda_function.py`)

Add a new route handler for `GET /users/search`. API Gateway sends
`queryStringParameters` as `null` when the request has no query string, so the handler
falls back to an empty dictionary before reading `email`:

```python
if route_key == 'GET /users/search':
    email = (event.get('queryStringParameters') or {}).get('email')
    if not email:
        return response(400, {'message': 'email query parameter is required'})
    result = table.query(IndexName='email-index', KeyConditionExpression=Key('email').eq(email))
    return response(200, result['Items'])
```

### API Gateway (modify `infrastructure/api-gateway.tf`)

Add new path `/users/search` with GET method:

```hcl
"/users/search" = {
  get = {
    # Use the security scheme name your MVP defined for the Lambda authorizer
    security = [{ "lambdaTokenAuthorizer": [] }]
    x-amazon-apigateway-integration = {
      httpMethod = "POST"
      type       = "aws_proxy"
      uri        = aws_lambda_function.users.invoke_arn  # your CRUD function's invoke ARN
    }
  }
}
```

API Gateway matches a literal path segment such as `search` before a path variable such as
`{userid}`, whatever order the paths appear in the OpenAPI body. One side effect: a record
whose `userid` is literally `search` could no longer be read at `/users/{userid}`, which
cannot happen here because the function generates UUIDs.
locals {
  api_name   = "${var.workshop_stack_base_name}-users-api"
  stage_name = "prod"

  # Every data method proxies to the CRUD function.
  lambda_integration = {
    type                = "aws_proxy"
    httpMethod          = "POST"
    uri                 = aws_lambda_function.users.invoke_arn
    passthroughBehavior = "when_no_match"
  }

  # Authorization for every method except OPTIONS. This was [{ sigv4 = [] }] (AWS_IAM)
  # until the Lambda TOKEN authorizer existed; it has never been unprotected.
  secured = [{ CognitoTokenAuthorizer = [] }]

  ok_response = { "200" = { description = "Successful response" } }

  # OPTIONS is the only unprotected method: a mock integration that answers the preflight.
  cors_options_operation = {
    summary = "CORS preflight"
    responses = {
      "200" = {
        description = "CORS headers"
        headers = {
          "Access-Control-Allow-Origin"  = { schema = { type = "string" } }
          "Access-Control-Allow-Methods" = { schema = { type = "string" } }
          "Access-Control-Allow-Headers" = { schema = { type = "string" } }
        }
        content = {}
      }
    }
    "x-amazon-apigateway-integration" = {
      type             = "mock"
      requestTemplates = { "application/json" = "{\"statusCode\": 200}" }
      responses = {
        default = {
          statusCode = "200"
          responseParameters = {
            "method.response.header.Access-Control-Allow-Origin"  = "'*'"
            "method.response.header.Access-Control-Allow-Methods" = "'GET,POST,PUT,DELETE,OPTIONS'"
            "method.response.header.Access-Control-Allow-Headers" = "'Content-Type,Authorization'"
          }
          responseTemplates = { "application/json" = "{}" }
        }
      }
    }
  }

  # Documents the contract only: no request validator is attached to this API, so the
  # search function itself rejects a missing email with its own 400 and message.
  email_query_parameter = [{
    name     = "email"
    in       = "query"
    required = true
    schema   = { type = "string" }
  }]

  userid_path_parameter = [{
    name     = "userid"
    in       = "path"
    required = true
    schema   = { type = "string" }
  }]

  openapi_body = jsonencode({
    openapi = "3.0.1"
    info = {
      title   = local.api_name
      version = "1.0"
    }
    paths = {
      "/users" = {
        get = {
          summary                           = "List user records"
          security                          = local.secured
          responses                         = local.ok_response
          "x-amazon-apigateway-integration" = local.lambda_integration
        }
        post = {
          summary                           = "Create a user record"
          security                          = local.secured
          responses                         = local.ok_response
          "x-amazon-apigateway-integration" = local.lambda_integration
        }
        options = local.cors_options_operation
      }
      # Declared before /users/{userid} for readability only: API Gateway matches the
      # literal "search" segment ahead of the path variable whatever the order here.
      "/users/search" = {
        get = {
          summary    = "Search user records by email"
          security   = local.secured
          parameters = local.email_query_parameter
          responses  = local.ok_response

          "x-amazon-apigateway-integration" = local.lambda_integration
        }
        options = local.cors_options_operation
      }
      "/users/{userid}" = {
        get = {
          summary                           = "Read one user record"
          security                          = local.secured
          parameters                        = local.userid_path_parameter
          responses                         = local.ok_response
          "x-amazon-apigateway-integration" = local.lambda_integration
        }
        put = {
          summary                           = "Replace one user record"
          security                          = local.secured
          parameters                        = local.userid_path_parameter
          responses                         = local.ok_response
          "x-amazon-apigateway-integration" = local.lambda_integration
        }
        delete = {
          summary                           = "Delete one user record"
          security                          = local.secured
          parameters                        = local.userid_path_parameter
          responses                         = local.ok_response
          "x-amazon-apigateway-integration" = local.lambda_integration
        }
        options = local.cors_options_operation
      }
    }
    components = {
      securitySchemes = {
        CognitoTokenAuthorizer = {
          type                           = "apiKey"
          name                           = "Authorization"
          in                             = "header"
          "x-amazon-apigateway-authtype" = "custom"
          "x-amazon-apigateway-authorizer" = {
            type                         = "token"
            identitySource               = "method.request.header.Authorization"
            authorizerUri                = aws_lambda_function.authorizer.invoke_arn
            authorizerResultTtlInSeconds = 0
          }
        }
      }
    }
  })
}

resource "aws_api_gateway_rest_api" "users" {
  name = local.api_name
  body = local.openapi_body

  # merge, not the default overwrite: overwrite deletes the gateway responses below
  # every time the body changes.
  put_rest_api_mode = "merge"

  endpoint_configuration {
    types = ["REGIONAL"]
  }

  tags = {
    Name = local.api_name
  }
}

# CORS on API Gateway's own error responses, with its default response template.
resource "aws_api_gateway_gateway_response" "default_4xx" {
  rest_api_id   = aws_api_gateway_rest_api.users.id
  response_type = "DEFAULT_4XX"

  response_parameters = {
    "gatewayresponse.header.Access-Control-Allow-Origin" = "'*'"
  }

  response_templates = {
    "application/json" = "{\"message\":$context.error.messageString}"
  }
}

resource "aws_api_gateway_gateway_response" "default_5xx" {
  rest_api_id   = aws_api_gateway_rest_api.users.id
  response_type = "DEFAULT_5XX"

  response_parameters = {
    "gatewayresponse.header.Access-Control-Allow-Origin" = "'*'"
  }

  response_templates = {
    "application/json" = "{\"message\":$context.error.messageString}"
  }
}

# Account-level logging role, pre-created. The stage depends on this.
resource "aws_api_gateway_account" "this" {
  cloudwatch_role_arn = data.aws_iam_role.apigw_cloudwatch.arn
}

resource "aws_cloudwatch_log_group" "apigw_access" {
  name              = "/aws/apigateway/${local.api_name}/${local.stage_name}"
  retention_in_days = 30

  tags = {
    Name = "/aws/apigateway/${local.api_name}/${local.stage_name}"
  }
}

# Redeployment triggers: a body hash and two IDs, never whole resource objects,
# so a plan straight after an apply is clean.
resource "aws_api_gateway_deployment" "users" {
  rest_api_id = aws_api_gateway_rest_api.users.id

  triggers = {
    body   = sha1(local.openapi_body)
    gw_4xx = aws_api_gateway_gateway_response.default_4xx.id
    gw_5xx = aws_api_gateway_gateway_response.default_5xx.id
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "prod" {
  rest_api_id   = aws_api_gateway_rest_api.users.id
  deployment_id = aws_api_gateway_deployment.users.id
  stage_name    = local.stage_name

  xray_tracing_enabled = true

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.apigw_access.arn
    format = jsonencode({
      requestId      = "$context.requestId"
      ip             = "$context.identity.sourceIp"
      requestTime    = "$context.requestTime"
      httpMethod     = "$context.httpMethod"
      resourcePath   = "$context.resourcePath"
      status         = "$context.status"
      protocol       = "$context.protocol"
      responseLength = "$context.responseLength"
    })
  }

  tags = {
    Name = "${local.api_name}-${local.stage_name}"
  }

  depends_on = [aws_api_gateway_account.this]
}

resource "aws_lambda_permission" "users_apigw" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.users.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.users.execution_arn}/*/*"
}

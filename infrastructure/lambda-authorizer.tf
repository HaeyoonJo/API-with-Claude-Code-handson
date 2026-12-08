resource "aws_cloudwatch_log_group" "authorizer" {
  name              = "/aws/lambda/${var.workshop_stack_base_name}-authorizer"
  retention_in_days = 30

  tags = {
    Name = "/aws/lambda/${var.workshop_stack_base_name}-authorizer"
  }
}

# Unlike the CRUD function, the authorizer needs PyJWT, so its package is assembled
# in build/authorizer: dependencies installed as arm64 wheels, then the handler copied in.
resource "null_resource" "authorizer_build" {
  triggers = {
    requirements = filesha256("${path.module}/../src/authorizer/requirements.txt")
    handler      = filesha256("${path.module}/../src/authorizer/handler.py")
  }

  provisioner "local-exec" {
    command = <<-EOT
      set -e
      rm -rf "${path.module}/../build/authorizer"
      mkdir -p "${path.module}/../build/authorizer"
      python3.13 -m pip install --quiet \
        -r "${path.module}/../src/authorizer/requirements.txt" \
        -t "${path.module}/../build/authorizer"
      cp "${path.module}/../src/authorizer/handler.py" "${path.module}/../build/authorizer/"
    EOT
  }
}

data "archive_file" "authorizer" {
  type        = "zip"
  source_dir  = "${path.module}/../build/authorizer"
  output_path = "${path.module}/../build/authorizer.zip"
  excludes    = ["__pycache__", "*.pyc", "*.dist-info/RECORD"]

  depends_on = [null_resource.authorizer_build]
}

resource "aws_lambda_function" "authorizer" {
  function_name = "${var.workshop_stack_base_name}-authorizer"
  role          = data.aws_iam_role.authorizer_lambda.arn

  filename         = data.archive_file.authorizer.output_path
  source_code_hash = data.archive_file.authorizer.output_base64sha256

  handler       = "handler.lambda_handler"
  runtime       = "python3.13"
  architectures = ["arm64"]
  timeout       = 10
  memory_size   = 256

  environment {
    variables = {
      COGNITO_JWKS_URL      = "https://cognito-idp.${data.aws_region.current.region}.amazonaws.com/${aws_cognito_user_pool.users.id}/.well-known/jwks.json"
      COGNITO_ISSUER        = "https://cognito-idp.${data.aws_region.current.region}.amazonaws.com/${aws_cognito_user_pool.users.id}"
      COGNITO_APP_CLIENT_ID = aws_cognito_user_pool_client.users.id
    }
  }

  tracing_config {
    mode = "Active"
  }

  logging_config {
    log_format            = "JSON"
    application_log_level = "INFO"
    system_log_level      = "WARN"
    log_group             = aws_cloudwatch_log_group.authorizer.name
  }

  tags = {
    Name = "${var.workshop_stack_base_name}-authorizer"
  }

  depends_on = [aws_cloudwatch_log_group.authorizer]
}

# The authorizer is declared inside the OpenAPI body, so API Gateway invokes it
# through this permission rather than through an aws_api_gateway_authorizer resource.
resource "aws_lambda_permission" "authorizer_apigw" {
  statement_id  = "AllowAPIGatewayAuthorizerInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.authorizer.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.users.execution_arn}/authorizers/*"
}

resource "aws_cloudwatch_log_group" "users" {
  name              = "/aws/lambda/${var.workshop_stack_base_name}-users"
  retention_in_days = 30

  tags = {
    Name = "/aws/lambda/${var.workshop_stack_base_name}-users"
  }
}

# Standard library and boto3 only, so the source zips straight from src/users.
data "archive_file" "users" {
  type        = "zip"
  source_dir  = "${path.module}/../src/users"
  output_path = "${path.module}/../build/users.zip"
  excludes    = ["__pycache__", "__pycache__/*", "*.pyc"]
}

resource "aws_lambda_function" "users" {
  function_name = "${var.workshop_stack_base_name}-users"
  role          = data.aws_iam_role.users_lambda.arn

  filename         = data.archive_file.users.output_path
  source_code_hash = data.archive_file.users.output_base64sha256

  handler       = "handler.lambda_handler"
  runtime       = "python3.13"
  architectures = ["arm64"]
  timeout       = 10
  memory_size   = 256

  environment {
    variables = {
      USERS_TABLE_NAME = aws_dynamodb_table.users.name
    }
  }

  tracing_config {
    mode = "Active"
  }

  logging_config {
    log_format            = "JSON"
    application_log_level = "INFO"
    system_log_level      = "WARN"
    log_group             = aws_cloudwatch_log_group.users.name
  }

  tags = {
    Name = "${var.workshop_stack_base_name}-users"
  }

  depends_on = [aws_cloudwatch_log_group.users]
}

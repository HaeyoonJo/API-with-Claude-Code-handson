# The account does not allow creating IAM roles, policies, or policy attachments.
# Every execution role below is pre-created and is only looked up by name.

data "aws_iam_role" "users_lambda" {
  name = "workshop-users-lambda-role"
}

data "aws_iam_role" "authorizer_lambda" {
  name = "workshop-authorizer-lambda-role"
}

data "aws_iam_role" "apigw_cloudwatch" {
  name = "workshop-apigw-cloudwatch-role"
}

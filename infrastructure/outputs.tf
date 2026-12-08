output "api_invoke_url" {
  description = "Base URL of the prod stage."
  value       = aws_api_gateway_stage.prod.invoke_url
}

output "users_table_name" {
  description = "DynamoDB table that holds the user records."
  value       = aws_dynamodb_table.users.name
}

output "cognito_user_pool_id" {
  description = "Cognito user pool that issues the access tokens."
  value       = aws_cognito_user_pool.users.id
}

output "app_client_id" {
  description = "Cognito app client id, also the client_id claim the authorizer requires."
  value       = aws_cognito_user_pool_client.users.id
}

output "cognito_issuer" {
  description = "Expected iss claim for tokens from this pool."
  value       = "https://cognito-idp.${data.aws_region.current.region}.amazonaws.com/${aws_cognito_user_pool.users.id}"
}

output "cognito_jwks_url" {
  description = "JWKS endpoint the authorizer verifies signatures against."
  value       = "https://cognito-idp.${data.aws_region.current.region}.amazonaws.com/${aws_cognito_user_pool.users.id}/.well-known/jwks.json"
}

output "test_user_email" {
  description = "Username to pass to aws cognito-idp initiate-auth."
  value       = var.cognito_test_user_email
}

output "test_user_password" {
  description = "Password to pass to aws cognito-idp initiate-auth. Read with: terraform output -raw test_user_password"
  value       = var.cognito_test_user_password
  sensitive   = true
}

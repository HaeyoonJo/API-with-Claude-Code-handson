resource "aws_cognito_user_pool" "users" {
  name = "${var.workshop_stack_base_name}-users-pool"

  # Sign in with the email address as the username.
  username_attributes = ["email"]

  password_policy {
    minimum_length    = 12
    require_lowercase = true
    require_uppercase = true
    require_numbers   = true
    require_symbols   = true
  }

  # Only an administrator creates users: this service has no sign-up flow.
  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  tags = {
    Name = "${var.workshop_stack_base_name}-users-pool"
  }
}

resource "aws_cognito_user_pool_client" "users" {
  name         = "${var.workshop_stack_base_name}-users-client"
  user_pool_id = aws_cognito_user_pool.users.id

  # No client secret, so the workshop can call initiate-auth without a SECRET_HASH.
  generate_secret = false

  explicit_auth_flows = [
    "ALLOW_USER_PASSWORD_AUTH",
    "ALLOW_REFRESH_TOKEN_AUTH",
  ]
}

# Test user that exists only so the workshop can mint an access token.
# Removed with terraform destroy along with everything else.
resource "aws_cognito_user" "test" {
  user_pool_id = aws_cognito_user_pool.users.id
  username     = var.cognito_test_user_email

  # Permanent, so initiate-auth returns tokens instead of a NEW_PASSWORD_REQUIRED challenge.
  password = var.cognito_test_user_password

  attributes = {
    email          = var.cognito_test_user_email
    email_verified = true
  }
}

variable "workshop_stack_base_name" {
  description = "Prefix for every resource name in this stack."
  type        = string
  default     = "workshop"
}

variable "cognito_test_user_email" {
  description = "Email address, and sign-in username, of the Cognito test user used to mint access tokens."
  type        = string
}

variable "cognito_test_user_password" {
  description = "Permanent password for the Cognito test user. Set in terraform.tfvars, which is never committed."
  type        = string
  sensitive   = true
}

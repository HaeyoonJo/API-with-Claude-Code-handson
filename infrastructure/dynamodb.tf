resource "aws_dynamodb_table" "users" {
  name         = "${var.workshop_stack_base_name}-users"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "userid"

  attribute {
    name = "userid"
    type = "S"
  }

  # Only key attributes are declared here; DynamoDB is schemaless for the rest.
  # email is a key of email-index below, so it needs a definition.
  attribute {
    name = "email"
    type = "S"
  }

  # Search by email (specs/customer-search). A Query on this index replaces the
  # full table scan the search would otherwise need. Every record carries an
  # email, so the index holds every record. The table is PAY_PER_REQUEST, so the
  # index inherits that billing and declares no capacity of its own.
  global_secondary_index {
    name            = "email-index"
    hash_key        = "email"
    projection_type = "ALL"
  }

  tags = {
    Name = "${var.workshop_stack_base_name}-users"
  }
}

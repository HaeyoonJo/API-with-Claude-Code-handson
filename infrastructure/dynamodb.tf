resource "aws_dynamodb_table" "users" {
  name         = "${var.workshop_stack_base_name}-users"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "userid"

  attribute {
    name = "userid"
    type = "S"
  }

  tags = {
    Name = "${var.workshop_stack_base_name}-users"
  }
}

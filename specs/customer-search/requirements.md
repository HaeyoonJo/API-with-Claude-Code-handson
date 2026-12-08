# Requirements: Customer Search Feature

## Context

Extending the existing Users Service (MVP) to support searching for users by email
address. The existing DynamoDB table, Lambda function, and API Gateway are already deployed.

## User Stories

### Requirement 1: Search by Email

**User Story:** As an API consumer, I want to search for users by email address so that
I can find a specific user without knowing their `userid`.

#### Acceptance Criteria

1. WHEN a GET request is sent to `/users/search?email=<value>`, THE System SHALL return
   all user records whose `email` field matches the provided value
2. WHEN no users match the search query, THE System SHALL return an empty list with HTTP 200
3. WHEN the `email` query parameter is missing, THE System SHALL return HTTP 400
4. THE search endpoint SHALL require the same JWT authentication as all other endpoints
5. THE search SHALL use a DynamoDB GSI (not a full table scan) for efficiency
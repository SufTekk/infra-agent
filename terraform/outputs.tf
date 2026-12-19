output "agent_local_role_arn" {
  description = "Put this in ~/.aws/config as the infra-agent profile's role_arn"
  value       = aws_iam_role.agent_local.arn
}

output "agent_ci_role_arn" {
  description = "Put this in the GitHub repo variable AWS_ROLE_ARN"
  value       = aws_iam_role.agent_ci.arn
}

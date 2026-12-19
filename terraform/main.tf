terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.region
}

data "aws_caller_identity" "current" {}

# Reuse the GitHub OIDC provider created in ecs-project/terraform/bootstrap
data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

locals {
  account_id  = data.aws_caller_identity.current.account_id
  profile_ids = values(var.models)

  # EU cross-region inference profiles in our region...
  profile_arns = [
    for id in local.profile_ids : "arn:aws:bedrock:${var.region}:${local.account_id}:inference-profile/${id}"
  ]
  # ...and the foundation models they route to, in EU regions only
  foundation_model_arns = [
    for id in local.profile_ids : "arn:aws:bedrock:eu-*::foundation-model/${trimprefix(id, "eu.")}"
  ]
}

# Least privilege: invoke ONLY the three approved models, ONLY through EU profiles
data "aws_iam_policy_document" "invoke_approved_models" {
  statement {
    sid       = "InvokeApprovedModelsInEU"
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = concat(local.profile_arns, local.foundation_model_arns)
  }
}

# Role 1: used locally by the agent (assumed from my IAM user via a profile)
data "aws_iam_policy_document" "local_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "AWS"
      identifiers = [data.aws_caller_identity.current.arn]
    }
  }
}

resource "aws_iam_role" "agent_local" {
  name               = "infra-agent-local"
  assume_role_policy = data.aws_iam_policy_document.local_trust.json
}

resource "aws_iam_role_policy" "agent_local" {
  name   = "invoke-approved-models"
  role   = aws_iam_role.agent_local.id
  policy = data.aws_iam_policy_document.invoke_approved_models.json
}

# Role 2: used by GitHub Actions to run evals (OIDC, no stored keys)
data "aws_iam_policy_document" "ci_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "repo:${var.github_owner}/${var.github_repo}:ref:refs/heads/main",
        "repo:${var.github_owner}@${var.github_owner_id}/${var.github_repo}@*:ref:refs/heads/main",
      ]
    }
  }
}

resource "aws_iam_role" "agent_ci" {
  name               = "infra-agent-ci"
  assume_role_policy = data.aws_iam_policy_document.ci_trust.json
}

resource "aws_iam_role_policy" "agent_ci" {
  name   = "invoke-approved-models"
  role   = aws_iam_role.agent_ci.id
  policy = data.aws_iam_policy_document.invoke_approved_models.json
}

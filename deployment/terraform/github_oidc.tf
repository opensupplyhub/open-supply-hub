# GitHub Actions OIDC access to Bedrock.
#
# The review-mining job ([Brain] Mine reviewer comments) calls Claude through
# Bedrock so its spend lands on the AWS bill beside the SLC submission quality
# check, under the same invocation alarm and cost budget rather than a separate
# vendor account.
#
# It cannot reuse the static AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY the
# deploy workflows carry: claude-code-action accepts only OIDC for Bedrock. So
# the workflow mints a short-lived OIDC token and assumes the role below, and
# no long-lived credential is added for it.
#
# The identity provider is account-wide, so exactly one environment per AWS
# account creates it (var.manage_github_oidc_provider, the same ownership
# pattern as manage_bedrock_cost_budget).

resource "aws_iam_openid_connect_provider" "github" {
  count = var.manage_github_oidc_provider ? 1 : 0

  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]

  # GitHub's OIDC endpoint is served behind a widely-rotated certificate, so
  # AWS no longer validates against this list for this provider. The value is
  # kept because the API still requires the field.
  thumbprint_list = ["6938fd4d98bab03faadb97b34396831e3780aea1"]
}

# Trust scoped to one workflow on the default branch. `sub` carries the branch
# and workflow, so a fork, another branch, or another workflow in this same
# repository cannot assume it. Widen this deliberately, never with a wildcard
# over the whole repository.
data "aws_iam_policy_document" "github_bedrock_assume_role" {
  count = var.manage_github_oidc_provider ? 1 : 0

  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github[0].arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "repo:${var.github_bedrock_repository}:ref:refs/heads/main",
      ]
    }
  }
}

resource "aws_iam_role" "github_bedrock" {
  count = var.manage_github_oidc_provider ? 1 : 0

  name               = "GitHubActionsBedrockMineReviews"
  description        = "Assumed by the review-mining workflow to invoke Bedrock"
  assume_role_policy = data.aws_iam_policy_document.github_bedrock_assume_role[0].json
}

# Same shape as the app task role's grant in iam.tf: the invocable models are
# variable-driven, and an ungranted model is denied, so keep this in sync with
# the --model passed in the workflow.
data "aws_iam_policy_document" "github_bedrock_invoke" {
  count = var.manage_github_oidc_provider ? 1 : 0

  statement {
    effect = "Allow"

    resources = concat(
      [
        for profile in var.bedrock_mine_reviews_inference_profiles :
        "arn:aws:bedrock:${var.bedrock_mine_reviews_region}:${data.aws_caller_identity.current.account_id}:inference-profile/${profile}"
      ],
      [
        for model in var.bedrock_mine_reviews_foundation_models :
        "arn:aws:bedrock:*::foundation-model/${model}"
      ],
    )

    actions = [
      "bedrock:InvokeModel",
      # The action streams its responses, which is a separate action from
      # InvokeModel and is denied without this.
      "bedrock:InvokeModelWithResponseStream",
    ]
  }
}

resource "aws_iam_role_policy" "github_bedrock_invoke" {
  count = var.manage_github_oidc_provider ? 1 : 0

  name   = "BedrockInvokeMineReviewsModel"
  role   = aws_iam_role.github_bedrock[0].name
  policy = data.aws_iam_policy_document.github_bedrock_invoke[0].json
}

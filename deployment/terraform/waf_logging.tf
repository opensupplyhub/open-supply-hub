#
# OSDEV-3614: AWS WAF logging for the web ACL in waf.tf.
#
# Only requests that a rule BLOCKED are kept (logging_filter below): the
# denylist and the API rate-based rules in Block mode. That answers "why was
# this client blocked?" and keeps the volume small.
# Requests a rule COUNTED are kept only while waf_rate_limit_action is
# "count", to see what the rate rules would block. The condition can't tell
# rules apart, so it also keeps every request from a rate-limit-exempt IP
# (the exempt label rules use the count action on all paths) and every /api/
# request with a session cookie (LabelSessionCookie); that's why it is off in
# Block mode.
#
# Blocked records carry the labels the request picked up, so
# "osh:session:present" in a rate-rule block means the request looked like
# a logged-in website user, even though the Cookie value is redacted.
#
# Constraints:
#   * A CloudFront-scoped web ACL can only log to a CloudWatch Logs log group
#     in us-east-1, and the log group name must start with "aws-waf-logs-".
#   * The log group needs a resource policy that lets the log delivery service
#     write into it. One policy per environment, named per environment, like
#     route53_query_logging.tf (CloudWatch Logs allows 10 per region/account).
#   * Authorization, Cookie and X-OAR-CLIENT-KEY values are redacted, so API
#     tokens, sessions and the web client key never land in the logs. The
#     header names stay, so we can still tell token requests apart.
#
# Find matched IPs with CloudWatch Logs Insights on the log group, e.g.:
#   fields httpRequest.clientIp as ip
#   | filter nonTerminatingMatchingRules.0.ruleId like /ApiRateLimit/
#       or terminatingRuleId like /ApiRateLimit/
#   | stats count(*) as matched by ip
#   | sort matched desc
#

locals {
  waf_logging_enabled = var.waf_enabled && var.waf_logging_enabled
  waf_log_group_name  = "aws-waf-logs-${lower(replace(var.project, " ", ""))}-${lower(var.environment)}"
}

resource "aws_cloudwatch_log_group" "waf" {
  provider = aws.us-east-1
  count    = local.waf_logging_enabled ? 1 : 0

  name              = local.waf_log_group_name
  retention_in_days = var.waf_log_retention_days

  tags = {
    Name        = local.waf_log_group_name
    Project     = var.project
    Environment = var.environment
  }
}

data "aws_iam_policy_document" "waf_logging" {
  count = local.waf_logging_enabled ? 1 : 0

  statement {
    sid    = "WafLogsDelivery"
    effect = "Allow"

    actions = [
      "logs:CreateLogStream",
      "logs:PutLogEvents",
    ]

    principals {
      type        = "Service"
      identifiers = ["delivery.logs.amazonaws.com"]
    }

    resources = ["${aws_cloudwatch_log_group.waf[0].arn}:*"]

    # Guards against the confused deputy problem: only our own account's
    # log deliveries may write into this log group.
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:logs:us-east-1:${data.aws_caller_identity.current.account_id}:*"]
    }
  }
}

resource "aws_cloudwatch_log_resource_policy" "waf_logging" {
  provider = aws.us-east-1
  count    = local.waf_logging_enabled ? 1 : 0

  policy_name     = "${lower(replace(var.project, " ", ""))}-${lower(var.environment)}-waf-logging"
  policy_document = data.aws_iam_policy_document.waf_logging[0].json
}

resource "aws_wafv2_web_acl_logging_configuration" "web_acl" {
  provider = aws.us-east-1
  count    = local.waf_logging_enabled ? 1 : 0

  resource_arn            = aws_wafv2_web_acl.web_acl[var.environment].arn
  log_destination_configs = [aws_cloudwatch_log_group.waf[0].arn]

  redacted_fields {
    single_header {
      name = "authorization"
    }
  }

  redacted_fields {
    single_header {
      name = "cookie"
    }
  }

  redacted_fields {
    single_header {
      name = "x-oar-client-key"
    }
  }

  logging_filter {
    default_behavior = "DROP"

    filter {
      behavior    = "KEEP"
      requirement = "MEETS_ANY"

      dynamic "condition" {
        for_each = var.waf_rate_limit_action == "count" ? [1] : []
        content {
          action_condition {
            action = "COUNT"
          }
        }
      }

      condition {
        action_condition {
          action = "BLOCK"
        }
      }
    }
  }

  depends_on = [aws_cloudwatch_log_resource_policy.waf_logging]
}

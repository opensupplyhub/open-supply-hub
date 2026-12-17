locals {
  short                  = "${replace(var.project, " ", "")}${var.environment}"
  files_bucket_name      = lower("${replace(var.project, " ", "")}-${var.environment}-files-${var.aws_region}")
  opensearch_domain_name = "${lower("${var.environment}")}-os-domain"
}

variable "project" {
  default = "Open Supply Hub"
}

variable "short_project" {
  default = "osh"
}

variable "environment" {
  default = "Staging"
}

variable "aws_region" {
  default = "eu-west-1"
}

variable "aws_availability_zones" {
  default = ["eu-west-1a", "eu-west-1b"]
}

variable "aws_key_name" {
}

variable "r53_service_discovery_zone" {
  default = "ogr-service.internal"
}

variable "r53_private_hosted_zone" {
}

variable "r53_public_hosted_zone" {
}

# Route 53 query logging ownership. A public hosted zone can hold only one query
# logging configuration, and several environments point at the same zone inside
# one AWS account, so exactly one environment must opt in per zone. See the
# ownership table in route53_query_logging.tf.
variable "route53_query_logging_enabled" {
  description = "Whether this environment owns, and therefore creates, the Route 53 query logging configuration for the zone named by r53_public_hosted_zone."
  type        = bool
  default     = false
}

variable "route53_query_log_extra_zones" {
  description = "Additional public hosted zone names whose Route 53 query logging configuration this environment owns. For zones that are not any environment's r53_public_hosted_zone, such as openapparel.org."
  type        = list(string)
  default     = []
}

variable "route53_query_log_retention_days" {
  description = "Retention, in days, of the CloudWatch Logs log groups that receive Route 53 public hosted zone DNS query logs."
  type        = number
  default     = 365

  validation {
    condition = contains(
      [0, 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653],
      var.route53_query_log_retention_days
    )
    error_message = "route53_query_log_retention_days must be a retention period CloudWatch Logs accepts (0 for never expire, or 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653)."
  }
}

variable "cloudfront_price_class" {
}

variable "cloudfront_auth_token" {
  type      = string
  default   = ""
  sensitive = true
}

variable "api_facilities_cache_default_ttl" {
  description = "Default TTL (seconds) for facilities OS ID detail endpoint"
  type        = number
  default     = 120
}

variable "api_facilities_cache_max_ttl" {
  description = "Max TTL (seconds) for facilities OS ID detail endpoint"
  type        = number
  default     = 120
}

variable "api_production_locations_cache_default_ttl" {
  description = "Default TTL (seconds) for production-locations OS ID detail endpoint"
  type        = number
  default     = 120
}

variable "api_production_locations_cache_max_ttl" {
  description = "Max TTL (seconds) for production-locations OS ID detail endpoint"
  type        = number
  default     = 120
}

variable "api_partner_field_groups_cache_default_ttl" {
  description = "Default TTL (seconds) for partner field groups endpoint"
  type        = number
  default     = 120
}

variable "api_partner_field_groups_cache_max_ttl" {
  description = "Max TTL (seconds) for partner field groups endpoint"
  type        = number
  default     = 300
}

variable "api_partner_fields_cache_default_ttl" {
  description = "Default TTL (seconds) for partner fields endpoint"
  type        = number
  default     = 120
}

variable "api_partner_fields_cache_max_ttl" {
  description = "Max TTL (seconds) for partner fields endpoint"
  type        = number
  default     = 300
}

variable "api_partner_group_contributors_cache_default_ttl" {
  description = "Default TTL (seconds) for partner group contributors endpoint"
  type        = number
  default     = 120
}

variable "api_partner_group_contributors_cache_max_ttl" {
  description = "Max TTL (seconds) for partner group contributors endpoint"
  type        = number
  default     = 300
}

variable "api_contributors_cache_default_ttl" {
  description = "Default TTL (seconds) for API contributors endpoints"
  type        = number
  default     = 120
}

variable "api_contributors_cache_max_ttl" {
  description = "Max TTL (seconds) for API contributors endpoints"
  type        = number
  default     = 300
}

variable "api_contributor_lists_sorted_cache_default_ttl" {
  description = "Default TTL (seconds) for API contributor lists sorted endpoints"
  type        = number
  default     = 120
}

variable "api_contributor_lists_sorted_cache_max_ttl" {
  description = "Max TTL (seconds) for API contributor lists sorted endpoints"
  type        = number
  default     = 300
}

variable "api_parent_companies_cache_default_ttl" {
  description = "Default TTL (seconds) for API parent companies endpoints"
  type        = number
  default     = 120
}

variable "api_parent_companies_cache_max_ttl" {
  description = "Max TTL (seconds) for API parent companies endpoints"
  type        = number
  default     = 300
}

variable "vpc_cidr_block" {
  default = "10.0.0.0/16"
}

variable "external_access_cidr_blocks" {
  type      = list(string)
  default   = []
  sensitive = true
}

variable "vpc_private_subnet_cidr_blocks" {
  default = ["10.0.1.0/24", "10.0.3.0/24"]
}

variable "vpc_public_subnet_cidr_blocks" {
  default = ["10.0.0.0/24", "10.0.2.0/24"]
}

variable "bastion_ami" {
}

variable "bastion_instance_type" {
}

variable "rds_allocated_storage" {
  default = "64"
}

variable "rds_engine_version" {
  default = "16"
}

variable "rds_parameter_group_family" {
  default = "postgres16"
}

variable "rds_instance_type" {
  default = "db.t3.micro"
}

variable "rds_storage_type" {
  default = "gp2"
}

variable "rds_iops" {
  # Required by AWS when rds_storage_type is "gp3" and allocated storage is at
  # or above the striping threshold (>= 400 GiB for PostgreSQL), where the valid
  # range is 12000-64000 and the 12000 baseline is included at no extra cost.
  # Leave at 0 for gp2, where IOPS scale automatically with storage size.
  default = 0
}

variable "rds_database_identifier" {
}

variable "rds_database_name" {
  sensitive = true
}

variable "rds_database_username" {
  type      = string
  default   = ""
  sensitive = true
}

variable "rds_database_password" {
  type      = string
  default   = ""
  sensitive = true
}

variable "rds_backup_retention_period" {
  default = "30"
}

variable "rds_backup_window" {
  default = "04:00-04:30"
}

variable "rds_maintenance_window" {
  default = "sun:04:30-sun:05:30"
}

variable "rds_auto_minor_version_upgrade" {
  default = true
}

variable "rds_allow_major_version_upgrade" {
  default     = false
  type        = bool
  description = "Indicates that major PostgreSQL engine version upgrades are allowed."
}

variable "rds_apply_immediately" {
  default     = false
  type        = bool
  description = "Specifies whether any database modifications are applied immediately, or during the next maintenance window."
}

variable "rds_final_snapshot_identifier" {
  default = "osh-rds-snapshot"
}

variable "rds_monitoring_interval" {
  default = "60"
}

variable "rds_skip_final_snapshot" {
  default = false
}

variable "rds_copy_tags_to_snapshot" {
  default = true
}

variable "rds_multi_az" {
  default = false
}

variable "rds_storage_encrypted" {
  sensitive = true
  default   = false
}

variable "rds_seq_page_cost" {
  default = "1"
}

variable "rds_random_page_cost" {
  default = "1"
}

variable "rds_log_min_duration_statement" {
  default = "500"
}

variable "rds_log_connections" {
  default = "0"
}

variable "rds_log_disconnections" {
  default = "0"
}

variable "rds_log_lock_waits" {
  default = "1"
}

variable "rds_log_temp_files" {
  default = "500"
}

variable "rds_log_autovacuum_min_duration" {
  default = "250"
}

variable "rds_shared_preload_libraries" {
  description = "Comma-separated libraries loaded at PostgreSQL server start. Must include pgaudit so that database activity auditing is available (SOC 2). Static parameter: an instance reboot is required for changes to take effect."
  type        = string
  default     = "pg_stat_statements,pgaudit"

  validation {
    condition     = contains([for library in split(",", lower(replace(var.rds_shared_preload_libraries, " ", ""))) : library], "pgaudit")
    error_message = "rds_shared_preload_libraries must include pgaudit. Database activity auditing is a SOC 2 requirement (OSDEV-2997) and pgaudit only loads at server start."
  }

  validation {
    condition     = contains([for library in split(",", lower(replace(var.rds_shared_preload_libraries, " ", ""))) : library], "pg_stat_statements")
    error_message = "rds_shared_preload_libraries must include pg_stat_statements. Setting this parameter in a custom parameter group replaces the postgres16 family default outright, so dropping it from the list disables query statistics silently rather than raising an error."
  }
}

variable "rds_pgaudit_log" {
  description = "Comma-separated classes of SQL statements recorded by pgaudit. Classes: none, all, ddl, function, misc, misc_set, read, role, write; a class can be subtracted by prefixing it with '-' (e.g. \"all,-misc\"). Deliberately \"none\" for phase 1 of the staged rollout: CREATE EXTENSION pgaudit has to land before this is set, or DDL records are written without object type or object name. OSDEV-3236 flips it to \"ddl,role\". See doc/ops/database-auditing.md."
  type        = string
  default     = "ddl,role"

  validation {
    condition = alltrue([
      for class in split(",", lower(replace(var.rds_pgaudit_log, " ", ""))) :
      contains([
        "none", "all", "ddl", "function", "misc", "misc_set", "read", "role", "write",
        "-all", "-ddl", "-function", "-misc", "-misc_set", "-read", "-role", "-write"
      ], class)
    ])
    error_message = "rds_pgaudit_log accepts only the pgaudit classes none, all, ddl, function, misc, misc_set, read, role and write, optionally prefixed with '-' to subtract. An unsupported class makes pgaudit raise an error at session start."
  }

  validation {
    condition     = !contains([for class in split(",", lower(replace(var.rds_pgaudit_log, " ", ""))) : class], "none") || lower(replace(var.rds_pgaudit_log, " ", "")) == "none"
    error_message = "rds_pgaudit_log cannot combine \"none\" with other classes. Use \"none\" on its own to disable session auditing during the first phase of the staged rollout."
  }
}

variable "rds_cpu_threshold_percent" {
  default = "75"
}

variable "rds_disk_queue_threshold" {
  default = "10"
}

variable "rds_free_disk_threshold_bytes" {
  description = "FreeStorageSpace below which SNS pages (~10% of rds_allocated_storage; set per env in deployment/environments)"
  default     = "5000000000"
}

variable "rds_free_memory_threshold_bytes" {
  description = "FreeableMemory below which SNS pages (~5% of instance RAM; set per env in deployment/environments)"
  default     = "128000000"
}

variable "rds_cpu_credit_balance_threshold" {
  default = "30"
}

variable "rds_database_connections_alarm_threshold" {
  description = "Average DatabaseConnections above which SNS pages (~80% of instance max_connections; set per env in deployment/environments)"
  default     = "90"
}

variable "rds_work_mem" {
  default = "65536"
}

variable "rds_deletion_protection" {
  default = true
}

variable "snapshot_identifier" {
  default     = ""
  type        = string
  description = "The name of the snapshot (if any) the database should be created from"
}

variable "app_ecs_desired_count" {
  default = "1"
}

variable "app_ecs_deployment_min_percent" {
  default = "100"
}

variable "app_ecs_deployment_max_percent" {
  default = "200"
}

variable "app_ecs_grace_period_seconds" {
  default = "180"
}

variable "app_fargate_cpu" {
  default = "256"
}

variable "app_fargate_memory" {
  default = "512"
}

variable "app_dd_fargate_cpu" {
  default = "512"
}

variable "app_dd_fargate_memory" {
  default = "1024"
}

variable "app_logstash_fargate_cpu" {
  type    = number
  default = 512
}

variable "app_logstash_fargate_memory" {
  type    = number
  default = 2048
}

variable "cli_fargate_cpu" {
  default = "256"
}

variable "cli_fargate_memory" {
  default = "1024"
}

variable "image_tag" {
}

variable "app_port" {
  default = "8080"
}

variable "opensearch_port" {
  default = "443"
}

variable "gunicorn_worker_timeout" {
  default = "180"
}

variable "gunicorn_workers" {
  default = "1"
}

variable "google_server_side_api_key" {
  type      = string
  default   = ""
  sensitive = true
}

variable "google_client_side_api_key" {
  type      = string
  default   = ""
  sensitive = true
}

variable "google_analytics_key" {
  type      = string
  default   = ""
  sensitive = true
}

variable "rollbar_server_side_access_token" {
  type      = string
  default   = ""
  sensitive = true
}

variable "rollbar_client_side_access_token" {
  type      = string
  default   = ""
  sensitive = true
}

variable "django_secret_key" {
  type      = string
  default   = ""
  sensitive = true
}

variable "default_from_email" {
  type      = string
  default   = ""
  sensitive = true
}

variable "data_from_email" {
  type      = string
  default   = ""
  sensitive = true
}

variable "notification_email_to" {
  type      = string
  default   = ""
  sensitive = true
}

variable "hubspot_api_key" {
  default   = ""
  sensitive = true
}

variable "hubspot_subscription_id" {
  default   = ""
  sensitive = true
}

variable "batch_default_ce_spot_fleet_bid_percentage" {
  default = "40"
}

variable "batch_notifications_ce_spot_fleet_bid_percentage" {
  default = "40"
}

variable "batch_export_csv_ce_spot_fleet_bid_percentage" {
  type    = number
  default = 60
}

variable "batch_ami_id" {
  # Latest ECS-optimized Amazon Linux AMI in eu-west-1
  # See: https://docs.aws.amazon.com/AmazonECS/latest/developerguide/ecs-optimized_AMI.html
  default = "ami-002e2fef4b94f8fd0"
}

variable "batch_default_job_vcpus" {
  default = 2
}

variable "batch_default_job_memory" {
  default = 4096
}

variable "batch_default_ce_min_vcpus" {
  default = "0"
}

variable "batch_default_ce_desired_vcpus" {
  default = "0"
}

variable "batch_default_ce_max_vcpus" {
  default = "16"
}

variable "batch_default_ce_instance_types" {
  type = list(string)

  default = [
    "c5",
    "m5",
  ]
}

variable "batch_notifications_ce_min_vcpus" {
  default = "0"
}

variable "batch_export_csv_ce_min_vcpus" {
  type    = number
  default = 0
}

variable "batch_notifications_ce_desired_vcpus" {
  default = "0"
}

variable "batch_export_csv_ce_desired_vcpus" {
  type    = number
  default = 0
}

variable "batch_notifications_ce_max_vcpus" {
  default = "16"
}

variable "batch_export_csv_ce_max_vcpus" {
  type    = number
  default = 4
}

variable "batch_notifications_ce_instance_types" {
  type = list(string)

  default = [
    "c5",
    "m5",
  ]
}

variable "batch_export_csv_ce_instance_types" {
  type = list(string)

  default = [
    "c5",
    "m5",
    "m4",
    "c4",
  ]
}

variable "batch_partner_data_file_upload_ce_spot_fleet_bid_percentage" {
  type    = number
  default = 60
}

variable "batch_partner_data_file_upload_ce_min_vcpus" {
  type    = number
  default = 0
}

variable "batch_partner_data_file_upload_ce_desired_vcpus" {
  type    = number
  default = 0
}

variable "batch_partner_data_file_upload_ce_max_vcpus" {
  type    = number
  default = 2
}

variable "batch_partner_data_file_upload_ce_instance_types" {
  type = list(string)

  default = [
    "c5",
    "m5",
    "c4",
    "m4",
  ]
}

variable "app_cli_state_machine_timeout_seconds" {
  default = "600"
}

variable "check_api_limits_schedule_expression" {
  default = "rate(1 hour)"
}

variable "update_expired_download_limits_schedule_expression" {
  default = "cron(0 0 * * ? *)" # Once per day at 00:00 UTC.
}

variable "ec2_service_role_policy_arn" {
  default = "arn:aws:iam::aws:policy/service-role/AmazonEC2ContainerServiceforEC2Role"
}

variable "batch_service_role_policy_arn" {
  default = "arn:aws:iam::aws:policy/service-role/AWSBatchServiceRole"
}

variable "spot_fleet_service_role_policy_arn" {
  default = "arn:aws:iam::aws:policy/service-role/AmazonEC2SpotFleetTaggingRole"
}

variable "aws_lambda_service_role_policy_arn" {
  default = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

variable "oar_client_key" {
  type      = string
  default   = ""
  sensitive = true
}

variable "aws_cloudfront_canonical_user_id" {
  default = "c4c1ede66af53448b93c283ce9448c4ba468c9432aa01d700d3878632f77d2d0"
}

variable "memcached_view_cache_timeout_seconds" {
  description = "Timeout in seconds for Memcached view cache (MEMCACHED_VIEW_CACHE_TIMEOUT_SECONDS)"
  type        = number
  default     = 600
}

variable "ec_memcached_identifier" {}

variable "ec_memcached_port" {
  default = 11211
}

variable "ec_memcached_parameter_group_family" {
  default = "memcached1.6"
}

variable "ec_memcached_maintenance_window" {
  default = "sun:02:30-sun:03:30"
}

variable "ec_memcached_desired_clusters" {
  default = 1
}

variable "ec_memcached_instance_type" {
  default = "cache.t3.medium"
}

variable "ec_memcached_engine_version" {
  default = "1.6.12"
}

variable "ec_memcached_alarm_cpu_threshold_percent" {
  default = "75"
}

variable "ec_memcached_alarm_memory_threshold_bytes" {
  description = "FreeableMemory below which SNS pages (~16% of cache.t3.medium RAM / 500 MB; shared across envs)"
  default     = "500000000"
}

variable "ec_memcached_max_item_size" {
  # 1MB
  default = "1048576"
}

variable "CORS_ALLOWED_ORIGIN_REGEXES" {
  type    = string
  default = "http://localhost, https://127.0.0.1"
}

variable "topic_dedup_basic_name" {
  default = "basic_name"
}

variable "consumer_client_id" {
  default = "user"
}

variable "consumer_group_id" {
  default = "group"
}

variable "app_dd_ecs_desired_count" {
  default = "1"
}

variable "app_dd_ecs_deployment_min_percent" {
  default = "100"
}

variable "app_dd_ecs_deployment_max_percent" {
  default = "200"
}

variable "security_protocol" {
  default = "SSL"
}

variable "claim_from_email" {
  type      = string
  default   = ""
  sensitive = true
}

variable "dedupe_hub_live" {
  default = false
}

variable "similarity_scoring_enabled" {
  type    = bool
  default = false
}

variable "similarity_decision_enabled" {
  type    = bool
  default = false

  validation {
    condition     = !var.similarity_decision_enabled || var.similarity_scoring_enabled
    error_message = "similarity_decision_enabled requires similarity_scoring_enabled. Dedupe Hub refuses to start on this combination, so catching it at plan time avoids deploying a task that crash-loops with matching stopped."
  }
}

variable "dedupe_hub_name" {
}
variable "dedupe_hub_version" {
}
variable "instance_source" {
  default = "os_hub"
}

# The account whose claim review notes are flagged is_automated on the
# claims API (reminder emails, LLM review notes) — see
# CLAIMS_AUTOMATION_ACCOUNT_EMAIL in src/django/oar/settings.py.
variable "claims_automation_account_email" {
  default = "data@opensupplyhub.org"
}

variable "opensearch_instance_type" {
  type    = string
  default = "t3.small.search"
}

variable "opensearch_auth_type" {
  type    = string
  default = "aws_iam"
}

variable "opensearch_ssl" {
  type    = bool
  default = true
}

variable "opensearch_ssl_cert_verification" {
  type    = bool
  default = true
}

variable "production_locations_pipeline_update_interval_minutes" {
  type    = number
  default = 15
}

variable "moderation_events_pipeline_update_interval_minutes" {
  type    = number
  default = 1
}

variable "app_logstash_ecs_desired_count" {
  type    = number
  default = 1
}

variable "app_logstash_ecs_deployment_min_percent" {
  type    = number
  default = 100
}

variable "app_logstash_ecs_deployment_max_percent" {
  type    = number
  default = 200
}

variable "anonymizer_destination_aws_account" {
  type    = string
  default = ""
}

variable "anonymizer_db_identifier" {
  type    = string
  default = "database-anonymizer"
}

variable "anonymizer_image_tag" {
  type    = string
  default = "v0.0.1"
}

variable "anonymizer_schedule_expression" {
  type    = string
  default = "cron(0 10 ? * SAT *)"
}

variable "anonymizer_kms_key_admin_users" {
  type      = list(any)
  default   = []
  sensitive = true
}

variable "database_anonymizer_enabled" {
  type    = bool
  default = false
}

variable "anonymized_database_dump_enabled" {
  type    = bool
  default = false
}

variable "anonymized_database_kms_key_id" {
  type      = string
  default   = ""
  sensitive = true
}

variable "anonymized_database_instance_type" {
  type    = string
  default = "db.t3.micro"
}

variable "anonymized_database_identifier" {
  type    = string
  default = "database-anonymizer"
}

variable "anonymized_database_schedule_expression" {
  type    = string
  default = "cron(0 5 ? * SAT *)"
}

variable "anonymized_database_name" {
  type      = string
  default   = ""
  sensitive = true
}

variable "anonymized_database_username" {
  type      = string
  default   = ""
  sensitive = true
}

variable "anonymized_database_password" {
  type      = string
  default   = ""
  sensitive = true
}

variable "database_restore_enabled" {
  description = "Create the one-off Fargate task that restores the anonymized dump into this environment's database (database_restore.tf)"
  type        = bool
  default     = false
}

variable "database_restore_dump_s3_bucket" {
  description = "Bucket holding the anonymized dump the restore task loads"
  type        = string
  default     = "oshub-dumps-anonymized"
}

variable "database_restore_dump_s3_key" {
  description = "Key of the anonymized dump the restore task loads"
  type        = string
  default     = "osh_prod_large_anon.dump"
}

variable "database_restore_fargate_cpu" {
  description = "CPU units for the database restore task (4096 = 4 vCPU)"
  type        = number
  default     = 4096
}

variable "database_restore_fargate_memory" {
  description = "Memory (MiB) for the database restore task"
  type        = number
  default     = 16384
}

variable "database_restore_ephemeral_storage_gib" {
  description = "Task storage (GiB) for the downloaded dump; Fargate allows 21-200"
  type        = number
  default     = 100
}

variable "database_restore_jobs" {
  description = "pg_restore parallel jobs; keep at or below the target RDS instance's vCPUs"
  type        = number
  default     = 8
}

variable "codebuild_github_runner_enabled" {
  description = "Toggle to enable the CodeBuild project acting as an ephemeral GitHub Actions runner"
  type        = bool
  default     = false
}

variable "codebuild_github_runner_project_name" {
  description = "CodeBuild project name; workflows reference it as runs-on: codebuild-<name>-.... Must stay in sync with the runs-on labels in .github/workflows."
  type        = string
  default     = "osh-github-actions-runner"
}

variable "codebuild_github_runner_repository_url" {
  type    = string
  default = "https://github.com/opensupplyhub/open-supply-hub.git"
}

variable "codebuild_github_runner_connection_arn" {
  description = "ARN of the manually created CodeConnections connection to the opensupplyhub GitHub org"
  type        = string
  default     = ""
  sensitive   = true
}

variable "codebuild_github_runner_compute_type" {
  type    = string
  default = "BUILD_GENERAL1_LARGE"
}

variable "codebuild_github_runner_build_timeout" {
  description = "Build timeout in minutes for runner jobs (DB dump/restore run 85-150 minutes)"
  type        = number
  default     = 300
}

variable "export_csv_enabled" {
  description = "Toggle to enable or disable the export csv scheduled job"
  type        = bool
  default     = true
}

variable "export_csv_schedule_expression" {
  type        = string
  default     = "cron(0 0 1 * ? *)"
  description = "The schedule expression for the export csv job"
}

variable "google_service_account_creds_base64" {
  type        = string
  default     = ""
  sensitive   = true
  description = "Base64-encoded Google service account key"
}

variable "google_drive_shared_directory_id" {
  type        = string
  sensitive   = true
  description = "The ID of the shared directory in Google Drive"
}

variable "app_ecs_max_cpu_threshold" {
  description = "Threshold for max CPU usage"
  default     = 85
  type        = number
}

variable "app_ecs_min_cpu_threshold" {
  description = "Threshold for min CPU usage"
  default     = 10
  type        = number
}

variable "app_ecs_max_cpu_evaluation_period" {
  description = "The number of periods over which data is compared to the specified threshold for max cpu metric alarm"
  default     = 3
  type        = number
}

variable "app_ecs_min_cpu_evaluation_period" {
  description = "The number of periods over which data is compared to the specified threshold for min cpu metric alarm"
  default     = 3
  type        = number
}

variable "app_ecs_max_cpu_period" {
  description = "The period in seconds over which the specified statistic is applied for max cpu metric alarm"
  default     = 60
  type        = number
}

variable "app_ecs_min_cpu_period" {
  description = "The period in seconds over which the specified statistic is applied for min cpu metric alarm"
  default     = 60
  type        = number
}

variable "app_ecs_scale_target_max_capacity" {
  description = "The max capacity of the scalable target"
  default     = 5
  type        = number
}

variable "app_ecs_scale_target_min_capacity" {
  description = "The min capacity of the scalable target"
  default     = 1
  type        = number
}

variable "app_ecs_cooldown_scale_up" {
  description = "Cooldown period for scaling actions"
  default     = 60
  type        = number
}

variable "app_ecs_cooldown_scale_down" {
  description = "Cooldown period for scaling actions"
  default     = 60
  type        = number
}

variable "vanta_assumed_role_external_ids" {
  type      = list(any)
  default   = []
  sensitive = true
}

variable "vanta_assumed_role_principals" {
  type      = list(any)
  default   = []
  sensitive = true
}

variable "ip_whitelist" {
  type        = list(string)
  default     = []
  description = "List of IP addresses to allow through the AWS WAF"
  sensitive   = true
}

variable "ip_denylist" {
  type        = list(string)
  default     = []
  description = "List of IP addresses to block through the AWS WAF"
  sensitive   = true
}

variable "waf_enabled" {
  type    = bool
  default = false
}

variable "waf_rate_limit_enabled" {
  type        = bool
  default     = false
  description = "Add the API rate-based rules to the WAF web ACL (requires waf_enabled)"
}

variable "waf_rate_limit_action" {
  type        = string
  default     = "count"
  description = "Action of the API rate-based rules: count (only record matches) or block (respond with 429)"

  validation {
    condition     = contains(["count", "block"], var.waf_rate_limit_action)
    error_message = "waf_rate_limit_action must be either \"count\" or \"block\"."
  }
}

variable "waf_rate_limit_evaluation_window_sec" {
  type        = number
  default     = 300
  description = "Time window, in seconds, over which the API rate-based rules count requests per IP"

  validation {
    condition     = contains([60, 120, 300, 600], var.waf_rate_limit_evaluation_window_sec)
    error_message = "waf_rate_limit_evaluation_window_sec must be one of 60, 120, 300 or 600."
  }
}

variable "waf_api_rate_limit_per_ip" {
  type        = number
  default     = 2000
  description = "Maximum /api/ requests per IP within the evaluation window, for all requests"

  validation {
    condition     = var.waf_api_rate_limit_per_ip >= 10 && var.waf_api_rate_limit_per_ip <= 2000000000
    error_message = "waf_api_rate_limit_per_ip must be between 10 and 2000000000."
  }
}

variable "waf_api_anon_rate_limit_per_ip" {
  type        = number
  default     = 500
  description = "Maximum /api/ requests per IP within the evaluation window, for requests without an API token"

  validation {
    condition     = var.waf_api_anon_rate_limit_per_ip >= 10 && var.waf_api_anon_rate_limit_per_ip <= 2000000000
    error_message = "waf_api_anon_rate_limit_per_ip must be between 10 and 2000000000."
  }
}

variable "waf_logging_enabled" {
  type        = bool
  default     = false
  description = "Send AWS WAF logs (only counted or blocked requests) to a CloudWatch Logs log group in us-east-1 (requires waf_enabled)"
}

variable "waf_log_retention_days" {
  type        = number
  default     = 365
  description = "Retention, in days, of the AWS WAF log group. 365 like the other CloudWatch log groups, for the Vanta SOC 2 log retention test"

  validation {
    condition = contains(
      [0, 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653],
      var.waf_log_retention_days
    )
    error_message = "waf_log_retention_days must be a retention period CloudWatch Logs accepts (0 for never expire, or 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653)."
  }
}

variable "enable_legacy_info_site_redirect" {
  type    = bool
  default = false
}

variable "enable_homepage_proxy" {
  type        = bool
  default     = false
  description = "When true, proxies opensupplyhub.org/ to the Craft CMS homepage."
}

variable "identity_record_allowlist" {
  type        = list(string)
  default     = []
  description = "OS IDs that may have an identity record registered against them. When empty, no restriction is applied and the CloudFront function is not created. Matched case-insensitively. Not sensitive: these are public identifiers that resolve on the site by design."
  validation {
    condition     = length([for id in var.identity_record_allowlist : id if trimspace(id) != id]) == 0
    error_message = "identity_record_allowlist entries must not carry leading or trailing whitespace; such an entry can never match."
  }
}

variable "craft_cms_origin_domain" {
  type        = string
  default     = ""
  description = "Hostname of the Craft CMS origin (Servd) used when enable_homepage_proxy is true. Set per-environment in tfvars (e.g. open-supply.staging.servd.dev)."
  validation {
    condition     = !var.enable_homepage_proxy || trimspace(var.craft_cms_origin_domain) != ""
    error_message = "craft_cms_origin_domain must be set when enable_homepage_proxy is true."
  }
}


# Stripe variables

variable "stripe_secret_key" {
  type        = string
  default     = ""
  sensitive   = true
  description = "Stripe secret key for payment processing"
}

variable "stripe_webhook_secret" {
  type        = string
  default     = ""
  sensitive   = true
  description = "Stripe webhook secret for payment processing"
}

variable "stripe_price_id" {
  type        = string
  description = "Stripe price ID for subscription plans"
  sensitive   = true
}

# Dark visitors variables

variable "dark_visitors_project_key" {
  type        = string
  default     = ""
  description = "Dark Visitors project key"
  sensitive   = true
}

variable "dark_visitors_token" {
  type        = string
  default     = ""
  description = "Dark Visitors token"
  sensitive   = true
}

variable "dromo_license_key" {
  type        = string
  default     = ""
  description = "Dromo license key for data management"
  sensitive   = true
}

variable "dromo_schema_id" {
  type        = string
  default     = ""
  description = "Dromo schema ID for data management"
}

variable "earth_genome_contributor_id_secret_name" {
  type        = string
  default     = ""
  description = "ID of the api_contributor row the Earth Genome candidate ingest writes under. Only this contributor may create candidate (nameless) facilities (OSDEV-3248). Empty means nobody may; set per environment before the ingest runs."
}

variable "earth_index_api_url" {
  type        = string
  default     = "https://api.earthindex.ai"
  description = "URL for the CLI task: base URL of the Earth Index API that `ingest_satellite_detections --project` exports deep-search results from (OSDEV-3244)."
}

variable "earth_index_api_key_secret_name" {
  type        = string
  default     = ""
  sensitive   = true
  description = "API KEY for the CLI task: an Earth Index API key (bearer token). Empty means the ingest can only read from a file (OSDEV-3244)."
}

variable "earth_index_project_id_secret_name" {
  type        = string
  default     = ""
  description = "Project ID for the CLI task: the Earth Index project `ingest_satellite_detections --project` uses when given no value (OSDEV-3244)."
}

# VPN EC2 variables

variable "vpn_ec2_ami" {
  type        = string
  description = "VPN EC2 AMI"
}

# DB Sync variables

variable "source_db_port" {
  description = "Source database port"
  type        = number
  default     = 5432
}

variable "source_db_name" {
  description = "Source database name"
  type        = string
  default     = ""
  sensitive   = true
}

variable "source_db_user" {
  description = "Source database user"
  type        = string
  default     = ""
  sensitive   = true
}

variable "source_db_password" {
  description = "Source database password"
  type        = string
  default     = ""
  sensitive   = true
}

variable "db_sync_chunk_size" {
  description = "Chunk size for a table in source database for database sync"
  type        = number
  default     = 1000
}

variable "db_sync_max_retries" {
  description = "Maximum number of retries for failed sync operations"
  type        = number
  default     = 3
}

variable "email_anonymization_secret" {
  description = "Secret key for email anonymization in database sync"
  type        = string
  default     = ""
  sensitive   = true
}

variable "db_sync_enabled" {
  description = "Whether to enable the database sync scheduled job"
  type        = bool
  default     = false
}

variable "db_sync_schedule_expression" {
  description = "Schedule for db sync (7:00 AM UTC)"
  type        = string
  default     = "cron(0 7 * * ? *)"
}

# Database private link variables

variable "is_database_private_link_provider" {
  type        = bool
  description = "Whether the current account is the provider of the database private link"
  default     = false
}

variable "is_database_private_link_consumer" {
  type        = bool
  description = "Whether the current account is the consumer of the database private link"
  default     = false
}

variable "database_private_link_vpc_endpoint_service_name" {
  type        = string
  sensitive   = true
  description = "The name of the VPC endpoint service in the provider VPC"
  default     = ""
}

# AWS Chatbot → Slack (CloudWatch alarms on aws_sns_topic.global).
# One Slack channel may have only one Chatbot config per AWS account. See doc/ops/monitoring.md.

variable "aws_chatbot_manage_channel_configuration" {
  type        = bool
  description = "If true, this env creates/updates the Chatbot Slack channel config (and IAM role). Set false for sibling envs that share the same AWS account and Slack channel."
  default     = true
}

variable "aws_chatbot_additional_sns_topic_arns" {
  type        = list(string)
  description = "Extra SNS topic ARNs to attach to this env's Chatbot channel config (sibling envs in the same AWS account). Prefer aws_chatbot_additional_sns_topic_arns_secret_name (SM JSON list); this direct var is the fallback when the secret name is omitted. Leave empty until sibling topics exist."
  sensitive   = true
  default     = []
}

variable "aws_chatbot_slack_config_secret_name" {
  type        = string
  description = "SM secret name for Chatbot Slack IDs as JSON {\"team_id\":\"…\",\"channel_id\":\"…\"}. Required when aws_chatbot_manage_channel_configuration is true."
  default     = ""

  validation {
    condition     = !var.aws_chatbot_manage_channel_configuration || var.aws_chatbot_slack_config_secret_name != ""
    error_message = "When aws_chatbot_manage_channel_configuration is true, set aws_chatbot_slack_config_secret_name."
  }
}

# ContriBot variables

variable "contribot_monday_board_id" {
  type        = string
  description = "ID of the Monday board where ContriBot posts updates."
  default     = ""
}

variable "contribot_google_drive_shared_directory_id" {
  type        = string
  description = "Google Drive folder ID where ContriBot uploads ContriCleaner reports."
  default     = ""
}

variable "contribot_schedule_expression" {
  type        = string
  description = "Schedule expression for the ContriBot Step Functions workflow."
  default     = "rate(5 minutes)"
}

variable "contribot_schedule_enabled" {
  type        = bool
  description = <<-EOT
    Whether the ContriBot fetch and retry schedules are active. Set to false to
    pause the instance without destroying anything -- the DynamoDB cursor is
    left untouched, so re-enabling resumes from where it stopped. Both rules are
    governed together: disabling only the fetch rule leaves the retry rule
    re-driving FAILED lists.
  EOT
  default     = true
}

variable "contribot_last_list_id" {
  type        = string
  description = "Initial fetch_lists resume watermark when the DynamoDB cursor item is missing or invalid."
  default     = "NaN"
}

variable "contribot_min_list_age_minutes" {
  type        = number
  description = "fetch_lists leaves lists uploaded more recently than this for a later run, so the contributor's list-cleaning review window (60 minutes from the end of the parse) has closed before ContriBot reports on the list."
  default     = 90

  validation {
    condition     = var.contribot_min_list_age_minutes >= 0 && floor(var.contribot_min_list_age_minutes) == var.contribot_min_list_age_minutes
    error_message = "contribot_min_list_age_minutes must be a non-negative integer."
  }
}

variable "contribot_max_attempts" {
  type        = number
  description = "Maximum process_list attempts before a FAILED facility list is left for ops follow-up."
  default     = 3

  validation {
    condition     = var.contribot_max_attempts >= 1 && floor(var.contribot_max_attempts) == var.contribot_max_attempts
    error_message = "contribot_max_attempts must be a positive integer."
  }
}

variable "bedrock_submission_quality_region" {
  type        = string
  description = "Region of the Bedrock inference profiles the SLC submission quality check may invoke. Must match the app's BEDROCK_AWS_REGION."
  default     = "eu-west-1"
}

variable "bedrock_submission_quality_inference_profiles" {
  type        = list(string)
  description = "Bedrock inference profile IDs the SLC submission quality check may invoke. The active one is selected by the app's BEDROCK_SUBMISSION_QUALITY_MODEL_ID env var; keep the two in sync."
  default     = ["eu.anthropic.claude-haiku-4-5-20251001-v1:0"]
}

variable "bedrock_submission_quality_foundation_models" {
  type        = list(string)
  description = "Foundation model IDs underlying the inference profiles above. Granted region-wildcarded because cross-region profiles route across regions."
  default     = ["anthropic.claude-haiku-4-5-20251001-v1:0"]
}

variable "bedrock_invocations_alarm_hourly_threshold" {
  type        = number
  description = "Hourly sum of Bedrock Invocations above which the runaway alarm fires. Organic SLC submission-quality volume is a handful of calls per day, so keep this orders of magnitude above real traffic; it exists to catch retry loops and scripted abuse within the hour."
  default     = 100
}

variable "manage_bedrock_cost_budget" {
  type        = bool
  description = "Whether this environment creates the account-level AWS Budget for Bedrock spend. Budgets are account-wide: set true in exactly one environment per AWS account, like aws_chatbot_manage_channel_configuration."
  default     = false
}

variable "bedrock_cost_budget_monthly_limit_usd" {
  type        = string
  description = "Monthly USD limit for the Bedrock cost budget. Alerts at 80% actual and 100% forecasted spend via the global SNS topic (Slack)."
  default     = "25"
}

variable "manage_github_oidc_provider" {
  type        = bool
  description = "Whether this environment creates the GitHub Actions OIDC provider and the Bedrock role the review-mining workflow assumes. The provider is account-wide: set true in exactly one environment per AWS account, like manage_bedrock_cost_budget."
  default     = false
}

variable "github_bedrock_repository" {
  type        = string
  description = "owner/repo allowed to assume the review-mining Bedrock role. The trust policy pins this to the default branch and one workflow; widen it deliberately, never with a repository-wide wildcard."
  default     = "opensupplyhub/open-supply-hub"
}

variable "bedrock_mine_reviews_region" {
  type        = string
  description = "Region of the Bedrock inference profiles the review-mining workflow may invoke. Must match the aws-region the workflow configures."
  default     = "eu-west-1"
}

variable "bedrock_mine_reviews_inference_profiles" {
  type        = list(string)
  description = "Bedrock inference profile IDs the review-mining workflow may invoke. Keep in sync with the --model passed in mine-reviews.yml; an ungranted model is denied."
  default     = ["eu.anthropic.claude-opus-5"]
}

variable "bedrock_mine_reviews_foundation_models" {
  type        = list(string)
  description = "Foundation model IDs underlying the inference profiles above. Granted region-wildcarded because cross-region profiles route across regions."
  default     = ["anthropic.claude-opus-5"]
}

variable "resolver_throttled_alarm_threshold" {
  type        = number
  description = "Number of throttled identity-resolver requests in an hour above which the alarm pages Slack. Deliberately not zero: occasional throttling is the limiter working, and one caller behind a corporate address can reach the burst rate legitimately. Sustained throttling is the signal, meaning either abuse or a real integrator who needs a higher allowance and is being refused."
  default     = 100
}

variable "lambda_errors_alarm_threshold" {
  type        = number
  description = "Sum of AWS/Lambda Errors over 5 minutes, across all functions in the environment's region, above which the alarm pages Slack. Defaults to 0 so any single Lambda error is surfaced; raise it per environment only if a known-noisy function makes that impractical."
  default     = 0
}

# ---------------------------------------------------------------------------
# AWS Secrets Manager secret names (public tfvars). Values are CLI-owned in SM.
# When a name is set, Terraform resolves ARN/value via data sources in secrets.tf.
# ---------------------------------------------------------------------------

variable "rds_master_secret_name" {
  type        = string
  default     = ""
  description = "SM secret name for RDS master credentials JSON {username,password}."
}

variable "django_secret_key_secret_name" {
  type    = string
  default = ""
}

variable "cloudfront_auth_token_secret_name" {
  type    = string
  default = ""
}

variable "default_from_email_secret_name" {
  type    = string
  default = ""
}

variable "data_from_email_secret_name" {
  type    = string
  default = ""
}

variable "notification_email_to_secret_name" {
  type    = string
  default = ""
}

variable "claim_from_email_secret_name" {
  type    = string
  default = ""
}

variable "google_server_side_api_key_secret_name" {
  type    = string
  default = ""
}

variable "google_client_side_api_key_secret_name" {
  type    = string
  default = ""
}

variable "google_analytics_key_secret_name" {
  type    = string
  default = ""
}

variable "google_service_account_creds_base64_secret_name" {
  type    = string
  default = ""
}

variable "rollbar_server_side_access_token_secret_name" {
  type    = string
  default = ""
}

variable "rollbar_client_side_access_token_secret_name" {
  type    = string
  default = ""
}

variable "oar_client_key_secret_name" {
  type    = string
  default = ""
}

variable "hubspot_api_key_secret_name" {
  type    = string
  default = ""
}

variable "stripe_secret_key_secret_name" {
  type    = string
  default = ""
}

variable "stripe_webhook_secret_secret_name" {
  type    = string
  default = ""
}

variable "dark_visitors_token_secret_name" {
  type    = string
  default = ""
}

variable "dark_visitors_project_key_secret_name" {
  type    = string
  default = ""
}

variable "dromo_license_key_secret_name" {
  type    = string
  default = ""
}

variable "external_access_cidr_blocks_secret_name" {
  type    = string
  default = ""
}

variable "ip_denylist_secret_name" {
  type    = string
  default = ""
}

variable "ip_whitelist_secret_name" {
  type    = string
  default = ""
}

variable "anonymized_database_name_secret_name" {
  type    = string
  default = ""
}

variable "anonymized_database_username_secret_name" {
  type    = string
  default = ""
}

variable "anonymized_database_password_secret_name" {
  type    = string
  default = ""
}

variable "anonymized_database_kms_key_id_secret_name" {
  type    = string
  default = ""
}

variable "codebuild_github_runner_connection_secret_name" {
  description = "SM secret name for the CodeConnections ARN (plain string). When set, overrides codebuild_github_runner_connection_arn. Test uses oshub/test/codebuild-github-runner-connection."
  type        = string
  default     = ""
}

variable "aws_chatbot_additional_sns_topic_arns_secret_name" {
  type    = string
  default = ""
}

variable "vanta_assumed_role_external_ids_secret_name" {
  type    = string
  default = ""
}

variable "vanta_assumed_role_principals_secret_name" {
  type    = string
  default = ""
}

variable "anonymizer_destination_aws_account_secret_name" {
  type    = string
  default = ""
}

variable "anonymizer_kms_key_admin_users_secret_name" {
  type    = string
  default = ""
}

variable "source_db_name_secret_name" {
  type    = string
  default = ""
}

variable "source_db_user_secret_name" {
  type    = string
  default = ""
}

variable "source_db_password_secret_name" {
  type    = string
  default = ""
}

variable "source_db_port_secret_name" {
  type    = string
  default = ""
}

variable "database_private_link_vpc_endpoint_service_name_secret_name" {
  type    = string
  default = ""
}

variable "email_anonymization_secret_secret_name" {
  type    = string
  default = ""
}

variable "contribot_os_hub_api_token_secret_name" {
  type    = string
  default = ""
}

variable "contribot_monday_api_key_secret_name" {
  type    = string
  default = ""
}

variable "contribot_slack_api_url_secret_name" {
  type    = string
  default = ""
}

variable "contribot_slack_failures_api_url_secret_name" {
  type    = string
  default = ""
}

variable "contribot_google_drive_service_key_secret_name" {
  type    = string
  default = ""
}

# IAM role ARNs (typically in another AWS account, e.g. the
# automated-claims pipeline's Lambda execution role) that may read claim
# attachment objects directly from the files bucket. Granted s3:GetObject
# on the claim_attachments/ prefix only, via the bucket policy
# (storage.tf). Set per environment in uncommitted tfvars; empty by
# default so no cross-account access exists unless explicitly configured.
# To get this value from the AWS console:
# Lambda → auto-claims-moderate-claim → Configuration → Permissions → Execution role.
variable "claim_attachments_reader_role_arns" {
  type    = list(string)
  default = []
}

# The auto-lists-cleaning Step Functions state machine (OSDEV-3724, in
# the automated-single-location-contribution repo's auto-lists stack) that
# the contributor-facing list review (OSDEV-3726) starts after a list is
# parsed, and the stack's results bucket, where the application reads
# results from lists/* and uploads the rows of a list too large for the
# execution input to inbox/*. All three come from the stack's outputs
# (StateMachineArn, ResultsBucketName) and the account it is deployed in.
# Empty by default: the app then has no permission to start it, and the
# feature stays behind its waffle switch. When the stack is in another
# account, its ResultsReaderPrincipal parameter must name this
# environment's app task role as well.
variable "list_cleaning_state_machine_arn" {
  type    = string
  default = ""
}

variable "list_cleaning_results_bucket" {
  type    = string
  default = ""
}

variable "list_cleaning_results_bucket_owner" {
  type    = string
  default = ""
}

variable "list_cleaning_aws_region" {
  type        = string
  description = "Region the state machine and its results bucket are in; the auto-lists stack deploys to us-east-1."
  default     = "us-east-1"
}

# For an environment whose app task role is in a different AWS account
# from the auto-lists stack (staging and production): the stack's caller
# role (its CallerRoleArn output), which the app assumes for its Step
# Functions and S3 calls, since Step Functions cannot grant StartExecution
# across accounts. The stack's ResultsReaderPrincipal parameter must list
# this environment's app task role for the role to trust it. Empty when
# the app and the stack share an account.
variable "list_cleaning_role_arn" {
  type    = string
  default = ""
}

# OSDEV-3913: the claims automation pipeline's review function (the
# auto-claims stack in the automated-claims repo), which the live claim
# check (OSDEV-3804) asks to review a claim as soon as it is submitted.
# The full function ARN, not its name: the function is in another
# account, and a bare name would be looked up in this one. The ARN does
# not pick the region the app calls: the client's region is set
# separately, so the app task also gets CLAIMS_LIVE_REVIEW_REGION, taken
# from this ARN in container_service.tf. One unqualified function only:
# a wildcard would grant every function in that account, and the stack's
# permission does not cover a version or alias. Empty by
# default: the app then calls nothing and has no permission to. The stack
# must also allow this environment's app task role to invoke the function
# (its LiveCheckCallerRoleArn parameter). Set for production only: the
# stack reads production claims whichever environment calls it.
variable "claims_live_review_function" {
  type    = string
  default = ""

  validation {
    condition     = var.claims_live_review_function == "" || can(regex("^arn:aws:lambda:[a-z0-9-]+:[0-9]{12}:function:[A-Za-z0-9_-]+$", var.claims_live_review_function))
    error_message = "claims_live_review_function must be empty or the ARN of one Lambda function, with no wildcard, version or alias."
  }
}

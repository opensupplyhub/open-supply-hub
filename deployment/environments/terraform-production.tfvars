project     = "OpenSupplyHub"
environment = "Production"

aws_region             = "eu-west-1"
aws_availability_zones = ["eu-west-1a", "eu-west-1b"]

r53_private_hosted_zone = "osh.internal"
r53_public_hosted_zone  = "opensupplyhub.org"

# Owns query logging for opensupplyhub.org, which Rba also points at, and for
# openapparel.org, which no environment points at.
route53_query_logging_enabled = true
route53_query_log_extra_zones = ["openapparel.org"]

cloudfront_price_class = "PriceClass_All"

api_facilities_cache_default_ttl           = 120
api_facilities_cache_max_ttl               = 120
api_production_locations_cache_default_ttl = 120
api_production_locations_cache_max_ttl     = 120

bastion_ami           = "ami-03a25ed280b358f5b"
bastion_instance_type = "t3.nano"

rds_allocated_storage      = "256"
rds_engine_version         = "16"
rds_parameter_group_family = "postgres16"
rds_instance_type          = "db.m6in.4xlarge"
rds_database_identifier    = "opensupplyhub-enc-prd"
rds_database_name          = "opensupplyhub"
rds_multi_az               = false
rds_storage_encrypted      = true
# ~80% of capped max_connections for db.m6in.4xlarge (5000)
rds_database_connections_alarm_threshold = "4000"
# ~5% of 64 GiB RAM; ~10% of 256 GB storage
rds_free_memory_threshold_bytes = "3200000000"
rds_free_disk_threshold_bytes   = "25000000000"

app_ecs_desired_count          = "10"
app_ecs_deployment_min_percent = "100"
app_ecs_deployment_max_percent = "400"
app_ecs_grace_period_seconds   = "420"
app_fargate_cpu                = "2048"
app_fargate_memory             = "4096"

app_ecs_max_cpu_threshold         = 85
app_ecs_min_cpu_threshold         = 15
app_ecs_scale_target_max_capacity = 10
app_ecs_scale_target_min_capacity = 5
app_ecs_cooldown_scale_down       = 300
app_ecs_cooldown_scale_up         = 180

cli_fargate_cpu    = "2048"
cli_fargate_memory = "8192"

batch_default_ce_spot_fleet_bid_percentage = 60
batch_ami_id                               = "ami-002e2fef4b94f8fd0"

batch_default_ce_min_vcpus = 0
batch_default_ce_max_vcpus = 128
batch_default_job_memory   = 8192

batch_default_ce_instance_types = ["c5", "m5"]

gunicorn_worker_timeout = "360"
gunicorn_workers        = "5"

ec_memcached_identifier = "opensupplyhub-prd"

rds_final_snapshot_identifier = "opensupplyhub-rds-prd"
topic_dedup_basic_name        = "basic-name"
dedupe_hub_live               = true
similarity_scoring_enabled    = false
similarity_decision_enabled   = false
dedupe_hub_name               = "deduplicate"
dedupe_hub_version            = 1
app_dd_fargate_cpu            = 8192
app_dd_fargate_memory         = 40960
app_dd_ecs_desired_count      = 1
django_log_level              = "DEBUG"

opensearch_instance_type = "m6g.large.search"

app_logstash_fargate_cpu    = 256
app_logstash_fargate_memory = 2048

instance_source = "os_hub"

vpn_ec2_ami = "ami-0940c95b23a1f7cac"

enable_homepage_proxy   = true
craft_cms_origin_domain = "open-supply.production.servd.dev"

is_database_private_link_provider = true

# Owns the shared-account Chatbot Slack channel config for Production/Staging/RBA.
# Sibling SNS ARNs live in SM (aws_chatbot_additional_sns_topic_arns_secret_name).
# Staging/RBA set aws_chatbot_manage_channel_configuration = false.
aws_chatbot_manage_channel_configuration = true

# Owns the account-level AWS Budget for Bedrock spend (account shared
# with Staging/RBA, which leave manage_bedrock_cost_budget at its
# default of false).
manage_bedrock_cost_budget = true

waf_enabled                          = true
waf_rate_limit_enabled               = true
waf_rate_limit_action                = "block"
waf_logging_enabled                  = true
memcached_view_cache_timeout_seconds = 360
stripe_price_id                      = "price_1TPjKeAnUgyIppdhAECREwYL"
hubspot_subscription_id              = "12847627"
dromo_schema_id                      = "6f3e129c-d724-4b80-b2c9-8e54b47e8017"
google_drive_shared_directory_id     = "12ZhHCXHJD25NbfrqGnp5AT39odskr1Si"
aws_key_name                         = "osh-prd"
database_anonymizer_enabled          = true
anonymizer_db_identifier             = "database-anonymizer"
anonymizer_schedule_expression       = "cron(0 1 ? * SAT *)"
enable_legacy_info_site_redirect     = true

rds_master_secret_name                            = "oshub/production/rds-master"
django_secret_key_secret_name                     = "oshub/production/django-secret-key"
cloudfront_auth_token_secret_name                 = "oshub/production/cloudfront-auth-token"
default_from_email_secret_name                    = "oshub/production/default-from-email"
data_from_email_secret_name                       = "oshub/production/data-from-email"
notification_email_to_secret_name                 = "oshub/production/notification-email-to"
claim_from_email_secret_name                      = "oshub/production/claim-from-email"
google_server_side_api_key_secret_name            = "oshub/production/google-server-side-api-key"
google_client_side_api_key_secret_name            = "oshub/production/google-client-side-api-key"
google_analytics_key_secret_name                  = "oshub/production/google-analytics-key"
google_service_account_creds_base64_secret_name   = "oshub/production/google-service-account-creds-base64"
rollbar_server_side_access_token_secret_name      = "oshub/production/rollbar-server-side-access-token"
rollbar_client_side_access_token_secret_name      = "oshub/production/rollbar-client-side-access-token"
oar_client_key_secret_name                        = "oshub/production/oar-client-key"
hubspot_api_key_secret_name                       = "oshub/production/hubspot-api-key"
stripe_secret_key_secret_name                     = "oshub/production/stripe-secret-key"
stripe_webhook_secret_secret_name                 = "oshub/production/stripe-webhook-secret"
dark_visitors_token_secret_name                   = "oshub/production/dark-visitors-token"
dark_visitors_project_key_secret_name             = "oshub/production/dark-visitors-project-key"
dromo_license_key_secret_name                     = "oshub/production/dromo-license-key"
external_access_cidr_blocks_secret_name           = "oshub/production/external-access-cidr-blocks"
ip_denylist_secret_name                           = "oshub/production/ip-denylist"
aws_chatbot_additional_sns_topic_arns_secret_name = "oshub/production/aws-chatbot-additional-sns-topic-arns"
aws_chatbot_slack_config_secret_name              = "oshub/production/aws-chatbot-slack-config"
vanta_assumed_role_external_ids_secret_name       = "oshub/production/vanta-assumed-role-external-ids"
vanta_assumed_role_principals_secret_name         = "oshub/production/vanta-assumed-role-principals"
anonymizer_destination_aws_account_secret_name    = "oshub/production/anonymizer-destination-aws-account"
anonymizer_kms_key_admin_users_secret_name        = "oshub/production/anonymizer-kms-key-admin-users"
contribot_os_hub_api_token_secret_name            = "oshub/production/contribot-os-hub-api-token"
# OSDEV-3545: re-enabled. The 9/18 activation's duplicate cards were
# reconciled on 2026-09-21 (OSDEV-3540), and the board-target decision is
# resolved: AWS keeps posting to the live approval queue alongside legacy
# (mixed cards accepted, not a separate parallel-run board).
#
# NOTE: the DynamoDB __CURSOR__ item -- not contribot_last_list_id below --
# decides where the instance resumes. The cursor is untouched by the pause,
# so applying this alone resumes from where the instance stopped on
# 2026-09-21 and re-cards every list legacy has processed since. Advancing
# __CURSOR__ is a deploy-day step that must happen immediately before the
# apply; see OSDEV-3545.
contribot_schedule_enabled = true
contribot_monday_board_id  = "3514246658"
# OSDEV-3545: fallback only. Read by lists_repository.get_last_list_id() just
# when the DynamoDB __CURSOR__ item is missing or unparseable, so it has no
# effect while the cursor exists. Refreshed from 9684 to the highest list the
# legacy instance had processed at the 2.31 code freeze, so that if the state
# table is ever recreated the instance resumes near where production actually
# is instead of re-carding every still-PENDING list above 9684. Replacing this
# fallback with a loud failure on a missing cursor is deferred to OSDEV-2545.
contribot_last_list_id                         = "9721"
contribot_google_drive_shared_directory_id     = "1eRc0dlAvlo467NfGZI0PoE1TX2J7xTg0"
contribot_monday_api_key_secret_name           = "oshub/production/contribot-monday-api-key"
contribot_slack_api_url_secret_name            = "oshub/production/contribot-slack-api-url"
contribot_slack_failures_api_url_secret_name   = "oshub/production/contribot-slack-failures-api-url"
contribot_google_drive_service_key_secret_name = "oshub/production/contribot-google-drive-service-key"

# OSDEV-3374: automated-claims pipeline Lambda execution role, allowed to
# read claim attachments directly (s3:GetObject on claim_attachments/* only).
claim_attachments_reader_role_arns = ["arn:aws:iam::343975343274:role/auto-claims-ModerateClaimRole-zZNYv0M0at1w"]

# OSDEV-3726 / OSDEV-3872: the auto-lists-cleaning Step Functions state
# machine (the auto-lists stack in the automated-single-location-contribution
# repo) that the contributor-facing list review starts after a list is
# parsed, and the stack's results bucket. The stack is in the tooling
# account, not this one, so the app assumes the stack's caller role for its
# Step Functions and S3 calls; the stack's ResultsReaderPrincipal parameter
# must list this environment's app task role. The feature itself stays
# behind the enable_list_cleaning_feedback switch.
list_cleaning_state_machine_arn    = "arn:aws:states:us-east-1:343975343274:stateMachine:auto-lists-cleaning"
list_cleaning_results_bucket       = "auto-lists-results-343975343274-us-east-1"
list_cleaning_results_bucket_owner = "343975343274"
list_cleaning_role_arn             = "arn:aws:iam::343975343274:role/auto-lists-caller"

# OSDEV-3913: the claims automation pipeline's review function, which the
# live claim check (OSDEV-3804) invokes. Production only: the pipeline
# reads production claims whichever environment calls it. The auto-claims
# stack's LiveCheckCallerRoleArn parameter must name this environment's
# app task role. The feature itself stays behind the claim_live_check
# switch.
claims_live_review_function = "arn:aws:lambda:us-east-1:343975343274:function:auto-claims-moderate-claim"

earth_genome_contributor_id_secret_name = "oshub/production/earth-genome-contributor-id"
earth_index_api_key_secret_name         = "oshub/production/earth-index-api-key"
earth_index_project_id_secret_name      = "oshub/production/earth-index-project-id"

# OSDEV-3747: the pilot's head-office locations. Registration goes live
# unmoderated, so without this a token that can register one OS ID can
# register any of them.
identity_record_allowlist = [
  "US2026289H36XVQ",
  "US20262895VS0NK",
  "AU2026292S56A50",
]

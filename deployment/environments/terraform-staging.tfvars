project                = "OpenSupplyHub"
environment            = "Staging"
aws_region             = "eu-west-1"
aws_availability_zones = ["eu-west-1a", "eu-west-1b"]

r53_private_hosted_zone = "osh.internal"
r53_public_hosted_zone  = "staging.opensupplyhub.org"

# Owns query logging for staging.opensupplyhub.org.
route53_query_logging_enabled = true

cloudfront_price_class = "PriceClass_All"

api_facilities_cache_default_ttl           = 120
api_facilities_cache_max_ttl               = 120
api_production_locations_cache_default_ttl = 120
api_production_locations_cache_max_ttl     = 120

bastion_ami           = "ami-03a25ed280b358f5b"
bastion_instance_type = "t3.nano"

rds_allocated_storage      = "128"
rds_engine_version         = "16"
rds_parameter_group_family = "postgres16"
rds_instance_type          = "db.t3.large"
rds_database_identifier    = "opensupplyhub-enc-stg"
rds_database_name          = "opensupplyhub"
rds_multi_az               = false
rds_storage_encrypted      = true
# ~80% of max_connections for db.t3.large (901)
rds_database_connections_alarm_threshold = "720"
# ~5% of 8 GiB RAM; ~10% of 128 GB storage
rds_free_memory_threshold_bytes = "400000000"
rds_free_disk_threshold_bytes   = "13000000000"

app_ecs_desired_count          = "4"
app_ecs_deployment_min_percent = "100"
app_ecs_deployment_max_percent = "400"
app_fargate_cpu                = "1024"
app_fargate_memory             = "2048"

app_ecs_max_cpu_threshold         = 85
app_ecs_min_cpu_threshold         = 15
app_ecs_scale_target_max_capacity = 4
app_ecs_scale_target_min_capacity = 2
app_ecs_cooldown_scale_down       = 300
app_ecs_cooldown_scale_up         = 180

cli_fargate_cpu    = "1024"
cli_fargate_memory = "8192"

gunicorn_worker_timeout = "240"
gunicorn_workers        = "3"

batch_default_ce_spot_fleet_bid_percentage = 60
batch_ami_id                               = "ami-002e2fef4b94f8fd0"

batch_default_ce_min_vcpus = 0
batch_default_ce_max_vcpus = 128
batch_default_job_memory   = 8192

batch_default_ce_instance_types = ["c5", "m5"]

app_ecs_grace_period_seconds = 300

ec_memcached_identifier = "opensupplyhub-stg"

rds_final_snapshot_identifier = "opensupplyhub-rds-stg"
topic_dedup_basic_name        = "basic-name"
dedupe_hub_live               = true
similarity_scoring_enabled    = false
similarity_decision_enabled   = false
dedupe_hub_name               = "deduplicate"
dedupe_hub_version            = 1
app_dd_fargate_cpu            = "4096"
app_dd_fargate_memory         = "8192"

opensearch_instance_type = "t3.small.search"

app_logstash_fargate_cpu    = 256
app_logstash_fargate_memory = 2048

instance_source = "os_hub"

vpn_ec2_ami = "ami-0940c95b23a1f7cac"

enable_homepage_proxy   = true
craft_cms_origin_domain = "open-supply.staging.servd.dev"

# Shares Chatbot channel config with Production (same Slack channel / shared account).
aws_chatbot_manage_channel_configuration = false

waf_enabled                          = true
waf_rate_limit_enabled               = true
waf_rate_limit_action                = "block"
waf_logging_enabled                  = true
memcached_view_cache_timeout_seconds = 360
stripe_price_id                      = "price_1RdvkaPS96l6wwhPDf12NSxe"
hubspot_subscription_id              = "12847627"
dromo_schema_id                      = "6f3e129c-d724-4b80-b2c9-8e54b47e8017"
google_drive_shared_directory_id     = "18ld9-YuqJZZE1GwBx47nih1lUJDM-3m4"
aws_key_name                         = "osh-stg"

rds_master_secret_name                          = "oshub/staging/rds-master"
django_secret_key_secret_name                   = "oshub/staging/django-secret-key"
cloudfront_auth_token_secret_name               = "oshub/staging/cloudfront-auth-token"
default_from_email_secret_name                  = "oshub/staging/default-from-email"
data_from_email_secret_name                     = "oshub/staging/data-from-email"
notification_email_to_secret_name               = "oshub/staging/notification-email-to"
claim_from_email_secret_name                    = "oshub/staging/claim-from-email"
google_server_side_api_key_secret_name          = "oshub/staging/google-server-side-api-key"
google_client_side_api_key_secret_name          = "oshub/staging/google-client-side-api-key"
google_analytics_key_secret_name                = "oshub/staging/google-analytics-key"
google_service_account_creds_base64_secret_name = "oshub/staging/google-service-account-creds-base64"
rollbar_server_side_access_token_secret_name    = "oshub/staging/rollbar-server-side-access-token"
rollbar_client_side_access_token_secret_name    = "oshub/staging/rollbar-client-side-access-token"
oar_client_key_secret_name                      = "oshub/staging/oar-client-key"
hubspot_api_key_secret_name                     = "oshub/staging/hubspot-api-key"
stripe_secret_key_secret_name                   = "oshub/staging/stripe-secret-key"
stripe_webhook_secret_secret_name               = "oshub/staging/stripe-webhook-secret"
dark_visitors_token_secret_name                 = "oshub/staging/dark-visitors-token"
dark_visitors_project_key_secret_name           = "oshub/staging/dark-visitors-project-key"
dromo_license_key_secret_name                   = "oshub/staging/dromo-license-key"
external_access_cidr_blocks_secret_name         = "oshub/staging/external-access-cidr-blocks"
ip_denylist_secret_name                         = "oshub/staging/ip-denylist"
contribot_os_hub_api_token_secret_name          = "oshub/staging/contribot-os-hub-api-token"
contribot_monday_api_key_secret_name            = "oshub/staging/contribot-monday-api-key"
contribot_slack_api_url_secret_name             = "oshub/staging/contribot-slack-api-url"
contribot_slack_failures_api_url_secret_name    = "oshub/staging/contribot-slack-failures-api-url"
contribot_google_drive_service_key_secret_name  = "oshub/staging/contribot-google-drive-service-key"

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

earth_genome_contributor_id_secret_name = "oshub/staging/earth-genome-contributor-id"
earth_index_api_key_secret_name         = "oshub/staging/earth-index-api-key"
earth_index_project_id_secret_name      = "oshub/staging/earth-index-project-id"

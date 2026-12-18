locals {
  app_image                                     = "${module.ecr_repository_app.repository_url}:${var.image_tag}"
  app_dd_image                                  = "${module.ecr_repository_app_dd.repository_url}:${var.image_tag}"
  app_kafka_image                               = "${module.ecr_repository_kafka.repository_url}:${var.image_tag}"
  app_logstash_image                            = "${module.ecr_repository_logstash.repository_url}:${var.image_tag}"
  batch_job_queue_name                          = "queue${local.short}Default"
  batch_job_def_name                            = "job${local.short}Default"
  batch_partner_data_file_upload_job_queue_name = "queue${local.short}PartnerDataFileUpload"
  batch_partner_data_file_upload_job_def_name   = "job${local.short}PartnerDataFileUpload"
}

#
# Security Group Resources
#
resource "aws_security_group" "alb" {
  vpc_id = module.vpc.id

  tags = {
    Name        = "sgAppLoadBalancer"
    Project     = var.project
    Environment = var.environment
  }
}

resource "aws_security_group" "app" {
  vpc_id = module.vpc.id

  tags = {
    Name        = "sgAppEcsService"
    Project     = var.project
    Environment = var.environment
  }
}

resource "aws_security_group" "batch" {
  vpc_id = module.vpc.id

  tags = {
    Name        = "sgBatchContainerInstance"
    Project     = var.project
    Environment = var.environment
  }
}

resource "aws_security_group" "app_logstash" {
  vpc_id = module.vpc.id

  tags = {
    Name        = "sgAppLogstashService"
    Project     = var.project
    Environment = var.environment
  }
}

#
# ALB Resources
#
resource "aws_lb" "app" {
  name            = "alb${local.short}App"
  security_groups = [aws_security_group.alb.id]
  subnets         = module.vpc.public_subnet_ids

  access_logs {
    bucket  = aws_s3_bucket.logs.id
    prefix  = "ALB"
    enabled = true
  }

  tags = {
    Name        = "alb${local.short}App"
    Project     = var.project
    Environment = var.environment
  }

  # In order to enable access logging, the ELB service account needs S3 access.
  # This is a "hidden" dependency that Terraform cannot automatically infer, so
  # it must be declared explicitly.
  depends_on = [aws_s3_bucket_policy.alb_access_logging]
}

resource "aws_lb_target_group" "app" {
  name = "tg${local.short}App"

  health_check {
    healthy_threshold = "3"
    interval          = "30"
    matcher           = "200"
    protocol          = "HTTP"
    timeout           = "3"
    # App liveness only. See doc/ops/monitoring.md.
    path                = "/health-check/"
    unhealthy_threshold = "2"
  }

  port     = "80"
  protocol = "HTTP"
  vpc_id   = module.vpc.id

  target_type = "ip"

  tags = {
    Name        = "tg${local.short}App"
    Project     = var.project
    Environment = var.environment
  }
}

resource "aws_lb_listener" "app" {
  load_balancer_arn = aws_lb.app.id
  port              = "443"
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-Res-FIPS-2023-04"
  certificate_arn   = module.cert_lb.arn

  default_action {
    type = "fixed-response"
    fixed_response {
      content_type = "text/plain"
      status_code  = 403
      message_body = "Access denied"
    }
  }
}

resource "aws_lb_listener_rule" "cdn_auth" {
  listener_arn = aws_lb_listener.app.id
  priority     = 20

  condition {
    http_header {
      http_header_name = "X-CloudFront-Auth"
      values           = [local.cloudfront_auth_token]
    }
  }

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.id
  }
}

#
# ECS Resources
#
resource "aws_ecs_cluster" "app" {
  name = "ecs${local.short}Cluster"
}

# The region of the claims pipeline's review function, read from its ARN.
# Never empty: Django's own us-east-1 default only applies when the
# variable is missing, not when it is set to "". With no function set
# nothing is called, so the fallback only matters if a function is later
# set on the task by hand.
locals {
  claims_live_review_region = var.claims_live_review_function != "" ? split(":", var.claims_live_review_function)[3] : "us-east-1"
}

data "template_file" "app" {
  template = file("task-definitions/app.json")

  vars = {
    image                                         = local.app_image
    postgres_host                                 = aws_route53_record.database.name
    postgres_port                                 = module.database_enc.port
    postgres_db                                   = var.rds_database_name
    gunicorn_workers                              = var.gunicorn_workers
    gunicorn_worker_timeout                       = var.gunicorn_worker_timeout
    google_analytics_key                          = local.google_analytics_key
    hubspot_api_key_arn                           = local.hubspot_api_key_arn
    hubspot_subscription_id                       = var.hubspot_subscription_id
    rollbar_server_side_access_token_arn          = local.rollbar_server_side_access_token_arn
    rollbar_client_side_access_token              = local.rollbar_client_side_access_token
    stripe_secret_key_arn                         = local.stripe_secret_key_arn
    stripe_webhook_secret_arn                     = local.stripe_webhook_secret_arn
    dark_visitors_project_key_arn                 = local.dark_visitors_project_key_arn
    dark_visitors_token_arn                       = local.dark_visitors_token_arn
    dromo_license_key                             = local.dromo_license_key
    external_domain                               = local.domain_name
    app_port                                      = var.app_port
    aws_region                                    = var.aws_region
    project                                       = var.project
    environment                                   = var.environment
    CORS_ALLOWED_ORIGIN_REGEXES                   = var.CORS_ALLOWED_ORIGIN_REGEXES
    batch_job_queue_name                          = local.batch_job_queue_name
    batch_job_def_name                            = local.batch_job_def_name
    batch_partner_data_file_upload_job_queue_name = local.batch_partner_data_file_upload_job_queue_name
    batch_partner_data_file_upload_job_def_name   = local.batch_partner_data_file_upload_job_def_name
    log_group_name                                = "log${local.short}App"
    cache_host                                    = aws_route53_record.cache.name
    cache_port                                    = var.ec_memcached_port
    aws_storage_bucket_name                       = local.files_bucket_name
    list_cleaning_state_machine_arn               = var.list_cleaning_state_machine_arn
    list_cleaning_results_bucket                  = var.list_cleaning_results_bucket
    list_cleaning_results_bucket_owner            = var.list_cleaning_results_bucket_owner
    list_cleaning_aws_region                      = var.list_cleaning_aws_region
    list_cleaning_role_arn                        = var.list_cleaning_role_arn
    claims_live_review_function                   = var.claims_live_review_function
    claims_live_review_region                     = local.claims_live_review_region
    claim_attachments_signing_role_arn            = aws_iam_role.claim_attachments_signer.arn
    kafka_bootstrap_servers                       = join(",", module.msk_cluster.bootstrap_brokers)
    kafka_topic_basic_name                        = var.topic_dedup_basic_name
    opensearch_host                               = aws_opensearch_domain.opensearch.endpoint
    opensearch_port                               = var.opensearch_port
    opensearch_ssl                                = var.opensearch_ssl
    opensearch_ssl_cert_verification              = var.opensearch_ssl_cert_verification
    instance_source                               = var.instance_source
    claims_automation_account_email               = var.claims_automation_account_email
    stripe_price_id                               = var.stripe_price_id
    dromo_schema_id                               = var.dromo_schema_id
    memcached_view_cache_timeout_seconds          = var.memcached_view_cache_timeout_seconds
    earth_genome_contributor_id                   = local.earth_genome_contributor_id
    rds_master_secret_arn                         = local.rds_master_secret_arn
    django_secret_key_arn                         = local.django_secret_key_arn
    default_from_email_arn                        = local.default_from_email_arn
    data_from_email_arn                           = local.data_from_email_arn
    notification_email_to_arn                     = local.notification_email_to_arn
    claim_from_email_arn                          = local.claim_from_email_arn
    google_server_side_api_key_arn                = local.google_server_side_api_key_arn
    google_client_side_api_key_arn                = local.google_client_side_api_key_arn
    oar_client_key_arn                            = local.oar_client_key_arn
  }
}

resource "aws_ecs_task_definition" "app" {
  family                   = "${local.short}App"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.app_fargate_cpu
  memory                   = var.app_fargate_memory

  task_role_arn      = aws_iam_role.app_task_role.arn
  execution_role_arn = aws_iam_role.ecs_task_execution_role.arn

  container_definitions = data.template_file.app.rendered
}

data "template_file" "app_cli" {
  template = file("task-definitions/app_cli.json")

  vars = {
    image                                         = local.app_image
    postgres_host                                 = aws_route53_record.database.name
    postgres_port                                 = module.database_enc.port
    postgres_db                                   = var.rds_database_name
    google_analytics_key                          = local.google_analytics_key
    hubspot_api_key_arn                           = local.hubspot_api_key_arn
    hubspot_subscription_id                       = var.hubspot_subscription_id
    rollbar_server_side_access_token_arn          = local.rollbar_server_side_access_token_arn
    rollbar_client_side_access_token              = local.rollbar_client_side_access_token
    external_domain                               = local.domain_name
    app_port                                      = var.app_port
    aws_region                                    = var.aws_region
    project                                       = var.project
    environment                                   = var.environment
    batch_job_queue_name                          = local.batch_job_queue_name
    batch_job_def_name                            = local.batch_job_def_name
    batch_partner_data_file_upload_job_queue_name = local.batch_partner_data_file_upload_job_queue_name
    batch_partner_data_file_upload_job_def_name   = local.batch_partner_data_file_upload_job_def_name
    log_group_name                                = "log${local.short}AppCLI"
    cache_host                                    = aws_route53_record.cache.name
    cache_port                                    = var.ec_memcached_port
    aws_storage_bucket_name                       = local.files_bucket_name
    list_cleaning_state_machine_arn               = var.list_cleaning_state_machine_arn
    list_cleaning_results_bucket                  = var.list_cleaning_results_bucket
    list_cleaning_results_bucket_owner            = var.list_cleaning_results_bucket_owner
    list_cleaning_aws_region                      = var.list_cleaning_aws_region
    list_cleaning_role_arn                        = var.list_cleaning_role_arn
    kafka_bootstrap_servers                       = join(",", module.msk_cluster.bootstrap_brokers)
    kafka_topic_basic_name                        = var.topic_dedup_basic_name
    opensearch_host                               = aws_opensearch_domain.opensearch.endpoint
    opensearch_port                               = var.opensearch_port
    opensearch_ssl                                = var.opensearch_ssl
    opensearch_ssl_cert_verification              = var.opensearch_ssl_cert_verification
    instance_source                               = var.instance_source
    claims_automation_account_email               = var.claims_automation_account_email
    earth_genome_contributor_id                   = local.earth_genome_contributor_id
    earth_index_api_url                           = var.earth_index_api_url
    earth_index_api_key                           = local.earth_index_api_key
    earth_index_project_id                        = local.earth_index_project_id
    aws_s3_expected_bucket_owner                  = data.aws_caller_identity.current.account_id
    rds_master_secret_arn                         = local.rds_master_secret_arn
    django_secret_key_arn                         = local.django_secret_key_arn
    default_from_email_arn                        = local.default_from_email_arn
    data_from_email_arn                           = local.data_from_email_arn
    notification_email_to_arn                     = local.notification_email_to_arn
    google_server_side_api_key_arn                = local.google_server_side_api_key_arn
    google_client_side_api_key_arn                = local.google_client_side_api_key_arn
  }
}

resource "aws_ecs_task_definition" "app_cli" {
  family                   = "${local.short}AppCLI"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.cli_fargate_cpu
  memory                   = var.cli_fargate_memory

  task_role_arn      = aws_iam_role.app_task_role.arn
  execution_role_arn = aws_iam_role.ecs_task_execution_role.arn

  container_definitions = data.template_file.app_cli.rendered
}

data "template_file" "app_dd" {
  template = file("task-definitions/app_dd.json")

  vars = {
    image                                = local.app_dd_image
    log_group_name                       = "log${local.short}AppDD"
    aws_region                           = var.aws_region
    postgres_host                        = aws_route53_record.database.name
    postgres_port                        = module.database_enc.port
    postgres_db                          = var.rds_database_name
    env                                  = "staging"
    git_commit                           = "latest"
    consumer_group_id                    = var.consumer_group_id
    consumer_client_id                   = var.consumer_client_id
    bootstrap_servers                    = join(",", module.msk_cluster.bootstrap_brokers)
    topic_dedup_basic_name               = var.topic_dedup_basic_name
    security_protocol                    = var.security_protocol
    dedupe_hub_live                      = var.dedupe_hub_live
    similarity_scoring_enabled           = var.similarity_scoring_enabled
    similarity_decision_enabled          = var.similarity_decision_enabled
    dedupe_hub_name                      = var.dedupe_hub_name
    dedupe_hub_version                   = var.dedupe_hub_version
    instance_source                      = var.instance_source
    claims_automation_account_email      = var.claims_automation_account_email
    rds_master_secret_arn                = local.rds_master_secret_arn
    rollbar_server_side_access_token_arn = local.rollbar_server_side_access_token_arn
  }
}

resource "aws_ecs_task_definition" "app_dd" {
  family                   = "${local.short}AppDD"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.app_dd_fargate_cpu
  memory                   = var.app_dd_fargate_memory

  task_role_arn      = aws_iam_role.app_task_role.arn
  execution_role_arn = aws_iam_role.ecs_task_execution_role.arn

  container_definitions = data.template_file.app_dd.rendered
}

data "template_file" "app_logstash" {
  template = file("task-definitions/app_logstash.json")

  vars = {
    image                                                 = local.app_logstash_image
    log_group_name                                        = "log${local.short}AppLogstash"
    opensearch_auth_type                                  = var.opensearch_auth_type
    aws_region                                            = var.aws_region
    opensearch_ssl                                        = var.opensearch_ssl
    opensearch_ssl_cert_verification                      = var.opensearch_ssl_cert_verification
    opensearch_host                                       = aws_opensearch_domain.opensearch.endpoint
    opensearch_port                                       = var.opensearch_port
    postgres_host                                         = aws_route53_record.database.name
    postgres_port                                         = module.database_enc.port
    postgres_db                                           = var.rds_database_name
    production_locations_pipeline_update_interval_minutes = var.production_locations_pipeline_update_interval_minutes
    moderation_events_pipeline_update_interval_minutes    = var.moderation_events_pipeline_update_interval_minutes
    rds_master_secret_arn                                 = local.rds_master_secret_arn
  }
}

resource "aws_ecs_task_definition" "app_logstash" {
  family                   = "${local.short}AppLogstash"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.app_logstash_fargate_cpu
  memory                   = var.app_logstash_fargate_memory

  task_role_arn      = aws_iam_role.app_task_role.arn
  execution_role_arn = aws_iam_role.ecs_task_execution_role.arn

  container_definitions = data.template_file.app_logstash.rendered

  volume {
    name = "efs-logstash-jdbc-last-run"
    efs_volume_configuration {
      file_system_id     = aws_efs_file_system.efs_app_logstash.id
      root_directory     = "/"
      transit_encryption = "ENABLED"
      authorization_config {
        access_point_id = aws_efs_access_point.efs_app_logstash_user.id
      }
    }
  }
}

resource "aws_ecs_service" "app" {
  name            = "${local.short}App"
  cluster         = aws_ecs_cluster.app.id
  task_definition = aws_ecs_task_definition.app.arn

  desired_count                      = var.app_ecs_desired_count
  deployment_minimum_healthy_percent = var.app_ecs_deployment_min_percent
  deployment_maximum_percent         = var.app_ecs_deployment_max_percent
  health_check_grace_period_seconds  = var.app_ecs_grace_period_seconds

  launch_type = "FARGATE"

  network_configuration {
    security_groups = [aws_security_group.app.id]
    subnets         = module.vpc.private_subnet_ids
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.app.arn
    container_name   = "django"
    container_port   = var.app_port
  }

  service_registries {
    registry_arn = aws_service_discovery_service.app.arn
  }

  depends_on = [aws_lb_listener.app]
}

module "app_autoscaling" {
  source = "./aws-ecs-service-autoscaling"

  name_prefix               = "${local.short}App"
  ecs_cluster_name          = aws_ecs_cluster.app.name
  ecs_service_name          = aws_ecs_service.app.name
  max_cpu_threshold         = var.app_ecs_max_cpu_threshold
  min_cpu_threshold         = var.app_ecs_min_cpu_threshold
  max_cpu_evaluation_period = var.app_ecs_max_cpu_evaluation_period
  min_cpu_evaluation_period = var.app_ecs_min_cpu_evaluation_period
  max_cpu_period            = var.app_ecs_max_cpu_period
  min_cpu_period            = var.app_ecs_min_cpu_period
  scale_target_max_capacity = var.app_ecs_scale_target_max_capacity
  scale_target_min_capacity = var.app_ecs_scale_target_min_capacity
  cooldown_scale_up         = var.app_ecs_cooldown_scale_up
  cooldown_scale_down       = var.app_ecs_cooldown_scale_down
}

resource "aws_ecs_service" "app_dd" {
  name            = "${local.short}AppDD"
  cluster         = aws_ecs_cluster.app.id
  task_definition = aws_ecs_task_definition.app_dd.arn

  desired_count                      = var.app_dd_ecs_desired_count
  deployment_minimum_healthy_percent = var.app_dd_ecs_deployment_min_percent
  deployment_maximum_percent         = var.app_dd_ecs_deployment_max_percent

  launch_type = "FARGATE"

  network_configuration {
    security_groups = [aws_security_group.app.id]
    subnets         = module.vpc.private_subnet_ids
  }
}

locals {
  broker_host_list = split(",", module.msk_cluster.bootstrap_brokers[0])
}

data "template_file" "app_kafka" {
  template = file("task-definitions/app_kafka.json")

  vars = {
    image                  = local.app_kafka_image
    log_group_name         = "log${local.short}AppKafka"
    aws_region             = var.aws_region
    bootstrap_servers      = local.broker_host_list[0]
    topic_dedup_basic_name = var.topic_dedup_basic_name
  }
}

resource "aws_ecs_task_definition" "app_kafka" {
  family                   = "${local.short}AppKafka"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.cli_fargate_cpu
  memory                   = var.cli_fargate_memory

  task_role_arn      = aws_iam_role.app_task_role.arn
  execution_role_arn = aws_iam_role.ecs_task_execution_role.arn

  container_definitions = data.template_file.app_kafka.rendered
}

resource "aws_ecs_service" "app_logstash" {
  name            = "${local.short}AppLogstash"
  cluster         = aws_ecs_cluster.app.id
  task_definition = aws_ecs_task_definition.app_logstash.arn

  desired_count                      = var.app_logstash_ecs_desired_count
  deployment_minimum_healthy_percent = var.app_logstash_ecs_deployment_min_percent
  deployment_maximum_percent         = var.app_logstash_ecs_deployment_max_percent

  launch_type = "FARGATE"

  network_configuration {
    security_groups = [aws_security_group.app_logstash.id]
    subnets         = module.vpc.private_subnet_ids
  }
}

#
# CloudWatch Resources
#
resource "aws_cloudwatch_log_group" "app" {
  name              = "log${local.short}App"
  retention_in_days = 365
}

resource "aws_cloudwatch_log_group" "cli" {
  name              = "log${local.short}AppCLI"
  retention_in_days = 365
}

resource "aws_cloudwatch_log_group" "dd" {
  name              = "log${local.short}AppDD"
  retention_in_days = 365
}

resource "aws_cloudwatch_log_group" "kafka" {
  name              = "log${local.short}AppKafka"
  retention_in_days = 365
}

resource "aws_cloudwatch_log_group" "app_logstash" {
  name              = "log${local.short}AppLogstash"
  retention_in_days = 365
}

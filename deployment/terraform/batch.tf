resource "aws_batch_compute_environment" "default" {
  depends_on = [aws_iam_role_policy_attachment.batch_policy]

  compute_environment_name_prefix = "batch${local.short}DefaultComputeEnvironment"
  type                            = "MANAGED"
  state                           = "ENABLED"
  service_role                    = aws_iam_role.container_instance_batch.arn

  lifecycle {
    create_before_destroy = true
  }

  compute_resources {
    type           = "SPOT"
    bid_percentage = var.batch_default_ce_spot_fleet_bid_percentage
    ec2_key_pair   = var.aws_key_name
    image_id       = var.batch_ami_id

    min_vcpus     = var.batch_default_ce_min_vcpus
    desired_vcpus = var.batch_default_ce_desired_vcpus
    max_vcpus     = var.batch_default_ce_max_vcpus

    spot_iam_fleet_role = aws_iam_role.container_instance_spot_fleet.arn
    instance_role       = aws_iam_instance_profile.container_instance.arn

    instance_type = var.batch_default_ce_instance_types

    security_group_ids = [
      aws_security_group.batch.id,
    ]

    subnets = module.vpc.private_subnet_ids

    tags = {
      Name               = "BatchWorker"
      ComputeEnvironment = "Default"
      Project            = var.project
      Environment        = var.environment
    }
  }
}

resource "aws_batch_job_queue" "default" {
  name                 = "queue${local.short}Default"
  priority             = 1
  state                = "ENABLED"
  compute_environments = [aws_batch_compute_environment.default.arn]
}

data "template_file" "default_job_definition" {
  template = file("job-definitions/default.json")

  vars = {
    image_url                            = "${module.ecr_repository_batch.repository_url}:${var.image_tag}"
    vcpus                                = var.batch_default_job_vcpus
    memory                               = var.batch_default_job_memory
    postgres_host                        = aws_route53_record.database.name
    postgres_port                        = module.database_enc.port
    postgres_db                          = var.rds_database_name
    environment                          = var.environment
    external_domain                      = local.domain_name
    hubspot_api_key_arn                  = local.hubspot_api_key_arn
    hubspot_subscription_id              = var.hubspot_subscription_id
    aws_region                           = var.aws_region
    batch_job_queue_name                 = "queue${local.short}Default"
    batch_job_def_name                   = "job${local.short}Default"
    log_group_name                       = "log${local.short}Batch"
    cache_host                           = aws_route53_record.cache.name
    cache_port                           = var.ec_memcached_port
    aws_storage_bucket_name              = local.files_bucket_name
    list_cleaning_state_machine_arn      = var.list_cleaning_state_machine_arn
    list_cleaning_results_bucket         = var.list_cleaning_results_bucket
    list_cleaning_results_bucket_owner   = var.list_cleaning_results_bucket_owner
    list_cleaning_aws_region             = var.list_cleaning_aws_region
    list_cleaning_role_arn               = var.list_cleaning_role_arn
    kafka_bootstrap_servers              = join(",", module.msk_cluster.bootstrap_brokers)
    kafka_topic_basic_name               = var.topic_dedup_basic_name
    opensearch_host                      = aws_opensearch_domain.opensearch.endpoint
    opensearch_port                      = var.opensearch_port
    opensearch_ssl                       = var.opensearch_ssl
    opensearch_ssl_cert_verification     = var.opensearch_ssl_cert_verification
    instance_source                      = var.instance_source
    claims_automation_account_email      = var.claims_automation_account_email
    ecs_execution_role_arn               = aws_iam_role.ecs_task_execution_role.arn
    rds_master_secret_arn                = local.rds_master_secret_arn
    django_secret_key_arn                = local.django_secret_key_arn
    google_server_side_api_key_arn       = local.google_server_side_api_key_arn
    rollbar_server_side_access_token_arn = local.rollbar_server_side_access_token_arn
    oar_client_key_arn                   = local.oar_client_key_arn
    data_from_email_arn                  = local.data_from_email_arn
  }
}

resource "aws_batch_job_definition" "default" {
  name           = "job${local.short}Default"
  type           = "container"
  propagate_tags = true

  container_properties = data.template_file.default_job_definition.rendered

  retry_strategy {
    attempts = 3
  }
}

resource "aws_batch_compute_environment" "notifications" {
  depends_on = [aws_iam_role_policy_attachment.batch_policy]

  compute_environment_name_prefix = "batch${local.short}NotificationsComputeEnvironment"
  type                            = "MANAGED"
  state                           = "ENABLED"
  service_role                    = aws_iam_role.container_instance_batch.arn

  lifecycle {
    create_before_destroy = true
  }

  compute_resources {
    type                = "SPOT"
    allocation_strategy = "SPOT_CAPACITY_OPTIMIZED"
    bid_percentage      = var.batch_notifications_ce_spot_fleet_bid_percentage
    ec2_key_pair        = var.aws_key_name
    image_id            = var.batch_ami_id

    min_vcpus     = var.batch_notifications_ce_min_vcpus
    desired_vcpus = var.batch_notifications_ce_desired_vcpus
    max_vcpus     = var.batch_notifications_ce_max_vcpus

    spot_iam_fleet_role = aws_iam_role.container_instance_spot_fleet.arn
    instance_role       = aws_iam_instance_profile.container_instance.arn

    instance_type = var.batch_notifications_ce_instance_types

    security_group_ids = [
      aws_security_group.batch.id,
    ]

    subnets = module.vpc.private_subnet_ids

    tags = {
      Name               = "BatchWorker"
      ComputeEnvironment = "Notifications"
      Project            = var.project
      Environment        = var.environment
    }
  }
}

resource "aws_batch_job_queue" "notifications" {
  name                 = "queue${local.short}Notifications"
  priority             = 1
  state                = "ENABLED"
  compute_environments = [aws_batch_compute_environment.notifications.arn]
}

data "template_file" "notifications_job_definition" {
  template = file("job-definitions/notifications.json")

  vars = {
    image_url                            = "${module.ecr_repository_batch.repository_url}:${var.image_tag}"
    postgres_host                        = aws_route53_record.database.name
    postgres_port                        = module.database_enc.port
    postgres_db                          = var.rds_database_name
    environment                          = var.environment
    external_domain                      = local.domain_name
    hubspot_api_key_arn                  = local.hubspot_api_key_arn
    hubspot_subscription_id              = var.hubspot_subscription_id
    aws_region                           = var.aws_region
    batch_job_queue_name                 = "queue${local.short}Notifications"
    batch_job_def_name                   = "job${local.short}Notifications"
    log_group_name                       = "log${local.short}Batch"
    cache_host                           = aws_route53_record.cache.name
    cache_port                           = var.ec_memcached_port
    aws_storage_bucket_name              = local.files_bucket_name
    kafka_bootstrap_servers              = join(",", module.msk_cluster.bootstrap_brokers)
    kafka_topic_basic_name               = var.topic_dedup_basic_name
    opensearch_host                      = aws_opensearch_domain.opensearch.endpoint
    opensearch_port                      = var.opensearch_port
    opensearch_ssl                       = var.opensearch_ssl
    opensearch_ssl_cert_verification     = var.opensearch_ssl_cert_verification
    instance_source                      = var.instance_source
    claims_automation_account_email      = var.claims_automation_account_email
    ecs_execution_role_arn               = aws_iam_role.ecs_task_execution_role.arn
    rds_master_secret_arn                = local.rds_master_secret_arn
    django_secret_key_arn                = local.django_secret_key_arn
    google_server_side_api_key_arn       = local.google_server_side_api_key_arn
    rollbar_server_side_access_token_arn = local.rollbar_server_side_access_token_arn
    oar_client_key_arn                   = local.oar_client_key_arn
    data_from_email_arn                  = local.data_from_email_arn
  }
}

resource "aws_batch_job_definition" "notifications" {
  name           = "job${local.short}Notifications"
  type           = "container"
  propagate_tags = true

  container_properties = data.template_file.notifications_job_definition.rendered

  retry_strategy {
    attempts = 3
  }
}

resource "aws_batch_compute_environment" "export_csv" {
  depends_on = [aws_iam_role_policy_attachment.batch_policy]

  compute_environment_name_prefix = "batch${local.short}ExportCsvComputeEnvironment"
  type                            = "MANAGED"
  state                           = "ENABLED"
  service_role                    = aws_iam_role.container_instance_batch.arn

  lifecycle {
    create_before_destroy = true
  }

  compute_resources {
    type                = "SPOT"
    allocation_strategy = "SPOT_CAPACITY_OPTIMIZED"
    bid_percentage      = var.batch_export_csv_ce_spot_fleet_bid_percentage
    ec2_key_pair        = var.aws_key_name
    image_id            = var.batch_ami_id

    min_vcpus     = var.batch_export_csv_ce_min_vcpus
    desired_vcpus = var.batch_export_csv_ce_desired_vcpus
    max_vcpus     = var.batch_export_csv_ce_max_vcpus

    spot_iam_fleet_role = aws_iam_role.container_instance_spot_fleet.arn
    instance_role       = aws_iam_instance_profile.container_instance.arn

    instance_type = var.batch_export_csv_ce_instance_types

    security_group_ids = [
      aws_security_group.batch.id,
    ]

    subnets = module.vpc.private_subnet_ids

    tags = {
      Name               = "BatchWorker"
      ComputeEnvironment = "ExportCsv"
      Project            = var.project
      Environment        = var.environment
    }
  }
}

resource "aws_batch_job_queue" "export_csv" {
  name                 = "queue${local.short}ExportCsv"
  priority             = 1
  state                = "ENABLED"
  compute_environments = [aws_batch_compute_environment.export_csv.arn]
}

data "template_file" "export_csv_job_definition" {
  template = file("job-definitions/export_csv.json")

  vars = {
    image_url                               = "${module.ecr_repository_batch.repository_url}:${var.image_tag}"
    aws_region                              = var.aws_region
    aws_storage_bucket_name                 = local.files_bucket_name
    postgres_host                           = aws_route53_record.database.name
    postgres_port                           = module.database_enc.port
    postgres_db                             = var.rds_database_name
    environment                             = var.environment
    external_domain                         = local.domain_name
    batch_job_queue_name                    = "queue${local.short}ExportCsv"
    batch_job_def_name                      = "job${local.short}ExportCsv"
    log_group_name                          = "log${local.short}Batch"
    google_drive_shared_directory_id        = var.google_drive_shared_directory_id
    instance_source                         = var.instance_source
    claims_automation_account_email         = var.claims_automation_account_email
    ecs_execution_role_arn                  = aws_iam_role.ecs_task_execution_role.arn
    rds_master_secret_arn                   = local.rds_master_secret_arn
    django_secret_key_arn                   = local.django_secret_key_arn
    google_server_side_api_key_arn          = local.google_server_side_api_key_arn
    oar_client_key_arn                      = local.oar_client_key_arn
    google_service_account_creds_base64_arn = local.google_service_account_creds_base64_arn
  }
}

resource "aws_batch_job_definition" "export_csv" {
  name           = "job${local.short}ExportCsv"
  type           = "container"
  propagate_tags = true

  container_properties = data.template_file.export_csv_job_definition.rendered

  retry_strategy {
    attempts = 2
  }
}

resource "aws_cloudwatch_event_rule" "export_csv_schedule" {
  name                = "rule${local.short}ExportCsvSchedule"
  description         = "Runs the export_csv job on a schedule"
  schedule_expression = var.export_csv_schedule_expression
  is_enabled          = var.export_csv_enabled
}

resource "aws_cloudwatch_event_target" "export_csv" {
  rule     = aws_cloudwatch_event_rule.export_csv_schedule.name
  arn      = aws_batch_job_queue.export_csv.arn
  role_arn = aws_iam_role.cloudwatch_events_batch_role.arn

  batch_target {
    job_definition = aws_batch_job_definition.export_csv.arn
    job_name       = "job${local.short}ExportCsv"
  }
}

resource "aws_iam_role" "cloudwatch_events_batch_role" {
  name = "evb${local.short}CloudWatchEventsBatchRole"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "events.amazonaws.com"
        }
      },
    ]
  })
}

data "aws_iam_policy_document" "cloudwatch_events_batch_assume_role" {
  statement {
    effect = "Allow"
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
    actions = ["sts:AssumeRole"]
  }
}

resource "aws_iam_role_policy" "cloudwatch_events_batch_role_policy" {
  name   = "evb${local.short}CloudWatchEventsBatchRolePolicy"
  role   = aws_iam_role.cloudwatch_events_batch_role.id
  policy = data.aws_iam_policy_document.cloudwatch_events_batch_policy.json
}

data "aws_iam_policy_document" "cloudwatch_events_batch_policy" {
  statement {
    effect = "Allow"
    actions = [
      "batch:SubmitJob",
      "batch:DescribeJobDefinitions",
      "batch:DescribeJobQueues",
      "batch:DescribeJobs",
    ]
    resources = compact([
      aws_batch_job_definition.export_csv.arn,
      aws_batch_job_queue.export_csv.arn,
      var.environment == "Rba" ? aws_batch_job_definition.db_sync[0].arn : "",
      var.environment == "Rba" ? aws_batch_job_queue.db_sync[0].arn : "",
    ])
  }
}

resource "aws_cloudwatch_log_group" "batch" {
  name              = "log${local.short}Batch"
  retention_in_days = 365
}

resource "aws_batch_compute_environment" "partner_data_file_upload" {
  depends_on = [aws_iam_role_policy_attachment.batch_policy]

  compute_environment_name_prefix = "batch${local.short}PartnerDataFileUploadComputeEnvironment"
  type                            = "MANAGED"
  state                           = "ENABLED"
  service_role                    = aws_iam_role.container_instance_batch.arn

  lifecycle {
    create_before_destroy = true
  }

  compute_resources {
    type                = "SPOT"
    allocation_strategy = "SPOT_CAPACITY_OPTIMIZED"
    bid_percentage      = var.batch_partner_data_file_upload_ce_spot_fleet_bid_percentage
    ec2_key_pair        = var.aws_key_name
    image_id            = var.batch_ami_id

    min_vcpus     = var.batch_partner_data_file_upload_ce_min_vcpus
    desired_vcpus = var.batch_partner_data_file_upload_ce_desired_vcpus
    max_vcpus     = var.batch_partner_data_file_upload_ce_max_vcpus

    spot_iam_fleet_role = aws_iam_role.container_instance_spot_fleet.arn
    instance_role       = aws_iam_instance_profile.container_instance.arn

    instance_type = var.batch_partner_data_file_upload_ce_instance_types

    security_group_ids = [
      aws_security_group.batch.id,
    ]

    subnets = module.vpc.private_subnet_ids

    tags = {
      Name               = "BatchWorker"
      ComputeEnvironment = "PartnerDataFileUpload"
      Project            = var.project
      Environment        = var.environment
    }
  }
}

resource "aws_batch_job_queue" "partner_data_file_upload" {
  name                 = "queue${local.short}PartnerDataFileUpload"
  priority             = 1
  state                = "ENABLED"
  compute_environments = [aws_batch_compute_environment.partner_data_file_upload.arn]
}

data "template_file" "partner_data_file_upload_job_definition" {
  template = file("job-definitions/partner_data_file_upload.json")

  vars = {
    image_url                               = "${module.ecr_repository_batch.repository_url}:${var.image_tag}"
    aws_region                              = var.aws_region
    aws_storage_bucket_name                 = local.files_bucket_name
    postgres_host                           = aws_route53_record.database.name
    postgres_port                           = module.database_enc.port
    postgres_db                             = var.rds_database_name
    environment                             = var.environment
    external_domain                         = local.domain_name
    log_group_name                          = "log${local.short}Batch"
    ecs_execution_role_arn                  = aws_iam_role.ecs_task_execution_role.arn
    rds_master_secret_arn                   = local.rds_master_secret_arn
    django_secret_key_arn                   = local.django_secret_key_arn
    google_server_side_api_key_arn          = local.google_server_side_api_key_arn
    oar_client_key_arn                      = local.oar_client_key_arn
    google_service_account_creds_base64_arn = local.google_service_account_creds_base64_arn
  }
}

resource "aws_batch_job_definition" "partner_data_file_upload" {
  name           = "job${local.short}PartnerDataFileUpload"
  type           = "container"
  propagate_tags = true

  platform_capabilities = ["EC2"]

  container_properties = data.template_file.partner_data_file_upload_job_definition.rendered

  retry_strategy {
    attempts = 2
  }
}

# AWS Batch for Database Sync

resource "aws_batch_compute_environment" "db_sync" {
  count = var.environment == "Rba" ? 1 : 0

  depends_on = [aws_iam_role_policy_attachment.batch_policy]

  compute_environment_name_prefix = "batch${local.short}DbSyncComputeEnvironment"
  type                            = "MANAGED"
  state                           = "ENABLED"
  service_role                    = aws_iam_role.container_instance_batch.arn

  lifecycle {
    create_before_destroy = true
  }

  compute_resources {
    type                = "SPOT"
    allocation_strategy = "SPOT_CAPACITY_OPTIMIZED"
    bid_percentage      = var.batch_default_ce_spot_fleet_bid_percentage
    ec2_key_pair        = var.aws_key_name
    image_id            = var.batch_ami_id

    min_vcpus     = 0
    desired_vcpus = 0
    max_vcpus     = 8

    spot_iam_fleet_role = aws_iam_role.container_instance_spot_fleet.arn
    instance_role       = aws_iam_instance_profile.container_instance.arn

    instance_type = var.batch_default_ce_instance_types

    security_group_ids = [
      aws_security_group.batch.id,
    ]

    subnets = module.vpc.private_subnet_ids

    tags = {
      Name               = "BatchWorker"
      ComputeEnvironment = "DbSync"
      Project            = var.project
      Environment        = var.environment
    }
  }
}

resource "aws_batch_job_queue" "db_sync" {
  count = var.environment == "Rba" ? 1 : 0

  name                 = "queue${local.short}DbSync"
  priority             = 1
  state                = "ENABLED"
  compute_environments = [aws_batch_compute_environment.db_sync[0].arn]
}

data "template_file" "db_sync_job_definition" {
  count = var.environment == "Rba" ? 1 : 0

  template = file("job-definitions/db_sync.json")

  vars = {
    image_url                       = "${module.ecr_repository_batch.repository_url}:${var.image_tag}"
    postgres_host                   = aws_route53_record.database.name
    postgres_port                   = module.database_enc.port
    postgres_db                     = var.rds_database_name
    environment                     = var.environment
    external_domain                 = local.domain_name
    batch_job_queue_name            = "queue${local.short}DbSync"
    batch_job_def_name              = "job${local.short}DbSync"
    log_group_name                  = "log${local.short}Batch"
    instance_source                 = var.instance_source
    claims_automation_account_email = var.claims_automation_account_email
    earth_genome_contributor_id     = local.earth_genome_contributor_id
    aws_region                      = var.aws_region
    aws_storage_bucket_name         = local.files_bucket_name
    efs_file_system_id              = aws_efs_file_system.efs_db_sync[0].id
    efs_access_point_id             = aws_efs_access_point.efs_db_sync_user[0].id
    source_db_host                  = module.database_private_link_consumer[0].vpc_endpoint_dns_name
    source_db_port                  = local.source_db_port
    source_db_name                  = local.source_db_name
    source_db_user                  = local.source_db_user
    source_db_password              = local.source_db_password
    chunk_size                      = var.db_sync_chunk_size
    ecs_execution_role_arn          = aws_iam_role.ecs_task_execution_role.arn
    rds_master_secret_arn           = local.rds_master_secret_arn
    django_secret_key_arn           = local.django_secret_key_arn
    google_server_side_api_key_arn  = local.google_server_side_api_key_arn
    oar_client_key_arn              = local.oar_client_key_arn
    email_anonymization_secret_arn  = local.email_anonymization_secret_arn
  }
}

resource "aws_batch_job_definition" "db_sync" {
  count = var.environment == "Rba" ? 1 : 0

  name           = "job${local.short}DbSync"
  type           = "container"
  propagate_tags = true

  platform_capabilities = ["EC2"]

  container_properties = data.template_file.db_sync_job_definition[0].rendered

  retry_strategy {
    attempts = var.db_sync_max_retries
  }
}

resource "aws_cloudwatch_event_rule" "db_sync_schedule" {
  count               = var.environment == "Rba" ? 1 : 0
  name                = "rule${local.short}DbSyncSchedule"
  description         = "Runs the database sync job on a schedule"
  schedule_expression = var.db_sync_schedule_expression
  is_enabled          = var.db_sync_enabled
}

resource "aws_cloudwatch_event_target" "db_sync" {
  count    = var.environment == "Rba" ? 1 : 0
  rule     = aws_cloudwatch_event_rule.db_sync_schedule[0].name
  arn      = aws_batch_job_queue.db_sync[0].arn
  role_arn = aws_iam_role.cloudwatch_events_batch_role.arn

  batch_target {
    job_definition = aws_batch_job_definition.db_sync[0].arn
    job_name       = "job${local.short}DbSync"
  }
}

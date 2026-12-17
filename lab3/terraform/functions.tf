# Storage for the function app: the host's own state (AzureWebJobsStorage,
# trigger checkpoints, locks) and the container with the deployed code package.
resource "azurerm_storage_account" "functions" {
  name                            = "st${var.project}func${local.suffix}"
  resource_group_name             = azurerm_resource_group.main.name
  location                        = azurerm_resource_group.main.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  tags                            = var.tags
}

resource "azurerm_storage_container" "package" {
  name                  = "app-package"
  storage_account_id    = azurerm_storage_account.functions.id
  container_access_type = "private"
}

# Flex Consumption: pay per execution and GB-second, scales to zero,
# free monthly grant (100 000 GB-s and 250 000 executions).
resource "azurerm_service_plan" "functions" {
  name                = "asp-${var.project}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  os_type             = "Linux"
  sku_name            = "FC1"
  tags                = var.tags
}

resource "random_password" "api_key" {
  length  = 40
  special = false
}

resource "azurerm_function_app_flex_consumption" "main" {
  name                = "func-${var.project}-${local.suffix}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  service_plan_id     = azurerm_service_plan.functions.id

  runtime_name    = "python"
  runtime_version = "3.13"

  storage_container_type      = "blobContainer"
  storage_container_endpoint  = "${azurerm_storage_account.functions.primary_blob_endpoint}${azurerm_storage_container.package.name}"
  storage_authentication_type = "StorageAccountConnectionString"
  storage_access_key          = azurerm_storage_account.functions.primary_access_key

  # Smallest instance size. The instance cap bounds both the bill and the
  # number of database connections: instances * DB_POOL_MAX (see docs/DATA.md).
  instance_memory_in_mb  = 512
  maximum_instance_count = var.function_max_instances
  # Python defaults to 1 concurrent HTTP request per instance; the ingest only
  # validates and enqueues, so one instance can take many requests at once.
  http_concurrency = 16

  # Outbound VNet integration: the only way to reach the private database.
  virtual_network_subnet_id = azurerm_subnet.functions.id

  https_only                                     = true
  webdeploy_publish_basic_authentication_enabled = false

  identity {
    type = "SystemAssigned"
  }

  site_config {
    application_insights_connection_string = azurerm_application_insights.main.connection_string
    minimum_tls_version                    = "1.2"
  }

  app_settings = {
    SERVICEBUS_QUEUE = azurerm_servicebus_queue.telemetry.name
    # Identity-based connection: namespace only, no key. The function's managed
    # identity has the Sender and Receiver roles on the queue.
    ServiceBusConnection__fullyQualifiedNamespace = "${azurerm_servicebus_namespace.main.name}.servicebus.windows.net"
    INGEST_API_KEY                                = random_password.api_key.result
    DATABASE_URL                                  = local.database_url
    DB_POOL_MAX                                   = tostring(var.db_pool_max)
  }

  tags = var.tags

  lifecycle {
    # Changed by every code deployment, not by Terraform.
    ignore_changes = [tags["hidden-link: /app-insights-resource-id"]]
  }
}

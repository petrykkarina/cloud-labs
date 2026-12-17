# Basic tier: queues only (no topics), pay per operation (~$0.05 per million).
# Enough for one queue; Standard would add a fixed monthly base fee.
resource "azurerm_servicebus_namespace" "main" {
  name                = "sb-${var.project}-${local.suffix}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = "Basic"
  minimum_tls_version = "1.2"

  # No SAS keys at all: the function app authenticates with its managed identity.
  local_auth_enabled = false

  tags = var.tags
}

resource "azurerm_servicebus_queue" "telemetry" {
  name         = var.queue_name
  namespace_id = azurerm_servicebus_namespace.main.id

  # A message the processor failed on 3 times goes to the dead-letter
  # sub-queue (telemetry/$DeadLetterQueue) instead of being retried forever.
  max_delivery_count = 3

  # How long a received message is hidden from other consumers while the
  # function works on it (the Service Bus "visibility timeout"). The trigger
  # renews the lock while the function runs (maxAutoLockRenewalDuration).
  lock_duration = "PT30S"

  # Unprocessed telemetry older than a day is useless.
  default_message_ttl   = "P1D"
  max_size_in_megabytes = 1024
}

# Least privilege on the queue only: send (ingest) and receive (processor).
resource "azurerm_role_assignment" "func_sb_sender" {
  scope                = azurerm_servicebus_queue.telemetry.id
  role_definition_name = "Azure Service Bus Data Sender"
  principal_id         = azurerm_function_app_flex_consumption.main.identity[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "func_sb_receiver" {
  scope                = azurerm_servicebus_queue.telemetry.id
  role_definition_name = "Azure Service Bus Data Receiver"
  principal_id         = azurerm_function_app_flex_consumption.main.identity[0].principal_id
  principal_type       = "ServicePrincipal"
}

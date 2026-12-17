# Logs of the functions. Free allowance: 5 GB/month of ingestion, 31 days
# retention. The daily cap keeps a forgotten emulator from running up a bill:
# 0.15 GB/day * 31 = 4.65 GB/month, inside the free allowance.
resource "azurerm_log_analytics_workspace" "main" {
  name                = "log-${var.project}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 0.15
  tags                = var.tags
}

# Telemetry volume is reduced by adaptive sampling in functions/host.json
# (max 5 items/s per instance, exceptions never sampled). Live Metrics is not
# sampled, so every processed message is still visible live during the demo.
resource "azurerm_application_insights" "main" {
  name                 = "appi-${var.project}"
  resource_group_name  = azurerm_resource_group.main.name
  location             = azurerm_resource_group.main.location
  workspace_id         = azurerm_log_analytics_workspace.main.id
  application_type     = "other"
  daily_data_cap_in_gb = 0.15
  retention_in_days    = 30
  tags                 = var.tags
}

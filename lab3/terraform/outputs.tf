output "resource_group" {
  value = azurerm_resource_group.main.name
}

output "function_app_name" {
  value = azurerm_function_app_flex_consumption.main.name
}

output "ingest_url" {
  description = "Public ingest endpoint (POST, header x-api-key)."
  value       = "https://${azurerm_function_app_flex_consumption.main.default_hostname}/telemetry"
}

output "history_url_example" {
  value = "https://${azurerm_function_app_flex_consumption.main.default_hostname}/sensors/temp-lviv-01/history?limit=10"
}

output "stats_url" {
  value = "https://${azurerm_function_app_flex_consumption.main.default_hostname}/stats"
}

output "ingest_api_key" {
  value     = random_password.api_key.result
  sensitive = true
}

output "servicebus_namespace" {
  value = azurerm_servicebus_namespace.main.name
}

output "postgres_fqdn" {
  value = azurerm_postgresql_flexible_server.main.fqdn
}

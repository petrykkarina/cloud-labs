# GitHub Actions deploys the function code with the same OIDC identity as in
# Lab 2 (terraform/bootstrap). Its only role here is on this function app.
data "azurerm_user_assigned_identity" "github" {
  name                = var.github_identity_name
  resource_group_name = var.github_identity_resource_group
}

resource "azurerm_role_assignment" "github_function_deploy" {
  scope                = azurerm_function_app_flex_consumption.main.id
  role_definition_name = "Website Contributor"
  principal_id         = data.azurerm_user_assigned_identity.github.principal_id
  principal_type       = "ServicePrincipal"
}

# One VNet, two subnets:
#   snet-func     - outbound VNet integration of the Flex Consumption function app
#   snet-postgres - PostgreSQL Flexible Server only, no public endpoint
# The functions reach the database by its private IP; nothing else can.
resource "azurerm_virtual_network" "main" {
  name                = "vnet-${var.project}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  address_space       = ["10.30.0.0/16"]
  tags                = var.tags
}

resource "azurerm_subnet" "functions" {
  name                 = "snet-func"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.30.1.0/24"]

  # Flex Consumption runs on the Container Apps platform, hence this delegation.
  delegation {
    name = "flex"
    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }

  # With VNet integration ALL outbound traffic of the functions goes through
  # this subnet, including Service Bus, Storage and Application Insights on
  # their public endpoints. New subnets are private by default, so outbound
  # Internet access is enabled explicitly (free, unlike a NAT gateway).
  default_outbound_access_enabled = true
}

resource "azurerm_subnet" "postgres" {
  name                 = "snet-postgres"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.30.2.0/24"]

  delegation {
    name = "postgres"
    service_delegation {
      name    = "Microsoft.DBforPostgreSQL/flexibleServers"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

# Firewall of the database subnet: PostgreSQL port only from the functions subnet.
resource "azurerm_network_security_group" "postgres" {
  name                = "nsg-${var.project}-postgres"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  tags                = var.tags

  security_rule {
    name                       = "allow-postgres-from-functions"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_address_prefixes    = azurerm_subnet.functions.address_prefixes
    source_port_range          = "*"
    destination_address_prefix = azurerm_subnet.postgres.address_prefixes[0]
    destination_port_range     = "5432"
  }

  # Overrides the default AllowVnetInBound (65000): nothing else in the VNet
  # can reach the database.
  security_rule {
    name                       = "deny-all-other-inbound"
    priority                   = 4096
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_address_prefix      = "*"
    source_port_range          = "*"
    destination_address_prefix = "*"
    destination_port_range     = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "postgres" {
  subnet_id                 = azurerm_subnet.postgres.id
  network_security_group_id = azurerm_network_security_group.postgres.id
}

terraform {
  required_version = ">= 1.9"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.14"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
  }

  # Same state storage as Lab 1-2 (created by terraform/bootstrap), separate key:
  # Lab 3 can be applied and destroyed without touching the Lab 1-2 state.
  backend "azurerm" {
    resource_group_name  = "rg-blog-bootstrap"
    storage_account_name = "stblogtfstatet8de0b"
    container_name       = "tfstate"
    key                  = "lab3.tfstate"
  }
}

provider "azurerm" {
  subscription_id = var.subscription_id

  # Resource providers are registered by terraform/bootstrap.
  resource_provider_registrations = "none"

  features {}
}

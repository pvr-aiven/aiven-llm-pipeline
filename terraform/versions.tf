terraform {
  required_version = ">= 1.5"
  required_providers {
    aiven = {
      source  = "aiven/aiven"
      version = "~> 4.68"
    }
  }
}

# The token is read from the AIVEN_TOKEN environment variable. Do not put it in a file.
provider "aiven" {}

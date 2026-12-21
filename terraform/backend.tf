terraform {
  backend "remote" {
    organization = "davideco89-data-engineering"

    workspaces {
      prefix = "cicd-data-pipelines-"
    }
  }
}

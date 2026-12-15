# CI diagnostic data source: prints environment context to help debug
# intermittent provider-auth flakes in CI runs.
data "external" "ci_diagnostics" {
  program = ["bash", "ci_diag.sh"]
}

output "ci_diagnostics" {
  value = data.external.ci_diagnostics.result
}

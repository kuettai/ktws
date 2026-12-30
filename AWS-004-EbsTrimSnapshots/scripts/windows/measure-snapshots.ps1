<#
.SYNOPSIS
  Compare two EBS snapshots of the same volume with the EBS direct APIs. Runs where the AWS CLI
  runs (your laptop, PowerShell 7 or Windows PowerShell 5.1). Reads block lists only, not data.

.EXAMPLE
  .\measure-snapshots.ps1 -Region us-east-1 -A snap-aaaa -B snap-bbbb

  full A / full B : ListSnapshotBlocks count x 512 KiB, checked against FullSnapshotSizeInBytes
  freed in B      : ListChangedBlocks A->B with no SecondBlockToken (in A, not in B)
  new data in B   : ListChangedBlocks A->B with a SecondBlockToken
#>
param(
  [Parameter(Mandatory)][string]$Region,
  [Parameter(Mandatory)][string]$A,
  [Parameter(Mandatory)][string]$B
)
$ErrorActionPreference = 'Stop'
$Block = 512KB

function Invoke-AwsCli([string[]]$cliArgs) {
  $out = & aws @cliArgs --region $Region --output json
  if ($LASTEXITCODE -ne 0) { throw "aws $($cliArgs -join ' ') failed" }
  $out | Out-String | ConvertFrom-Json
}

function Get-FullBlockCount([string]$snap) {
  $n = 0; $tok = $null
  do {
    $a = @('ebs', 'list-snapshot-blocks', '--no-paginate', '--snapshot-id', $snap, '--max-results', '10000')
    if ($tok) { $a += @('--next-token', $tok) }
    $r = Invoke-AwsCli $a
    $n += @($r.Blocks).Count
    $tok = $r.NextToken
  } while ($tok)
  $n
}

function Get-ChangedBlockCount([string]$first, [string]$second) {
  $new = 0; $freed = 0; $tok = $null
  do {
    $a = @('ebs', 'list-changed-blocks', '--no-paginate', '--first-snapshot-id', $first,
           '--second-snapshot-id', $second, '--max-results', '10000')
    if ($tok) { $a += @('--next-token', $tok) }
    $r = Invoke-AwsCli $a
    foreach ($c in @($r.ChangedBlocks)) { if ($c.SecondBlockToken) { $new++ } else { $freed++ } }
    $tok = $r.NextToken
  } while ($tok)
  $new, $freed
}

function GiB([long]$blocks) { '{0:N2} GiB ({1} blocks)' -f ($blocks * $Block / 1GB), $blocks }

$fullA = Get-FullBlockCount $A
$fullB = Get-FullBlockCount $B
$new, $freed = Get-ChangedBlockCount $A $B
$apiB = (Invoke-AwsCli @('ec2', 'describe-snapshots', '--snapshot-ids', $B)).Snapshots[0].FullSnapshotSizeInBytes

"snapshot A  $A  full $(GiB $fullA)"
"snapshot B  $B  full $(GiB $fullB)  (FullSnapshotSizeInBytes: $apiB)"
"GiB freed in B (in A, not in B)  $(GiB $freed)"
"new data in B vs A               $(GiB $new)"

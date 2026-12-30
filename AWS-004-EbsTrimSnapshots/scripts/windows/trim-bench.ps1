<#
.SYNOPSIS
  EBS TRIM test on Windows (NTFS). Runs on the instance, one phase at a time, so you can take
  a snapshot between phases from your laptop (see ../../METHOD.md, "Windows").

.EXAMPLE
  # On the instance, as Administrator (or through SSM Run Command, AWS-RunPowerShellScript):
  .\trim-bench.ps1 -Phase info
  .\trim-bench.ps1 -Phase prep   -VolumeId vol-aaaa -Letter T -Wipe wipe
  .\trim-bench.ps1 -Phase write  -Letter T -Files 10 -FileGiB 1
  .\trim-bench.ps1 -Phase delete -Letter T          # then snapshot B1
  .\trim-bench.ps1 -Phase retrim -Letter T          # then snapshot B2
  .\trim-bench.ps1 -Phase small  -Letter T -SmallFiles 40000 -SmallKiB 64   # optional, then snapshot
  .\trim-bench.ps1 -Phase thin   -Letter T          # delete every other small file, then snapshot

.NOTES
  prep WIPES the disk. It finds the disk by the NVMe serial (the volume ID without the dash),
  never by disk number, and refuses to run unless -Wipe is exactly "wipe" and the disk is RAW.
  Data is random (nothing compresses). Works in Windows PowerShell 5.1.
#>
param(
  [Parameter(Mandatory)][ValidateSet('info', 'prep', 'write', 'delete', 'retrim', 'small', 'thin')][string]$Phase,
  [string]$VolumeId,
  [ValidatePattern('^[D-Z]$')][string]$Letter = 'T',
  [int]$Files = 10,
  [int]$FileGiB = 1,
  [int]$SmallFiles = 40000,
  [int]$SmallKiB = 64,
  [string]$Wipe
)
$ErrorActionPreference = 'Stop'
$root = "${Letter}:\"

function Log([string]$msg) { Write-Output ("{0:HH:mm:ss} {1}" -f (Get-Date), $msg) }
function Used { $v = Get-Volume -DriveLetter $Letter; '{0:N2} GiB used' -f (($v.Size - $v.SizeRemaining) / 1GB) }

# Write one file of random data in 4 MiB chunks, write-through, so nothing waits in the cache.
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$buf = New-Object byte[] (4MB)
function Write-RandomFile([string]$path, [long]$bytes) {
  $fs = New-Object System.IO.FileStream($path, 'CreateNew', 'Write', 'None', 4MB, 'WriteThrough')
  try {
    $fs.SetLength($bytes)          # preallocate, like fio --fallocate
    for ($done = 0L; $done -lt $bytes; $done += $n) {
      $n = [int][Math]::Min($buf.Length, $bytes - $done)
      $rng.GetBytes($buf)
      $fs.Write($buf, 0, $n)
    }
  } finally { $fs.Dispose() }
}

switch ($Phase) {
  'info' {
    $os = Get-CimInstance Win32_OperatingSystem
    Log "os: $($os.Caption) $($os.Version) build $($os.BuildNumber)"
    Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.DeviceName -match 'NVMe' } |
      Sort-Object DeviceName -Unique | ForEach-Object { Log "driver: $($_.DeviceName) $($_.DriverVersion) ($($_.Manufacturer))" }
    Log "fsutil: $((fsutil behavior query DisableDeleteNotify) -join ' | ')"
    Get-Disk | ForEach-Object { Log ("disk {0}: serial {1}, {2:N0} GiB, {3}" -f $_.Number, $_.SerialNumber.Trim(), ($_.Size / 1GB), $_.PartitionStyle) }
  }
  'prep' {
    if ($Wipe -ne 'wipe') { throw 'prep wipes the disk. Pass -Wipe wipe to go on.' }
    if (-not $VolumeId) { throw 'pass -VolumeId vol-...' }
    $serial = $VolumeId -replace '-', ''
    $disk = @(Get-Disk | Where-Object { $_.SerialNumber -like "$serial*" })
    if ($disk.Count -ne 1) { throw "found $($disk.Count) disks with serial $serial" }
    $disk = $disk[0]
    if ($disk.PartitionStyle -ne 'RAW') { throw "disk $($disk.Number) is not blank ($($disk.PartitionStyle)). Use a new volume." }
    Log "disk $($disk.Number) is $VolumeId"
    Initialize-Disk -Number $disk.Number -PartitionStyle GPT
    $p = New-Partition -DiskNumber $disk.Number -UseMaximumSize -DriveLetter $Letter
    Log ("partition offset {0} KiB (512 KiB aligned: {1})" -f ($p.Offset / 1KB), ($p.Offset % 512KB -eq 0))
    Format-Volume -DriveLetter $Letter -FileSystem NTFS -AllocationUnitSize 4096 -NewFileSystemLabel "trim$Letter" -Confirm:$false | Out-Null
    Log "NTFS, 4 KiB clusters, $(Used)"
  }
  'write' {
    New-Item -ItemType Directory -Force "$root\big" | Out-Null
    $t = Measure-Command {
      for ($i = 1; $i -le $Files; $i++) { Write-RandomFile ("{0}\big\f{1:D2}" -f $root, $i) ([long]$FileGiB * 1GB) }
    }
    Write-VolumeCache -DriveLetter $Letter
    Log ("wrote {0} x {1} GiB in {2:N0} s, {3}" -f $Files, $FileGiB, $t.TotalSeconds, (Used))
  }
  'delete' {
    $gib = (Get-ChildItem -Recurse -File $root -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum / 1GB
    Get-ChildItem -Force $root | Where-Object { $_.Name -in 'big', 'small' } | Remove-Item -Recurse -Force
    Write-VolumeCache -DriveLetter $Letter
    Start-Sleep -Seconds 30          # NTFS sends delete TRIM in the background
    Log ("deleted {0:N2} GiB, {1}" -f $gib, (Used))
  }
  'retrim' {
    $sw = [Diagnostics.Stopwatch]::StartNew()   # not Measure-Command: it hides the report
    # A TRIM-off volume answers "not supported by the hardware": that is the control working.
    try {
      Optimize-Volume -DriveLetter $Letter -ReTrim -Verbose -ErrorAction Stop *>&1 |
        Where-Object { "$_".Trim() } | ForEach-Object { Log "optimize: $("$_".Trim())" }
    } catch { Log "optimize failed: $(($_.Exception.Message -split "`n")[0])" }
    Write-VolumeCache -DriveLetter $Letter
    Log ("retrim took {0:N1} s" -f $sw.Elapsed.TotalSeconds)
  }
  'small' {
    # Many small files, then delete every other one: the holes are smaller than 512 KiB.
    New-Item -ItemType Directory -Force "$root\small" | Out-Null
    for ($i = 1; $i -le $SmallFiles; $i++) { Write-RandomFile ("{0}\small\s{1:D6}" -f $root, $i) ([long]$SmallKiB * 1KB) }
    Write-VolumeCache -DriveLetter $Letter
    Log ("wrote {0} x {1} KiB, {2}" -f $SmallFiles, $SmallKiB, (Used))
  }
  'thin' {
    # Delete every other small file (s000001, s000003, ...), then wait for delete TRIM.
    $odd = Get-ChildItem -File "$root\small" | Where-Object { [int]$_.Name.Substring(1) % 2 -eq 1 }
    $gib = ($odd | Measure-Object Length -Sum).Sum / 1GB
    $odd | Remove-Item -Force
    Write-VolumeCache -DriveLetter $Letter
    Start-Sleep -Seconds 30
    Log ("deleted {0} small files, {1:N2} GiB, {2}" -f $odd.Count, $gib, (Used))
  }
}

param(
    [Alias('Host')]
    [string]$DebugHost = "127.0.0.1",
    [int]$Port = 5173,
    [string]$Side = "proposition",
    [string]$Topic = "",
    [switch]$Refresh
)

$url = "http://${DebugHost}:$Port/report-debug?side=$Side"
if ($Topic) {
    $url = "$url&topic=$([uri]::EscapeDataString($Topic))"
}
if ($Refresh) {
    $url = "$url&refresh=1"
}

Start-Process $url
Write-Output "Opened $url"
param(
  [string]$ScreenshotDir = "D:\fcc\Debate agent\screenshots",
  [string]$OutputJson = "D:\fcc\Debate agent\temp\ocr_raw.json"
)

$ErrorActionPreference = "Stop"

Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Storage.StorageFile, Windows.Foundation.UniversalApiContract, ContentType=WindowsRuntime] > $null
[Windows.Storage.Streams.IRandomAccessStream, Windows.Foundation.UniversalApiContract, ContentType=WindowsRuntime] > $null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation.UniversalApiContract, ContentType=WindowsRuntime] > $null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation.UniversalApiContract, ContentType=WindowsRuntime] > $null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation.UniversalApiContract, ContentType=WindowsRuntime] > $null
[Windows.Globalization.Language, Windows.Foundation.UniversalApiContract, ContentType=WindowsRuntime] > $null

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() |
  Where-Object { $_.Name -eq "AsTask" -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 })[0]

function Await-WinRt($Operation, [type]$ResultType) {
  $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
  $task = $asTask.Invoke($null, @($Operation))
  $task.Wait()
  return $task.Result
}

function Get-LineBounds($Words) {
  $xs = @()
  $ys = @()
  $rights = @()
  $bottoms = @()
  foreach ($word in $Words) {
    $rect = $word.BoundingRect
    $xs += [double]$rect.X
    $ys += [double]$rect.Y
    $rights += [double]($rect.X + $rect.Width)
    $bottoms += [double]($rect.Y + $rect.Height)
  }
  if ($xs.Count -eq 0) {
    return @{ x = 0.0; y = 0.0; w = 0.0; h = 0.0 }
  }
  $left = ($xs | Measure-Object -Minimum).Minimum
  $top = ($ys | Measure-Object -Minimum).Minimum
  $right = ($rights | Measure-Object -Maximum).Maximum
  $bottom = ($bottoms | Measure-Object -Maximum).Maximum
  return @{
    x = [math]::Round($left, 2)
    y = [math]::Round($top, 2)
    w = [math]::Round($right - $left, 2)
    h = [math]::Round($bottom - $top, 2)
  }
}

$lang = [Windows.Globalization.Language]::new("zh-Hans-CN")
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
if ($null -eq $engine) {
  throw "Windows OCR engine for zh-Hans-CN is not available."
}

$files = Get-ChildItem -LiteralPath $ScreenshotDir -File -Filter *.jpg | Sort-Object Name
$results = New-Object System.Collections.Generic.List[object]
$index = 0

foreach ($image in $files) {
  $index += 1
  Write-Host "[$index/$($files.Count)] OCR $($image.Name)"
  $file = Await-WinRt ([Windows.Storage.StorageFile]::GetFileFromPathAsync($image.FullName)) ([Windows.Storage.StorageFile])
  $stream = Await-WinRt ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $decoder = Await-WinRt ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Await-WinRt ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $ocr = Await-WinRt ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

  $lines = New-Object System.Collections.Generic.List[object]
  foreach ($line in $ocr.Lines) {
    $bounds = Get-LineBounds $line.Words
    $words = New-Object System.Collections.Generic.List[object]
    foreach ($word in $line.Words) {
      $rect = $word.BoundingRect
      $words.Add([pscustomobject]@{
        text = $word.Text
        x = [math]::Round([double]$rect.X, 2)
        y = [math]::Round([double]$rect.Y, 2)
        w = [math]::Round([double]$rect.Width, 2)
        h = [math]::Round([double]$rect.Height, 2)
      }) > $null
    }
    $lines.Add([pscustomobject]@{
      text = $line.Text
      x = $bounds.x
      y = $bounds.y
      w = $bounds.w
      h = $bounds.h
      words = $words
    }) > $null
  }

  $results.Add([pscustomobject]@{
    file = $image.Name
    path = $image.FullName
    width = $bitmap.PixelWidth
    height = $bitmap.PixelHeight
    text = $ocr.Text
    lines = $lines
  }) > $null

  if ($null -ne $stream) {
    $stream.Dispose()
  }
}

$parent = Split-Path -Parent $OutputJson
if (-not (Test-Path -LiteralPath $parent)) {
  New-Item -ItemType Directory -Path $parent | Out-Null
}

$json = $results | ConvertTo-Json -Depth 20
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($OutputJson, $json, $utf8NoBom)
Write-Host "Wrote $OutputJson"

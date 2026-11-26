param(
    [Parameter(Mandatory = $true)][string]$ListPath,
    [Parameter(Mandatory = $true)][string]$OutPath,
    [string]$LangTag = "ru"
)

$ErrorActionPreference = "Continue"
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]
Add-Type -AssemblyName System.Runtime.WindowsRuntime | Out-Null

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq "AsTask" -and
        $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq "IAsyncOperation``1"
    })[0]

function Await($Operation, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($Operation))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}

$engine = $null
try {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage(
        [Windows.Globalization.Language]::new($LangTag))
} catch {
    $engine = $null
}
if ($null -eq $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
if ($null -eq $engine) {
    Write-Error "OCR engine is not available"
    exit 3
}

$paths = Get-Content -LiteralPath $ListPath -Encoding UTF8
$writer = [System.IO.StreamWriter]::new($OutPath, $false, [System.Text.UTF8Encoding]::new($false))
$total = 0
$failed = 0
try {
    foreach ($path in $paths) {
        $path = $path.Trim()
        if ([string]::IsNullOrWhiteSpace($path)) { continue }
        $total++
        $text = ""
        $errorText = $null
        try {
            $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
            $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
            $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
            $bitmap = Await ($decoder.GetSoftwareBitmapAsync(
                    [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
                    [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied
                )) ([Windows.Graphics.Imaging.SoftwareBitmap])
            $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
            $stream.Dispose()
            $text = (($result.Lines | ForEach-Object { $_.Text }) -join "`n")
        } catch {
            $failed++
            $errorText = $_.Exception.Message
        }
        $record = [ordered]@{ path = $path; text = $text }
        if ($errorText) { $record["error"] = $errorText }
        $writer.WriteLine(($record | ConvertTo-Json -Compress))
        if ($total % 20 -eq 0) {
            [Console]::Error.WriteLine("обработано $total, ошибок $failed")
        }
    }
} finally {
    $writer.Dispose()
}
[Console]::Error.WriteLine("готово: $total, ошибок $failed")

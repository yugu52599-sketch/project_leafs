$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$envFile = Join-Path $PSScriptRoot ".env"
$envExampleFile = Join-Path $PSScriptRoot ".env.example"

function Get-EnvValue {
    param(
        [string]$FilePath,
        [string]$Key
    )
    $line = Get-Content -Path $FilePath -Encoding UTF8 | Where-Object { $_ -match ("^\s*#?\s*" + [regex]::Escape($Key) + "\s*=") } | Select-Object -First 1
    if (-not $line) { return "" }
    return ($line -replace ("^\s*#?\s*" + [regex]::Escape($Key) + "\s*=\s*"), "").Trim().Trim('"').Trim("'")
}

function Set-Or-AppendEnvValue {
    param(
        [string]$FilePath,
        [string]$Key,
        [string]$Value
    )
    $pattern = "^\s*#?\s*" + [regex]::Escape($Key) + "\s*="
    $content = Get-Content -Path $FilePath -Encoding UTF8
    $updated = $false
    $newContent = foreach ($line in $content) {
        if (-not $updated -and $line -match $pattern) {
            $updated = $true
            "$Key=$Value"
        } else {
            $line
        }
    }
    if ($updated) {
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllLines($FilePath, $newContent, $utf8NoBom)
    } else {
        $lineToAppend = [Environment]::NewLine + "$Key=$Value"
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::AppendAllText($FilePath, $lineToAppend, $utf8NoBom)
    }
}

function Test-TcpEndpoint {
    param(
        [string]$TargetHost,
        [int]$Port,
        [int]$TimeoutMs = 1500
    )
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $iar = $client.BeginConnect($TargetHost, $Port, $null, $null)
        if (-not $iar.AsyncWaitHandle.WaitOne($TimeoutMs, $false)) {
            $client.Close()
            return $false
        }
        $client.EndConnect($iar)
        $client.Close()
        return $true
    } catch {
        return $false
    }
}

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "Python command not found. Install Python and add it to PATH." -ForegroundColor Red
    Read-Host "Press Enter to exit"
    exit 1
}

if (-not (Test-Path $venvPython)) {
    Write-Host "Creating virtual environment..." -ForegroundColor Cyan
    python -m venv .venv
}

Write-Host "Installing/updating dependencies..." -ForegroundColor Cyan
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r requirements.txt

if (-not (Test-Path $envFile)) {
    Copy-Item $envExampleFile $envFile
    Write-Host ".env has been created. Please fill OPENAI_API_KEY first." -ForegroundColor Yellow
    notepad $envFile
    Read-Host "Save the file, then press Enter to exit (next launch will start directly)"
    exit 0
}

$requiredDefaults = @{
    OPENAI_BASE_URL     = "https://api.deepseek.com"
    OPENAI_MODEL        = "deepseek-flash"
    ROLE_CARD_PATH      = ""
    PRESET_JSON_PATH    = "presets/preset_clean.json"
    WORLD_BOOK_PATH     = "world_book_ave_mujica_2025.json"
    TTS_ENABLED         = "true"
    TTS_PROVIDER        = "gpt_sovits"
    GPT_SOVITS_URL      = "http://127.0.0.1:9880"
    GPT_SOVITS_TEXT_LANG = "zh"
    GPT_SOVITS_PROMPT_LANG = ""
    GPT_SOVITS_PROMPT_TEXT = ""
    GPT_SOVITS_REF_WAV  = ""
    GPT_SOVITS_SPEED    = "1.0"
    GPT_SOVITS_TIMEOUT  = "180"
    GPT_SOVITS_API_DIR  = ""
    GPT_SOVITS_RUNTIME_PYTHON = ""
    GPT_SOVITS_MODEL_PTH = ""
    GPT_SOVITS_MODEL_CKPT = ""
    EMOTION_VOICE_ENABLED = "true"
    ENABLE_DESKTOP_UI   = "true"
    L2D_MODEL_PATH      = "338_casual-2023\model.json"
    L2D_WINDOW_WIDTH    = "360"
    L2D_WINDOW_HEIGHT   = "500"
    L2D_WINDOW_X        = "-1"
    L2D_WINDOW_Y        = "-1"
    MEMORY_TURNS        = "40"
    ACTIVE_CHARACTERS   = "mutsumi,sakiko"
}

$missingKeys = @()
foreach ($pair in $requiredDefaults.GetEnumerator()) {
    $existing = Get-EnvValue -FilePath $envFile -Key $pair.Key
    $hasLine = -not [string]::IsNullOrWhiteSpace((Get-Content -Path $envFile -Encoding UTF8 | Where-Object { $_ -match ("^\s*#?\s*" + [regex]::Escape($pair.Key) + "\s*=") } | Select-Object -First 1))
    if (-not $hasLine) {
        Set-Or-AppendEnvValue -FilePath $envFile -Key $pair.Key -Value $pair.Value
        $missingKeys += $pair.Key
    }
}

$legacyBaseUrl = Get-EnvValue -FilePath $envFile -Key "OPENAI_BASE_URL"
$legacyModel = Get-EnvValue -FilePath $envFile -Key "OPENAI_MODEL"
if ($legacyBaseUrl -eq "https://api.openai.com" -and $legacyModel -eq "gpt-4.1-mini") {
    Set-Or-AppendEnvValue -FilePath $envFile -Key "OPENAI_BASE_URL" -Value "https://api.deepseek.com"
    Set-Or-AppendEnvValue -FilePath $envFile -Key "OPENAI_MODEL" -Value "deepseek-flash"
}

$apiKey = Get-EnvValue -FilePath $envFile -Key "OPENAI_API_KEY"
if ([string]::IsNullOrWhiteSpace($apiKey)) {
    Write-Host "OPENAI_API_KEY is empty in .env. Please fill it first." -ForegroundColor Yellow
    notepad $envFile
    Read-Host "Save the file, then press Enter to exit"
    exit 0
}

$ttsEnabled = (Get-EnvValue -FilePath $envFile -Key "TTS_ENABLED").ToLower()
if ($ttsEnabled -eq "true") {
    $ttsProvider = (Get-EnvValue -FilePath $envFile -Key "TTS_PROVIDER").ToLower()
    if ([string]::IsNullOrWhiteSpace($ttsProvider)) {
        $ttsProvider = "pyttsx3"
    }

    if ($ttsProvider -eq "gpt_sovits") {
        $gptSovitsUrl = Get-EnvValue -FilePath $envFile -Key "GPT_SOVITS_URL"
        if ([string]::IsNullOrWhiteSpace($gptSovitsUrl)) {
            Write-Host "GPT_SOVITS_URL is empty while TTS_PROVIDER=gpt_sovits." -ForegroundColor Yellow
            notepad $envFile
            Read-Host "Save the file, then press Enter to exit"
            exit 0
        }
        $gptSovitsApiDir = Get-EnvValue -FilePath $envFile -Key "GPT_SOVITS_API_DIR"
        if (-not [string]::IsNullOrWhiteSpace($gptSovitsApiDir) -and -not [System.IO.Path]::IsPathRooted($gptSovitsApiDir)) {
            $gptSovitsApiDir = Join-Path $PSScriptRoot $gptSovitsApiDir
        }
        $gptSovitsRuntimePython = Get-EnvValue -FilePath $envFile -Key "GPT_SOVITS_RUNTIME_PYTHON"
        if (-not [string]::IsNullOrWhiteSpace($gptSovitsRuntimePython) -and -not [System.IO.Path]::IsPathRooted($gptSovitsRuntimePython)) {
            $gptSovitsRuntimePython = Join-Path $PSScriptRoot $gptSovitsRuntimePython
        } elseif (-not [string]::IsNullOrWhiteSpace($gptSovitsApiDir)) {
            $autoRuntimePython = Join-Path $gptSovitsApiDir "runtime\python.exe"
            if (Test-Path $autoRuntimePython) {
                $gptSovitsRuntimePython = $autoRuntimePython
            }
        }
        $gptSovitsModelPth = Get-EnvValue -FilePath $envFile -Key "GPT_SOVITS_MODEL_PTH"
        if (-not [string]::IsNullOrWhiteSpace($gptSovitsModelPth) -and -not [System.IO.Path]::IsPathRooted($gptSovitsModelPth)) {
            $gptSovitsModelPth = Join-Path $PSScriptRoot $gptSovitsModelPth
        }
        $gptSovitsModelCkpt = Get-EnvValue -FilePath $envFile -Key "GPT_SOVITS_MODEL_CKPT"
        if (-not [string]::IsNullOrWhiteSpace($gptSovitsModelCkpt) -and -not [System.IO.Path]::IsPathRooted($gptSovitsModelCkpt)) {
            $gptSovitsModelCkpt = Join-Path $PSScriptRoot $gptSovitsModelCkpt
        }
        $gptSovitsRefWav = Get-EnvValue -FilePath $envFile -Key "GPT_SOVITS_REF_WAV"
        if (-not [string]::IsNullOrWhiteSpace($gptSovitsRefWav) -and -not [System.IO.Path]::IsPathRooted($gptSovitsRefWav)) {
            $gptSovitsRefWav = Join-Path $PSScriptRoot $gptSovitsRefWav
        }
        $gptSovitsPromptText = Get-EnvValue -FilePath $envFile -Key "GPT_SOVITS_PROMPT_TEXT"
        $gptSovitsPromptLang = Get-EnvValue -FilePath $envFile -Key "GPT_SOVITS_PROMPT_LANG"
        try {
            $gptSovitsUri = [uri]$gptSovitsUrl
            $gptSovitsHost = $gptSovitsUri.Host
            $gptSovitsPort = $gptSovitsUri.Port
        } catch {
            Write-Host "GPT_SOVITS_URL is invalid: $gptSovitsUrl" -ForegroundColor Yellow
            notepad $envFile
            Read-Host "Save the file, then press Enter to exit"
            exit 0
        }
        if (-not (Test-TcpEndpoint -TargetHost $gptSovitsHost -Port $gptSovitsPort)) {
            Write-Host "GPT-SoVITS API is not running; it will be started on demand by the app when TTS is needed." -ForegroundColor Yellow
        }
    } elseif ($ttsProvider -ne "pyttsx3") {
        Write-Host "TTS_PROVIDER must be 'pyttsx3' or 'gpt_sovits'." -ForegroundColor Yellow
        notepad $envFile
        Read-Host "Save the file, then press Enter to exit"
        exit 0
    }
}

if ($missingKeys.Count -gt 0) {
    Write-Host ".env was upgraded with new keys. Please review it once." -ForegroundColor Yellow
    notepad $envFile
    Read-Host "Press Enter to continue startup"
}

Write-Host "Starting voice assistant..." -ForegroundColor Green
& $venvPython -m src.app

# Fortis Desktop setup script (Windows)
# Usage:  right-click -> Run with PowerShell, or:  powershell -ExecutionPolicy Bypass -File setup.ps1
$ErrorActionPreference = "Stop"

# function Invoke-Native {
#     param([scriptblock]$Command)
#     $prev = $ErrorActionPreference
#     $ErrorActionPreference = "Continue"
#     try { & $Command } finally { $ErrorActionPreference = $prev }
# }

function Invoke-Native {
    param([scriptblock]$Command)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { 
        $output = & $Command 2>&1
        if ($LASTEXITCODE -eq 0) {
            Write-Host $output -ForegroundColor Green
        } else {
            Write-Host $output -ForegroundColor Red
        }
    } finally { 
        $ErrorActionPreference = $prev 
    }
}

Write-Host ""
Write-Host "  Fortis - Cybersecurity Advisor : setup" -ForegroundColor Cyan
Write-Host "  ----------------------------------------" -ForegroundColor Magenta

# 1. Python check
$py = $null
foreach ($c in @("python", "py")) {
    try {
        $v = & $c --version 2>$null
        if ($v -match "Python 3\.(1[0-4]|[0-9])") { $py = $c; break }
    } catch {}
}
if (-not $py) {
    Write-Host ""
    Write-Host "  [X] Python 3.10+ not found." -ForegroundColor Red
    Write-Host "      Install it from https://www.python.org/downloads/" -ForegroundColor Yellow
    Write-Host "      IMPORTANT: tick 'Add python.exe to PATH' in the installer." -ForegroundColor Yellow
    Read-Host "  Press Enter to exit"
    exit 1
}
Write-Host "  [ok] $(& $py --version)"

# 2. venv
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "  [..] Creating virtual environment (one-time)..."
    & $py -m venv .venv
    if ($LASTEXITCODE -ne 0) { Write-Host "  [X] venv creation failed" -ForegroundColor Red; Read-Host "  Press Enter to exit"; exit 1 }
} else {
    Write-Host "  [ok] Virtual environment exists" -ForegroundColor Green
}
$venvPy = ".\.venv\Scripts\python.exe"

# 3. dependencies (skipped when already present)
$probe = Invoke-Native { & $venvPy -c "import fastapi, chromadb, fitz, docx, pptx, openpyxl, reportlab, huggingface_hub, uvicorn, multipart, rank_bm25, matplotlib, webview, pytest" 2>$null }
if ($LASTEXITCODE -ne 0) {
    Write-Host "  [..] Installing dependencies (first run only, ~5 min)..."
    & $venvPy -m pip install --disable-pip-version-check -r requirements-dev.txt
    if ($LASTEXITCODE -ne 0) { Write-Host "  [X] Dependency install failed - check internet connection" -ForegroundColor Red; Read-Host "  Press Enter to exit"; exit 1 }
    Write-Host "  [ok] Dependencies installed" -ForegroundColor Green
} else {
    Write-Host "  [ok] Dependencies present" -ForegroundColor Green
}

# 4.1 Check for CUDA Toolkit and install if missing
function Get-CUDA {
    $nvccPath = Invoke-Native { Get-Command nvcc -ErrorAction SilentlyContinue }
    if (-not $nvccPath) {
        try {
            Write-Host "  [..] CUDA Toolkit not found. Attempting to install CUDA Toolkit..."
            $cudaUrl = "https://developer.download.nvidia.com/compute/cuda/repos/wsl2x64/x86_64/cuda-wsl2-x86_64-12.4.141-1_amd64.deb"
            $cudaFile = "cuda-wsl2-x86_64-12.4.141-1_amd64.deb"
            Invoke-Native { Invoke-WebRequest -Uri $cudaUrl -OutFile $cudaFile }
            Invoke-Native { wsl --distribution Ubuntu --user root dpkg -i $cudaFile }
            Invoke-Native { wsl --distribution Ubuntu --user root apt-get update }
            Invoke-Native { wsl --distribution Ubuntu --user root apt-get install -y cuda }
            Write-Host "  [ok] CUDA Toolkit installed"  -ForegroundColor Green
        }
        catch {
            Write-Host "  [X] CUDA Toolkit install FAILED!"  -ForegroundColor Red
        }
    } else {
        Write-Host "  [ok] CUDA Toolkit found" -ForegroundColor Green
    }

}

# Call the CUDA check function
Get-CUDA

# 4.2 llama-cpp-python: prebuilt CUDA wheel if GPU, else prebuilt CPU wheel
#    (never builds from source - that needs MSVC/CMake which we can't assume)
$marker = Join-Path $PSScriptRoot ".llama-cuda-ok"
$dllHook = "import os, site; [os.add_dll_directory(os.path.join(p, 'nvidia', d, 'bin')) for p in site.getsitepackages() if os.path.isdir(os.path.join(p, 'nvidia')) for d in os.listdir(os.path.join(p, 'nvidia')) if os.path.isdir(os.path.join(p, 'nvidia', d, 'bin'))]"
function Test-LlamaImport { #added lots of dependencies to ensure all pckgs are installed. 
    $code = "$dllHook; import llama_cpp"
    Invoke-Native { & $venvPy -c $code 2>&1 } | Out-Null
    return ($LASTEXITCODE -eq 0)
}
function Test-LlamaGPU{
    $code = "$dllHook; import llama_cpp, sys; sys.exit(0 if llama_cpp.llama_supports_gpu_offload() else 1)"
    Invoke-Native { & $venvPy -c $code 2>&1 } | Out-Null
    return ($LASTEXITCODE -eq 0)
}
$hasNvidia = $false
try {
    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($smi) {
        & nvidia-smi -L 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) { $hasNvidia = $true } 
    }
}
catch {}

$needsInstall = (-not (Test-LlamaImport)) -or ($hasNvidia -and -not (Test-LlamaGpu))

if ($needsInstall) {

    Write-Host "  [..] Installing the local AI engine (llama.cpp, ~200 MB)..."
    $ok = $false

    # if (Test-Path "$venvPy") {
    #     if (Test-LlamaImport){      # Change added - using above variable to check is llama is installed
    #         Write-Host "[Added Note]    llama-cpp-python is installed, uninstalling it to reinstall clean"
    #         & $venvPy -m pip uninstall --disable-pip-version-check --yes llama-cpp-python 2>$null | Out-Null
    #         $LASTEXITCODE = 0
    #     }
    # }

    if ($hasNvidia) {
        Write-Host "       NVIDIA GPU detected - trying the CUDA wheel first..."
        Write-Host "   [!] llama-cpp-python may be installed, uninstalling it to reinstall clean" -ForegroundColor Yellow
        Invoke-Native { & $venvPy -m pip uninstall --disable-pip-version-check --yes llama-cpp-python } | Out-Null
        Invoke-Native { & $venvPy -m pip install --disable-pip-version-check nvidia-cuda-runtime-cu12 nvidia-cublas-cu12 } | Out-Null
        Invoke-Native { & $venvPy -m pip install --disable-pip-version-check --only-binary :all: "llama-cpp-python==0.3.37" --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124 } | Out-Null
        if (Test-LlamaGPU) {
            $ok = $true
            New-Item -ItemType File -Path $marker -Force | Out-Null
            Write-Host "  [ok] Engine installed (GPU-accelerated)" -ForegroundColor Green
        } else {
            Write-Host "       CUDA wheel failed to install or import - cleaning up and trying the CPU wheel..." -ForegroundColor Red
            Invoke-Native { & $venvPy -m pip uninstall --disable-pip-version-check --yes llama-cpp-python } | Out-Null
        }
    }
    if (-not $ok) {
        Write-Host "       Trying the prebuilt CPU wheel (llama.cpp CPU index)..."
        Invoke-Native { & $venvPy -m pip install --disable-pip-version-check --quiet --only-binary :all: "llama-cpp-python==0.3.36" --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu } | Out-Null
        if ((Test-LlamaImport)) { 
            $ok = $true 
            if (Test-Path $marker) { Remove-Item $marker -Force }
            Write-Host "  [ok] Engine installed (CPU)" -ForegroundColor Yellow
        } else {
            Write-Host "       CPU wheel unavailable - cleaning up and trying PyPI (may build from source)..."
            Invoke-Native { & $venvPy -m pip uninstall --disable-pip-version-check --yes llama-cpp-python } | Out-Null
        }
    }
    if (-not $ok) {
        $hasMsvc = $false
        try {
            $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
            if (Test-Path $vswhere) {
                $vs = Invoke-Native { & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null }
                if ($vs) { $hasMsvc = $true }
            }
            if (-not $hasMsvc -and (Get-Command cl.exe -ErrorAction SilentlyContinue)) { $hasMsvc = $true }
        } catch {}
        if ($hasMsvc) {
            Write-Host "       No prebuilt wheel - compiling from source with the detected MSVC toolchain (needs CMake+nmake)..."
            & $venvPy -m pip install --disable-pip-version-check --quiet llama-cpp-python
            if ((Test-LlamaImport)) { $ok = $true }
        }
        if ($ok) {
            Write-Host "  [ok] Engine installed (CPU, built from source)"
        } else {
            Write-Host "  [X] No prebuilt llama-cpp-python wheel for $(& $py --version) on this system." -ForegroundColor Red
            Write-Host "      Options:" -ForegroundColor Yellow
            Write-Host "        1. Install Python 3.13 (has prebuilt wheels) and rerun setup." -ForegroundColor Yellow
            Write-Host "        2. Install Visual Studio Build Tools (Desktop development with C++) and rerun." -ForegroundColor Yellow
            Write-Host "        3. Use the community Windows wheel collection (cp314) from: llama-cpp-wheels on Hugging Face." -ForegroundColor Yellow
            Read-Host "  Press Enter to exit"
            exit 1
        }
    }
} else {
    Write-Host "  [ok] AI engine present"
    if (-not (Test-Path $marker)) { New-Item -ItemType File -Path $marker -Force | Out-Null }
}

# 5. offline self-test (fast, no model download)
Write-Host "  [..] Running offline sanity tests..."
$env:EMBEDDING_BACKEND = "hash-stub"
Invoke-Native { & $venvPy -m pytest desktop\tests\ -q --no-header 2>&1 } | Select-Object -Last 15
if ($LASTEXITCODE -ne 0) {
    Write-Host "  [X] Self-test failed - see output above" -ForegroundColor Red
    Read-Host "  Press Enter to exit"
    exit 1
}
Remove-Item Env:EMBEDDING_BACKEND -ErrorAction SilentlyContinue
Write-Host "  [ok] Self-tests passed"

Write-Host ""
Write-Host "  Setup complete. Starting Fortis..." -ForegroundColor Green
Write-Host "  (First chat message downloads the AI model - about 3.4 GB, one time.)"
Write-Host ""
& $venvPy desktop\app.py

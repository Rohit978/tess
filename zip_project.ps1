$SourceDir = "C:\Users\01roh\Downloads\tess_new"
$ZipPath = "C:\Users\01roh\Downloads\tess_new\tess_project.zip"

$ExcludeDirs = @(
    '.git', '.github', '.venv', '.pytest_cache', '__pycache__', 
    'node_modules', 'logs', 'screenshots', 'vector_db', 
    'workspace', 'data', 'tess_terminal_pro.egg-info', 'TESS_Zip_Staging'
)

$ExcludeFiles = @(
    '.env', '.DS_Store', 'flake8_report.txt', 'vulture_report.txt',
    'network_log.txt', 'rogue_output.txt', 'flake8_bugs.txt',
    'review_20260514_012818.md', 'mock_document.txt', 'tess_project.zip',
    'zip_project.py', 'zip_project.ps1'
)

function Should-Exclude($Path) {
    # Check if any path segment matches exclude dirs
    $Segments = $Path.Substring($SourceDir.Length).Split('\/')
    foreach ($seg in $Segments) {
        if ($ExcludeDirs -contains $seg) { return $true }
    }
    
    # Check if filename is excluded
    $Filename = Split-Path -Leaf $Path
    if ($ExcludeFiles -contains $Filename) { return $true }
    if ($Filename -like "*.zip" -or $Filename -like "*.pyc" -or $Filename -like "*.pyo") { return $true }
    
    return $false
}

$StagingDir = Join-Path $SourceDir "TESS_Zip_Staging"
if (Test-Path $StagingDir) { Remove-Item -Recurse -Force $StagingDir }
New-Item -ItemType Directory -Force -Path $StagingDir | Out-Null

Write-Host "Gathering important files..."
$count = 0

Get-ChildItem -Path $SourceDir -Recurse -File | ForEach-Object {
    if (-not (Should-Exclude $_.FullName)) {
        $RelPath = $_.FullName.Substring($SourceDir.Length + 1)
        $DestPath = Join-Path $StagingDir $RelPath
        $DestParent = Split-Path $DestPath
        if (-not (Test-Path $DestParent)) {
            New-Item -ItemType Directory -Force -Path $DestParent | Out-Null
        }
        Copy-Item -Path $_.FullName -Destination $DestPath -Force
        $count++
    }
}

Write-Host "Creating zip archive..."
if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }
Compress-Archive -Path "$StagingDir\*" -DestinationPath $ZipPath -Force

# Clean up staging
Remove-Item -Recurse -Force $StagingDir

Write-Host "Successfully zipped $count files!"
Write-Host "Archive created at: $ZipPath"

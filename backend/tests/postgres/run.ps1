$ErrorActionPreference = "Stop"

$TestDatabase = "ai_engineering_workspace_api_test"
$ContainerName = "ai-workspace-postgres"
$TestsDirectory = Split-Path $PSScriptRoot -Parent
$BackendDirectory = Split-Path $TestsDirectory -Parent
$RepositoryRoot = Split-Path $BackendDirectory -Parent
$PostgresTestsDirectory = $PSScriptRoot
$PytestConfig = Join-Path $PostgresTestsDirectory "pytest.ini"
$LogDirectory = Join-Path $RepositoryRoot "temp\wp8"
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$MigrationLogFile = Join-Path $LogDirectory "postgres-migrations-$Timestamp.txt"
$PostgresLogFile = Join-Path $LogDirectory "postgres-integration-$Timestamp.txt"
$SqliteLogFile = Join-Path $LogDirectory "sqlite-regression-$Timestamp.txt"

function Invoke-CapturedCommand {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )

    $previousErrorActionPreference = $ErrorActionPreference
    try {
        # Native tools (notably Alembic) write INFO logs to stderr even on success.
        # Continue prevents those stderr records from aborting the runner.
        $ErrorActionPreference = "Continue"
        $rawOutput = @(& $Executable @Arguments 2>&1)
        $commandExitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }
    $outputText = (@($rawOutput | ForEach-Object { [string]$_ }) -join [Environment]::NewLine)

    if ($commandExitCode -ne 0) {
        throw "$Executable exited with code $commandExitCode.`n$outputText"
    }

    # Join always yields a string, including when the command produces no rows.
    return $outputText.Trim()
}

function Invoke-LoggedCommand {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$LogFile
    )

    $previousErrorActionPreference = $ErrorActionPreference
    try {
        # Keep native stderr (Alembic INFO messages) in the log without treating
        # it as a terminating PowerShell error.
        $ErrorActionPreference = "Continue"
        & $Executable @Arguments *> $LogFile
        $commandExitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }

    if ($null -eq $commandExitCode) {
        throw "$Executable did not return a native process exit code."
    }

    return [int]$commandExitCode
}

New-Item -ItemType Directory -Force $LogDirectory | Out-Null
$PreviousDbName = $env:DB_NAME
$PostgresExitCode = 0
$SqliteExitCode = 0
Push-Location $BackendDirectory

try {
    # Validate Docker/PostgreSQL without assuming commands return non-empty output.
    $containerState = Invoke-CapturedCommand -Executable "docker" -Arguments @(
        "inspect", "--format", "{{.State.Status}}", $ContainerName
    )
    if ($containerState -ne "running") {
        throw "Expected PostgreSQL container '$ContainerName' to be running; found '$containerState'."
    }

    $exists = Invoke-CapturedCommand -Executable "docker" -Arguments @(
        "exec", $ContainerName, "psql", "-X", "-At", "-U", "postgres", "-d", "postgres",
        "-c", "SELECT 1 FROM pg_database WHERE datname = '$TestDatabase';"
    )

    if ([string]::IsNullOrWhiteSpace($exists)) {
        $createResult = Invoke-CapturedCommand -Executable "docker" -Arguments @(
            "exec", $ContainerName, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
            "-d", "postgres", "-c", "CREATE DATABASE $TestDatabase OWNER workspace_app;"
        )
        Write-Host "Created isolated database: $TestDatabase ($createResult)"
    }
    elseif ($exists -eq "1") {
        Write-Host "Using existing isolated database: $TestDatabase"
    }
    else {
        throw "Unexpected database-existence query output: '$exists'."
    }

    $owner = Invoke-CapturedCommand -Executable "docker" -Arguments @(
        "exec", $ContainerName, "psql", "-X", "-At", "-U", "postgres", "-d", "postgres",
        "-c", "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = '$TestDatabase';"
    )
    if ($owner -ne "workspace_app") {
        throw "The WP8 test database must be owned by workspace_app; found '$owner'."
    }

    if (-not (Test-Path $PytestConfig -PathType Leaf)) {
        throw "PostgreSQL pytest configuration not found: $PytestConfig"
    }

    $env:DB_NAME = $TestDatabase

    Write-Host "Applying migrations to isolated database '$TestDatabase'..."
    $migrationExitCode = Invoke-LoggedCommand -Executable "alembic" -Arguments @("upgrade", "head") -LogFile $MigrationLogFile
    Get-Content -LiteralPath $MigrationLogFile -Tail 35
    Write-Host "Migration log: $MigrationLogFile"
    if ($migrationExitCode -ne 0) {
        throw "Alembic migration failed for isolated database '$TestDatabase' (exit $migrationExitCode)."
    }

    Write-Host "Running grouped PostgreSQL functional tests..."
    $PostgresExitCode = Invoke-LoggedCommand -Executable "pytest" -Arguments @(
        "-c", $PytestConfig,
        "--confcutdir=$PostgresTestsDirectory",
        $PostgresTestsDirectory,
        "-q", "--tb=short"
    ) -LogFile $PostgresLogFile

    Write-Host "`n--- PostgreSQL functional test output ---"
    if (Test-Path $PostgresLogFile) {
        Get-Content -LiteralPath $PostgresLogFile -Tail 70
    }
    Write-Host "Full log: $PostgresLogFile"
}
catch {
    $PostgresExitCode = 1
    $failureText = ($_ | Out-String)
    Add-Content -LiteralPath $PostgresLogFile -Value $failureText
    Write-Host "`nPostgreSQL test setup/execution failed:" -ForegroundColor Red
    Write-Host $failureText -ForegroundColor Red
    Write-Host "Diagnostic log: $PostgresLogFile"
}
finally {
    if ($null -eq $PreviousDbName) {
        Remove-Item Env:DB_NAME -ErrorAction SilentlyContinue
    }
    else {
        $env:DB_NAME = $PreviousDbName
    }
}

# Run the existing SQLite suite independently, even when the PG batch fails.
try {
    Write-Host "`nRunning existing SQLite regression suite..."
    # Do not collect the nested PostgreSQL suite during SQLite regression tests.
    $SqliteExitCode = Invoke-LoggedCommand -Executable "pytest" -Arguments @(
        "-q", "--tb=short", "--ignore=tests/postgres"
    ) -LogFile $SqliteLogFile

    Write-Host "`n--- SQLite regression test output ---"
    if (Test-Path $SqliteLogFile) {
        Get-Content -LiteralPath $SqliteLogFile -Tail 55
    }
    Write-Host "Full log: $SqliteLogFile"
}
catch {
    $SqliteExitCode = 1
    $failureText = ($_ | Out-String)
    Add-Content -LiteralPath $SqliteLogFile -Value $failureText
    Write-Host "`nSQLite regression run failed:" -ForegroundColor Red
    Write-Host $failureText -ForegroundColor Red
}
finally {
    Pop-Location
}

if ($PostgresExitCode -ne 0 -or $SqliteExitCode -ne 0) {
    throw "WP8 batch failed. PostgreSQL exit=$PostgresExitCode (log: $PostgresLogFile); SQLite exit=$SqliteExitCode (log: $SqliteLogFile)."
}

Write-Host "`nWP8 batch passed: PostgreSQL functional tests and existing SQLite regression suite." -ForegroundColor Green
Write-Host "PostgreSQL test database retained for diagnosis/reuse: $TestDatabase"

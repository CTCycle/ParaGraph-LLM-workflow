$ErrorActionPreference = 'Stop'

$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$launcherPath = Join-Path $repoRoot 'setup_and_maintenance.ps1'
. $launcherPath

$script:TestFailures = [Collections.Generic.List[string]]::new()
$script:FixturePrefix = 'paragraph-launcher-build-fingerprint-'
$script:FixtureRoot = Join-Path ([IO.Path]::GetTempPath()) ($script:FixturePrefix + [guid]::NewGuid().ToString('N'))
$script:ClientDir = Join-Path $script:FixtureRoot 'client'
$script:FrontendBuildDir = Join-Path $script:FixtureRoot 'frontend-dist'
$script:NpmCmd = Join-Path $script:FixtureRoot 'npm.cmd'
$script:EnvironmentKeys = @(
    'VITE_API_BASE_URL',
    'FASTAPI_HOST',
    'FASTAPI_PORT',
    'UI_HOST',
    'UI_PORT',
    'CORS_ALLOWED_ORIGINS',
    'CORS_ALLOW_CREDENTIALS',
    'CORS_ALLOWED_METHODS',
    'CORS_ALLOWED_HEADERS'
)
$script:OriginalEnvironment = @{}
foreach ($key in $script:EnvironmentKeys) {
    $script:OriginalEnvironment[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
}

function Assert-True {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

function Invoke-TestCase {
    param([string]$Name, [scriptblock]$Test)

    try {
        & $Test
        Write-Host ("[PASS] {0}" -f $Name) -ForegroundColor Green
    }
    catch {
        $script:TestFailures.Add(('{0}: {1}' -f $Name, $_.Exception.Message))
        Write-Host ("[FAIL] {0}: {1}" -f $Name, $_.Exception.Message) -ForegroundColor Red
    }
}

function Write-FixtureFile {
    param([string]$RelativePath, [string]$Contents)

    $path = Join-Path $script:ClientDir ($RelativePath.Replace('/', '\'))
    $parent = Split-Path -Parent $path
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
    [IO.File]::WriteAllText($path, $Contents, [Text.Encoding]::UTF8)
}

function Write-FakeNpmCommand {
    param([string]$Path, [string]$RecordPath, [int]$ExitCode)

    $lines = @(
        '@echo off',
        ('echo %* > "' + $RecordPath + '"'),
        ('exit /b ' + $ExitCode)
    )
    [IO.File]::WriteAllLines($Path, $lines, [Text.Encoding]::ASCII)
}

function Set-ProcessEnvironmentValue {
    param([string]$Name, [string]$Value)
    [Environment]::SetEnvironmentVariable($Name, $Value, 'Process')
}

function Restore-ProcessEnvironment {
    foreach ($key in $script:EnvironmentKeys) {
        $value = $script:OriginalEnvironment[$key]
        if ($null -eq $value) {
            Remove-Item -LiteralPath "Env:$key" -ErrorAction SilentlyContinue
        } else {
            Set-Item -LiteralPath "Env:$key" -Value $value
        }
    }
}

try {
    New-Item -ItemType Directory -Path $script:ClientDir -Force | Out-Null
    New-Item -ItemType Directory -Path $script:FrontendBuildDir -Force | Out-Null

    $fixtureFiles = [ordered]@{
        'src/main.ts' = 'export const main = 1;'
        'src/nested/helper.ts' = 'export const helper = 1;'
        'public/logo.svg' = '<svg></svg>'
        'index.html' = '<html><body>fixture</body></html>'
        'package.json' = '{ "scripts": { "build": "tsc && vite build" } }'
        'package-lock.json' = '{ "lockfileVersion": 3 }'
        'tsconfig.json' = '{ "compilerOptions": {} }'
        'tsconfig.node.json' = '{ "compilerOptions": {} }'
        'vite.config.ts' = 'export default {};'
    }
    foreach ($relativePath in $fixtureFiles.Keys) {
        Write-FixtureFile -RelativePath $relativePath -Contents $fixtureFiles[$relativePath]
    }
    Set-ProcessEnvironmentValue -Name 'VITE_API_BASE_URL' -Value '/api'
    Set-ProcessEnvironmentValue -Name 'FASTAPI_HOST' -Value '127.0.0.1'
    Set-ProcessEnvironmentValue -Name 'FASTAPI_PORT' -Value '5002'
    Set-ProcessEnvironmentValue -Name 'UI_HOST' -Value '127.0.0.1'
    Set-ProcessEnvironmentValue -Name 'UI_PORT' -Value '8002'

    Invoke-TestCase -Name 'every frontend build input changes the fingerprint' -Test {
        $expectedPaths = @($fixtureFiles.Keys | Sort-Object)
        $actualPaths = @(Get-FrontendBuildInputFiles)
        $missingPaths = @($expectedPaths | Where-Object { $actualPaths -notcontains $_ })
        $unexpectedPaths = @($actualPaths | Where-Object { $expectedPaths -notcontains $_ })
        Assert-True ($missingPaths.Count -eq 0) ("Build inputs missing from fingerprint: " + ($missingPaths -join ', '))
        Assert-True ($unexpectedPaths.Count -eq 0) ("Unexpected fixture inputs: " + ($unexpectedPaths -join ', '))

        $baseFingerprint = Get-FrontendBuildFingerprint
        foreach ($relativePath in $actualPaths) {
            $path = Join-Path $script:ClientDir ($relativePath.Replace('/', '\'))
            $originalBytes = [IO.File]::ReadAllBytes($path)
            try {
                $changedBytes = [byte[]]::new($originalBytes.Length + 1)
                [Array]::Copy($originalBytes, $changedBytes, $originalBytes.Length)
                $changedBytes[$changedBytes.Length - 1] = 33
                [IO.File]::WriteAllBytes($path, $changedBytes)
                $changedFingerprint = Get-FrontendBuildFingerprint
                Assert-True ($changedFingerprint -ne $baseFingerprint) "Changing $relativePath did not change the fingerprint."
            }
            finally {
                [IO.File]::WriteAllBytes($path, $originalBytes)
            }
            Assert-True ((Get-FrontendBuildFingerprint) -eq $baseFingerprint) "Restoring $relativePath did not restore the fingerprint."
        }
    }

    Invoke-TestCase -Name 'VITE_API_BASE_URL invalidates while runtime host, port, and CORS settings do not' -Test {
        $baseFingerprint = Get-FrontendBuildFingerprint
        Set-ProcessEnvironmentValue -Name 'VITE_API_BASE_URL' -Value '/api/v2'
        $changedApiFingerprint = Get-FrontendBuildFingerprint
        Assert-True ($changedApiFingerprint -ne $baseFingerprint) 'Changing VITE_API_BASE_URL did not change the fingerprint.'

        Set-ProcessEnvironmentValue -Name 'VITE_API_BASE_URL' -Value '/api'
        $baseFingerprint = Get-FrontendBuildFingerprint
        Set-ProcessEnvironmentValue -Name 'FASTAPI_HOST' -Value '192.0.2.10'
        Set-ProcessEnvironmentValue -Name 'FASTAPI_PORT' -Value '6500'
        Set-ProcessEnvironmentValue -Name 'UI_HOST' -Value '192.0.2.11'
        Set-ProcessEnvironmentValue -Name 'UI_PORT' -Value '8500'
        Set-ProcessEnvironmentValue -Name 'CORS_ALLOWED_ORIGINS' -Value 'https://ui.example'
        Set-ProcessEnvironmentValue -Name 'CORS_ALLOW_CREDENTIALS' -Value 'true'
        Set-ProcessEnvironmentValue -Name 'CORS_ALLOWED_METHODS' -Value 'GET,PUT,OPTIONS'
        Set-ProcessEnvironmentValue -Name 'CORS_ALLOWED_HEADERS' -Value 'Authorization,Content-Type'
        Assert-True ((Get-FrontendBuildFingerprint) -eq $baseFingerprint) 'Runtime host, port, or CORS settings changed the fingerprint.'
    }

    Invoke-TestCase -Name 'missing, invalid, changed, and current build states are classified' -Test {
        $indexPath = Join-Path $script:FrontendBuildDir 'index.html'
        $fingerprintPath = Join-Path $script:FrontendBuildDir '.paragraph-build-fingerprint'
        Remove-Item -LiteralPath $indexPath, $fingerprintPath -Force -ErrorAction SilentlyContinue
        $state = Get-FrontendBuildState
        Assert-True (-not $state.Current -and $state.Reason -eq 'build output missing') 'Missing build output was not reported as stale.'

        [IO.File]::WriteAllText($indexPath, 'fixture output', [Text.Encoding]::UTF8)
        $state = Get-FrontendBuildState
        Assert-True (-not $state.Current -and $state.Reason -eq 'fingerprint missing') 'Missing fingerprint was not reported as stale.'

        [IO.File]::WriteAllText($fingerprintPath, 'invalid', [Text.Encoding]::ASCII)
        $state = Get-FrontendBuildState
        Assert-True (-not $state.Current -and $state.Reason -eq 'fingerprint invalid') 'Invalid fingerprint was not reported as stale.'

        $currentFingerprint = Get-FrontendBuildFingerprint
        $differentFingerprint = if ($currentFingerprint.EndsWith('0')) {
            $currentFingerprint.Substring(0, 63) + '1'
        } else {
            $currentFingerprint.Substring(0, 63) + '0'
        }
        [IO.File]::WriteAllText($fingerprintPath, $differentFingerprint, [Text.Encoding]::ASCII)
        $state = Get-FrontendBuildState
        Assert-True (-not $state.Current -and $state.Reason -eq 'input fingerprint changed') 'Changed input fingerprint was not reported as stale.'

        $missingInputPath = Join-Path $script:ClientDir 'vite.config.ts'
        $savedInput = [IO.File]::ReadAllBytes($missingInputPath)
        try {
            Remove-Item -LiteralPath $missingInputPath -Force
            [IO.File]::WriteAllText($fingerprintPath, $currentFingerprint, [Text.Encoding]::ASCII)
            $state = Get-FrontendBuildState
            Assert-True (-not $state.Current -and $state.Reason -like 'input fingerprint unavailable:*') 'Missing build input was not reported as stale.'
        }
        finally {
            [IO.File]::WriteAllBytes($missingInputPath, $savedInput)
        }

        [IO.File]::WriteAllText($fingerprintPath, $currentFingerprint, [Text.Encoding]::ASCII)
        $artifactsPath = Join-Path $script:FrontendBuildDir '.paragraph-build-artifacts'
        Remove-Item -LiteralPath $artifactsPath -Force -ErrorAction SilentlyContinue
        $state = Get-FrontendBuildState
        Assert-True (-not $state.Current -and $state.Reason -eq 'build output inventory missing') 'Missing output inventory was not reported as stale.'

        [IO.File]::WriteAllLines($artifactsPath, @('index.html', 'assets\lazy-chunk.js'))
        $state = Get-FrontendBuildState
        Assert-True (-not $state.Current -and $state.Reason -eq 'build output incomplete') 'A missing lazy chunk was not reported as stale.'

        [IO.File]::WriteAllLines($artifactsPath, @('index.html'))
        $state = Get-FrontendBuildState
        Assert-True ($state.Current -and $state.Reason -eq 'current') 'Matching build output and fingerprint were not classified current.'
    }

    Invoke-TestCase -Name 'unit tests and test setup do not change the build fingerprint' -Test {
        $baseFingerprint = Get-FrontendBuildFingerprint
        Write-FixtureFile -RelativePath 'src/main.test.ts' -Contents 'test("x", () => {});'
        Write-FixtureFile -RelativePath 'src/test/setup.ts' -Contents 'export {};'
        try {
            $inputs = @(Get-FrontendBuildInputFiles)
            Assert-True ($inputs -notcontains 'src/main.test.ts' -and $inputs -notcontains 'src/test/setup.ts') 'Test files were treated as build inputs.'
            Assert-True ((Get-FrontendBuildFingerprint) -eq $baseFingerprint) 'Test files changed the build fingerprint.'
        }
        finally {
            Remove-Item -LiteralPath (Join-Path $script:ClientDir 'src\main.test.ts'), (Join-Path $script:ClientDir 'src\test') -Recurse -Force -ErrorAction SilentlyContinue
        }
    }

    Invoke-TestCase -Name 'frontend dependency stamp tracks package files and is written only after npm ci succeeds' -Test {
        $stampPath = Join-Path $script:ClientDir 'node_modules\.paragraph-dependency-state'
        $argumentsPath = Join-Path $script:FixtureRoot 'npm-arguments.txt'
        New-Item -ItemType Directory -Path (Join-Path $script:ClientDir 'node_modules') -Force | Out-Null

        Write-FakeNpmCommand -Path $script:NpmCmd -RecordPath $argumentsPath -ExitCode 0
        Sync-FrontendDependencies
        Assert-True ((Get-Content -LiteralPath $argumentsPath -Raw).Trim() -eq 'ci') 'Launcher did not invoke npm ci.'
        Assert-True ((Get-Content -LiteralPath $stampPath -Raw).Trim() -eq (Get-FrontendDependencyFingerprint)) 'npm ci did not record the dependency fingerprint.'

        $lockPath = Join-Path $script:ClientDir 'package-lock.json'
        $savedLock = [IO.File]::ReadAllBytes($lockPath)
        try {
            [IO.File]::WriteAllText($lockPath, '{ "lockfileVersion": 3, "packages": {} }', [Text.Encoding]::UTF8)
            Assert-True ((Get-Content -LiteralPath $stampPath -Raw).Trim() -ne (Get-FrontendDependencyFingerprint)) 'A lockfile change did not invalidate the dependency stamp.'
        }
        finally {
            [IO.File]::WriteAllBytes($lockPath, $savedLock)
        }

        Write-FakeNpmCommand -Path $script:NpmCmd -RecordPath $argumentsPath -ExitCode 5
        $failureMessage = $null
        try { Sync-FrontendDependencies }
        catch { $failureMessage = $_.Exception.Message }
        Assert-True ($failureMessage -match 'exit code 5') 'Failed npm ci did not surface its exit code.'
        Assert-True (-not (Test-Path -LiteralPath $stampPath)) 'Failed npm ci left a dependency stamp.'
    }

    Invoke-TestCase -Name 'backend dependencies are ready only while uv reports the environment matches uv.lock' -Test {
        $originalUvExe = $script:UvExe
        $recordPath = Join-Path $script:FixtureRoot 'uv-arguments.txt'
        $script:UvExe = Join-Path $script:FixtureRoot 'uv.cmd'
        try {
            Write-FakeNpmCommand -Path $script:UvExe -RecordPath $recordPath -ExitCode 0
            Assert-True (Test-BackendDependenciesReady) 'A matching environment must be ready.'
            Assert-True ((Get-Content -LiteralPath $recordPath -Raw) -match '--check') 'The readiness check must not modify the environment.'

            Write-FakeNpmCommand -Path $script:UvExe -RecordPath $recordPath -ExitCode 1
            Assert-True (-not (Test-BackendDependenciesReady)) 'An environment older than uv.lock must be repaired.'
        }
        finally { $script:UvExe = $originalUvExe }
    }

    Invoke-TestCase -Name 'Build-Frontend runs npm build, writes a current fingerprint, and removes it after failure' -Test {
        $indexPath = Join-Path $script:FrontendBuildDir 'index.html'
        $fingerprintPath = Join-Path $script:FrontendBuildDir '.paragraph-build-fingerprint'
        $argumentsPath = Join-Path $script:FixtureRoot 'npm-arguments.txt'
        [IO.File]::WriteAllText($indexPath, 'fixture output', [Text.Encoding]::UTF8)

        Write-FakeNpmCommand -Path $script:NpmCmd -RecordPath $argumentsPath -ExitCode 0
        Build-Frontend
        Assert-True ((Get-Content -LiteralPath $argumentsPath -Raw).Trim() -eq 'run build') 'Launcher did not invoke npm run build.'
        Assert-True ((Get-FrontendBuildState).Current) 'Successful build did not write a current fingerprint.'

        Write-FakeNpmCommand -Path $script:NpmCmd -RecordPath $argumentsPath -ExitCode 7
        $failureMessage = $null
        try { Build-Frontend }
        catch { $failureMessage = $_.Exception.Message }
        Assert-True ($failureMessage -match 'Frontend build failed with exit code 7') 'Failed npm build did not surface its exit code.'
        Assert-True (-not (Test-Path -LiteralPath $fingerprintPath)) 'Failed build left a fingerprint that could mark stale output current.'
        Assert-True ((Get-Content -LiteralPath $argumentsPath -Raw).Trim() -eq 'run build') 'Launcher did not invoke npm run build for the failure case.'
    }
}
finally {
    Restore-ProcessEnvironment
    $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    $fixtureRoot = [IO.Path]::GetFullPath($script:FixtureRoot)
    $fixtureName = [IO.Path]::GetFileName($fixtureRoot)
    if (
        $fixtureRoot.StartsWith($tempRoot, [StringComparison]::OrdinalIgnoreCase) -and
        $fixtureName.StartsWith($script:FixturePrefix, [StringComparison]::OrdinalIgnoreCase)
    ) {
        Remove-Item -LiteralPath $fixtureRoot -Recurse -Force -ErrorAction SilentlyContinue
    } else {
        throw "Refusing to remove unexpected test fixture path: $fixtureRoot"
    }
}

if ($script:TestFailures.Count -gt 0) {
    throw ("{0} launcher build fingerprint test(s) failed: {1}" -f $script:TestFailures.Count, ($script:TestFailures -join '; '))
}

Write-Host 'All launcher build fingerprint checks passed.' -ForegroundColor Green

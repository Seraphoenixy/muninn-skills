[CmdletBinding()]
param(
  [switch]$Uninstall,
  [string]$ClaudeSkills = (Join-Path $HOME ".claude\skills"),
  [string]$OpenAiSkills = (Join-Path $HOME ".agents\skills")
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillRoot = Join-Path $RepoRoot "skills"

if (-not (Test-Path -LiteralPath $SkillRoot)) {
  throw "Skill directory not found: $SkillRoot"
}

function Set-SkillLink {
  param(
    [Parameter(Mandatory = $true)][string]$LinkRoot,
    [Parameter(Mandatory = $true)][string]$Name,
    [Parameter(Mandatory = $true)][string]$Target,
    [switch]$Remove
  )

  New-Item -ItemType Directory -Force -Path $LinkRoot | Out-Null
  $link = Join-Path $LinkRoot $Name

  if (Test-Path -LiteralPath $link) {
    $item = Get-Item -LiteralPath $link -Force
    if (-not $item.LinkType) {
      Write-Warning "Skip non-link path: $link"
      return
    }
    Remove-Item -LiteralPath $link -Force
  }

  if ($Remove) {
    Write-Host "Removed $link"
    return
  }

  New-Item -ItemType Junction -Path $link -Target $Target | Out-Null
  Write-Host "Linked $link -> $Target"
}

foreach ($skill in Get-ChildItem -LiteralPath $SkillRoot -Directory) {
  Set-SkillLink -LinkRoot $ClaudeSkills -Name $skill.Name -Target $skill.FullName -Remove:$Uninstall
  Set-SkillLink -LinkRoot $OpenAiSkills -Name $skill.Name -Target $skill.FullName -Remove:$Uninstall
}

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
  Write-Warning "node not found. Ygdria MCP requires Node.js 18 or newer."
}

$ygdriaMcp = Join-Path $env:LOCALAPPDATA "Programs\@ygdriadesktop\resources\mcp\index.js"
if (-not (Test-Path -LiteralPath $ygdriaMcp)) {
  Write-Warning "Ygdria MCP bundle not found at $ygdriaMcp. Set MUNINN_YGDRIA_MCP or pass --mcp-entry."
}

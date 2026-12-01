# Εγκατάσταση AI για το DTF Studio (Ollama + μοντέλο εικόνας για «Πρότεινε ρυθμίσεις»)
# Βρίσκει κάρτα γραφικών (VRAM) και μνήμη (RAM), προτείνει μοντέλο, εγκαθιστά Ollama αν λείπει και κατεβάζει το μοντέλο.
# Παράμετροι: -DryRun (μόνο έλεγχος, τίποτα δεν εγκαθίσταται)  -Auto (χωρίς ερωτήσεις)  -Model <tag> (συγκεκριμένο μοντέλο)
param([switch]$DryRun, [switch]$Auto, [string]$Model = "", [switch]$With9router, [switch]$No9router)
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

# Μοντέλα (από τη βιβλιοθήκη του Ollama, Νοέμβριος 2026). VRAM/RAM = ελάχιστο για άνετη χρήση.
$models = @(
  [pscustomobject]@{N=1; Tag="qwen3-vl:2b";  GB=1.9; Need="CPU, 8 GB RAM ή GPU 3-4 GB"; Note="ελαφρύ, για παλιούς/αδύναμους υπολογιστές"},
  [pscustomobject]@{N=2; Tag="qwen3-vl:4b";  GB=3.3; Need="GPU 4-6 GB ή CPU με 16 GB RAM"; Note="καλή ισορροπία, προτείνεται για laptop"},
  [pscustomobject]@{N=3; Tag="gemma3:4b";    GB=3.4; Need="GPU 4-6 GB ή CPU με 16 GB RAM"; Note="πολύ καλά ελληνικά, εναλλακτικό του 2"},
  [pscustomobject]@{N=4; Tag="qwen3-vl:8b";  GB=6.2; Need="GPU 8 GB (π.χ. RTX 2070/3060)"; Note="προτείνεται: πιο ακριβές, καλό JSON/OCR"},
  [pscustomobject]@{N=5; Tag="qwen2.5vl:7b"; GB=6.0; Need="GPU 8 GB"; Note="το παλιότερο, αν υπάρχει ήδη δεν χρειάζεται άλλο"},
  [pscustomobject]@{N=6; Tag="gemma3:12b";   GB=8.2; Need="GPU 12 GB+ (π.χ. RTX 3060 12GB/4070)"; Note="πιο δυνατό, πολύ καλά ελληνικά"},
  [pscustomobject]@{N=7; Tag="qwen3-vl:32b"; GB=21;  Need="GPU 24 GB (π.χ. RTX 3090/4090)"; Note="το καλύτερο, μόνο για ισχυρούς υπολογιστές"}
)

Write-Host ""
Write-Host "=== Εγκατάσταση AI για το DTF Studio ===" -ForegroundColor Cyan

# --- 1. Τι υπολογιστή έχουμε ---
$ramGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
$gpuName = ""; $vramGB = 0
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($smi) {
  try {
    $line = (& nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits | Select-Object -First 1)
    $parts = $line -split ","
    $gpuName = $parts[0].Trim(); $vramGB = [math]::Round([double]$parts[1].Trim() / 1024)
  } catch {}
}
if (-not $gpuName) {
  $vc = Get-CimInstance Win32_VideoController | Sort-Object AdapterRAM -Descending | Select-Object -First 1
  if ($vc) { $gpuName = $vc.Name + " (όχι NVIDIA: το Ollama θα τρέξει κυρίως στον επεξεργαστή)" }
}
$freeGB = [math]::Round((Get-PSDrive -Name ($env:USERPROFILE.Substring(0,1))).Free / 1GB)
Write-Host ("Μνήμη RAM:          {0} GB" -f $ramGB)
Write-Host ("Κάρτα γραφικών:     {0}" -f ($(if ($gpuName) { $gpuName } else { "δεν βρέθηκε" })))
Write-Host ("Μνήμη κάρτας VRAM:  {0} GB" -f $vramGB)
Write-Host ("Ελεύθερος δίσκος:   {0} GB" -f $freeGB)

# --- 2. Πρόταση μοντέλου ---
if     ($vramGB -ge 24) { $rec = "qwen3-vl:32b" }
elseif ($vramGB -ge 12) { $rec = "gemma3:12b" }
elseif ($vramGB -ge 8)  { $rec = "qwen3-vl:8b" }
elseif ($vramGB -ge 4)  { $rec = "qwen3-vl:4b" }
elseif ($ramGB -ge 16)  { $rec = "qwen3-vl:4b" }
else                    { $rec = "qwen3-vl:2b" }
Write-Host ""
Write-Host "Διαθέσιμα μοντέλα:" -ForegroundColor Cyan
foreach ($m in $models) {
  $mark = if ($m.Tag -eq $rec) { " <- ΠΡΟΤΕΙΝΕΤΑΙ" } else { "" }
  Write-Host ("  {0}. {1,-14} {2,5} GB  {3}  ({4}){5}" -f $m.N, $m.Tag, $m.GB, $m.Need, $m.Note, $mark)
}
if ($vramGB -lt 4) { Write-Host "  Χωρίς κατάλληλη κάρτα γραφικών η πρόταση θέλει ~30-90 δευτερόλεπτα ανά εικόνα." -ForegroundColor Yellow }

$choice = $rec
if ($Model) { $choice = $Model }
elseif (-not $Auto -and -not $DryRun) {
  $ans = Read-Host "Enter = προτεινόμενο ($rec), ή γράψε αριθμό 1-7"
  if ($ans -match '^[1-7]$') { $choice = ($models | Where-Object { $_.N -eq [int]$ans }).Tag }
}
$sel = $models | Where-Object { $_.Tag -eq $choice }
Write-Host ""
Write-Host ("Επιλογή: {0}" -f $choice) -ForegroundColor Green
if ($sel -and $freeGB -lt ($sel.GB + 2)) { Write-Host ("Προσοχή: θέλει ~{0} GB ελεύθερο δίσκο, έχεις {1} GB." -f ($sel.GB + 2), $freeGB) -ForegroundColor Yellow }

# --- 3. Ollama ---
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollama) {
  $p = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
  if (Test-Path $p) { $ollama = Get-Item $p }
}
if ($ollama) {
  Write-Host ("Ollama: εγκατεστημένο ({0})" -f (& $ollama.Source --version 2>$null | Select-Object -First 1))
} elseif ($DryRun) {
  Write-Host "Ollama: δεν βρέθηκε (θα εγκατασταθεί)" -ForegroundColor Yellow
} else {
  Write-Host "Ollama: δεν βρέθηκε. Εγκατάσταση..." -ForegroundColor Yellow
  $winget = Get-Command winget -ErrorAction SilentlyContinue
  if ($winget) {
    & winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
  } else {
    Write-Host "Δεν υπάρχει winget. Άνοιγμα της σελίδας λήψης: εγκατέστησε το Ollama και ξανατρέξε αυτό το αρχείο." -ForegroundColor Yellow
    Start-Process "https://ollama.com/download/windows"; exit 1
  }
  $p = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
  if (Test-Path $p) { $ollama = Get-Item $p } else { $ollama = Get-Command ollama -ErrorAction SilentlyContinue }
  if (-not $ollama) { Write-Host "Η εγκατάσταση δεν ολοκληρώθηκε. Άνοιξε ξανά αυτό το αρχείο μετά από επανεκκίνηση." -ForegroundColor Red; exit 1 }
}
$exe = if ($ollama.Source) { $ollama.Source } else { $ollama.FullName }

if ($DryRun) {
  $have = ""
  try { $have = ((Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 3).models | ForEach-Object { $_.name }) -join ", " } catch {}
  Write-Host ("Ήδη εγκατεστημένα μοντέλα: {0}" -f ($(if ($have) { $have } else { "κανένα / το Ollama δεν τρέχει" })))
  $nodeV = ""; try { $nodeV = (& node --version) 2>$null } catch {}
  $r9 = Get-Command 9router -ErrorAction SilentlyContinue
  Write-Host ("Node.js: {0} · 9router: {1}" -f ($(if ($nodeV) { $nodeV } else { "δεν βρέθηκε" })), ($(if ($r9) { "εγκατεστημένο" } else { "δεν βρέθηκε (προαιρετικό)" })))
  Write-Host "(Δοκιμαστική εκτέλεση: τίποτα δεν εγκαταστάθηκε.)" -ForegroundColor Cyan
  exit 0
}

# --- 4. Το Ollama να τρέχει, μετά λήψη του μοντέλου ---
try { Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 | Out-Null }
catch { Start-Process $exe -ArgumentList "serve" -WindowStyle Hidden; Start-Sleep -Seconds 4 }
Write-Host ("Λήψη μοντέλου {0} (μία φορά, μπορεί να πάρει λίγα λεπτά)..." -f $choice) -ForegroundColor Cyan
& $exe pull $choice
if ($LASTEXITCODE -ne 0) { Write-Host "Η λήψη απέτυχε. Έλεγξε τη σύνδεση και ξανατρέξε." -ForegroundColor Red; exit 1 }

# --- 5. 9router (προαιρετικό): βοηθός μέσω Claude / Gemini / GLM κ.ά. ---
$want9 = [bool]$With9router
if (-not $With9router -and -not $No9router -and -not $Auto) {
  Write-Host ""
  Write-Host "9router: τοπικός «δρομολογητής» που στέλνει τις ερωτήσεις του AI σε δυνατότερα μοντέλα" -ForegroundColor Cyan
  Write-Host "(Claude, Gemini, GLM κ.ά., με τους δικούς σου λογαριασμούς). Ερωτήσεις/εικόνες πάνε σε αυτόν τον πάροχο."
  $a9 = Read-Host "Να εγκατασταθεί και το 9router; (ν/Ο)"
  $want9 = $a9 -match '^[νΝyY]'
}
$use = "ollama"
if ($want9) {
  $nodeOk = $false
  try { $v = ((& node --version) -replace 'v', '').Split('.'); $nodeOk = ([int]$v[0] -gt 20) -or (([int]$v[0] -eq 20) -and ([int]$v[1] -ge 18)) } catch {}
  if (-not $nodeOk) {
    Write-Host "Χρειάζεται Node.js 20.18+ (εγκατάσταση LTS)..." -ForegroundColor Yellow
    & winget install --id OpenJS.NodeJS.LTS -e --accept-source-agreements --accept-package-agreements
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
  }
  Write-Host "Εγκατάσταση 9router (npm install -g 9router)..." -ForegroundColor Cyan
  & npm install -g 9router
  if ($LASTEXITCODE -eq 0) {
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c 9router" -WindowStyle Minimized
    Start-Sleep -Seconds 6
    Start-Process "http://localhost:20128/dashboard"
    Write-Host "Το 9router ξεκίνησε. Στον πίνακα (άνοιξε στον browser): σύνδεσε πάροχο (π.χ. Claude, Gemini, GLM)" -ForegroundColor Green
    Write-Host "και φτιάξε κλειδί (API keys). Αρχικός κωδικός πίνακα: 123456 - άλλαξέ τον."
    Write-Host "Για να ξεκινάει ξανά μετά από επανεκκίνηση: γράψε 9router σε γραμμή εντολών."
    if (-not $Auto) {
      $u = Read-Host "Ποιο AI να χρησιμοποιεί το DTF Studio; 1 = Ollama (τοπικά), 2 = 9router [1]"
      if ($u -eq "2") { $use = "9router" }
    }
  } else {
    Write-Host "Η εγκατάσταση του 9router απέτυχε. Το Ollama δουλεύει κανονικά." -ForegroundColor Yellow
  }
}

# --- 6. Ρύθμιση για το DTF Studio (ίδια μορφή με το ai_suggest.py: source, url, key, model) ---
$dir = Join-Path $env:APPDATA "DTF_Studio"; New-Item -ItemType Directory -Force $dir | Out-Null
$file = Join-Path $dir "ai.json"
if ($use -eq "9router") {
  $key = ""; $m9 = ""
  if (Test-Path $file) { try { $old = Get-Content $file -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($old.source -eq "9router") { $key = [string]$old.key; $m9 = [string]$old.model } } catch {} }
  $cfg = [ordered]@{ source = "9router"; url = "http://localhost:20128/v1"; key = $key; model = $m9 } | ConvertTo-Json
  $msg = "Έτοιμο. AI: 9router. Στο DTF Studio: Ρυθμίσεις → Ρυθμίσεις AI… → βάλε το κλειδί από τον πίνακα και διάλεξε μοντέλο."
} else {
  $cfg = [ordered]@{ source = "ollama"; url = "http://127.0.0.1:11434/v1"; key = ""; model = $choice } | ConvertTo-Json
  $msg = ("Έτοιμο. AI: Ollama με το {0}." -f $choice)
}
[IO.File]::WriteAllText($file, $cfg, (New-Object Text.UTF8Encoding($false)))
Write-Host $msg -ForegroundColor Green
Write-Host ("Ρύθμιση: {0}" -f $file)

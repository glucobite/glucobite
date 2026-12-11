#Requires -Version 5.1
<#
.SYNOPSIS
    GlucoBite Open - sestaveni APK s prubehem v procentech (BFU).

.DESCRIPTION
    Dela presne to, co krok 7 navodu glucobite.app/navody/sestaveni-apk (Sestavte aplikaci):
        cd mobile
        flutter pub get --enforce-lockfile
        flutter build apk --release --dart-define-from-file=../glucobite.config.json
    jen navic ukazuje, ze se neco deje:
      - pruh prubehu nahore v okne (Write-Progress) a kazdou minutu radek
        "... 4 min, asi 37 %";
      - procenta = hotove ulohy Gradlu / ocekavany pocet uloh. Pri prvnim
        sestaveni je pocet jen odhad (proto "asi" a max 99 % do konce);
        po uspechu si skript skutecny pocet zapamatuje a priste je presnejsi;
      - dulezite radky (ID aplikace, chyby, "Built ...") vypise normalne.
    Cely vypis jde do mobile\build\sestav-apk.log (kdyz se neco nepovede).

    !! TENHLE SOUBOR JE ZAMERNE CELY V ASCII (PowerShell 5.1 cte .ps1 jako ANSI). !!

    CO SKRIPT NIKDY NEDELA:
      - nesaha na git, server, klic ani key.properties (jen overi, ze existuji)
      - nic neposila ven
      - nemeni soubory v repu

    -Verze sestava-X.Y.Z (S5, majitel 25. 11. 2026 "jo hned"): pred sestavenim prepne kod na
    znacku vydani (git fetch --tags + git checkout, stejne jako navod rucne) a pak spusti
    sestaveni UZ Z NOVE VERZE tohoto skriptu. Zmenene soubory v gitu => STOP (nic neprepne).
    Hlidani ID aplikace (kazde sestaveni): skript si pamatuje ID z minuleho uspesneho
    sestaveni (%LOCALAPPDATA%\GlucoBite\apk-id-aplikace.txt). Jine ID = nova APK se pres
    aplikaci v telefonu NEnainstaluje => vyrazne POZOR a navratovy kod 2.

    -Kontrola (S2, majitel 25. 11. 2026 "jednoznacne ano"): jen prohledne pocitac pred sestavenim
    (Windows, misto na disku, RAM, Flutter 3.44.1, Java 21, Android SDK, diakritika v ceste,
    glucobite.config.json, key.properties - jen JESTLI jsou) a rekne, co chybi. Nic nestavi,
    nic nemeni, nic neposila. Kod 0 = muzete stavet, 1 = neco chybi (radky STOP).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\sestav-apk.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\sestav-apk.ps1 -Kontrola

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\sestav-apk.ps1 -Verze sestava-1.0.0
#>
[CmdletBinding()]
param(
    # Ocekavany pocet uloh Gradlu pri prvnim sestaveni (VM 13. 11. 2026: 1150-1152 uloh).
    [int]$OdhadUloh = 1150,
    # Znacka vydani (sestava-X.Y.Z) - pred sestavenim na ni prepne kod (S5, 25. 11. 2026).
    [string]$Verze = '',
    # Jen kontrola pocitace pred sestavenim, nic nestavi (S2, 25. 11. 2026).
    [switch]$Kontrola,
    # Jen pro testy: nacte funkce a skonci (nic nespousti).
    [switch]$JenFunkce
)

$ErrorActionPreference = 'Stop'

function Ok   ($t) { Write-Host "  OK $t" -ForegroundColor Green }
function Warn ($t) { Write-Host "  !! $t" -ForegroundColor Yellow }
function Say  ($t) { Write-Host "     $t" }
function Die  ($t) { Write-Host "  STOP $t" -ForegroundColor Red; exit 1 }

# ID aplikace z minuleho uspesneho sestaveni => 'nove' | 'stejne' | 'zmena' (S5, 25. 11. 2026).
function Porovnej-IdAplikace ([string]$Id, [string]$Soubor) {
    if (-not $Id) { return 'nezjisteno' }
    if (-not (Test-Path $Soubor)) { return 'nove' }
    $drive = "$(Get-Content $Soubor -TotalCount 1)".Trim()
    if (-not $drive) { return 'nove' }
    if ($drive -eq $Id) { return 'stejne' }
    return 'zmena'
}

function Test-TvarVerze ([string]$V) { return ($V -match '^sestava-\d+\.\d+\.\d+$') }

# Prepnuti kodu na znacku vydani. Vraci $true = prepnuto. Pri chybe Die (nic neprepnuto).
function Prepni-NaVerzi ([string]$RepoDir, [string]$V) {
    if (-not (Test-TvarVerze $V)) { Die "-Verze ma tvar sestava-X.Y.Z (napr. sestava-1.0.0) - znacku najdete na glucobite.app/vydani." }
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Die "Prikaz git neznam - navod glucobite.app/navody/sestaveni-apk, krok 4 (Stahnete kod)." }
    $puvodni = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    Push-Location $RepoDir
    try {
        $zmeny = & git status --porcelain --untracked-files=no 2>&1
        if ($LASTEXITCODE -ne 0) { Die "Slozka $RepoDir neni stazeny kod GlucoBite (git status selhal)." }
        if ("$zmeny".Trim()) {
            Say ($zmeny -join "`n     ")
            Die "V kodu jsou zmenene soubory (vypis vys). Nic jsem neprepnul. Caste je pubspec.lock: git checkout -- mobile/pubspec.lock a znovu."
        }
        Say "Stahuji seznam vydani (git fetch --tags) ..."
        & git fetch --tags --quiet 2>&1 | ForEach-Object { Say "$_" }
        if ($LASTEXITCODE -ne 0) { Die "git fetch --tags se nepovedl (internet?). Nic jsem neprepnul." }
        & git rev-parse -q --verify "refs/tags/$V" 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { Die "Znacka $V neexistuje. Seznam: git tag --list sestava-*  (nebo glucobite.app/vydani). Nic jsem neprepnul." }
        & git -c advice.detachedHead=false checkout --quiet $V 2>&1 | ForEach-Object { Say "$_" }
        if ($LASTEXITCODE -ne 0) { Die "git checkout $V se nepovedl (vypis vys). Nic dalsiho jsem nezmenil." }
        $kde = "$(& git describe --tags --always 2>&1)".Trim()
        Ok "kod prepnut na $V (git describe: $kde)"
        Say "Kod zustane na teto znacce. Zpet na nejnovejsi vyvojovy kod: git checkout main"
    } finally {
        Pop-Location
        $ErrorActionPreference = $puvodni
    }
    return $true
}

# --- S2 -Kontrola: hodnoceni jednotlivych bodu => 'ok' | 'pozor' | 'stop' (testovatelne bez pocitace) ---
$FlutterVerze = '3.44.1'
$JavaVerze = 21

function Hodnot-Misto ([double]$VolnoGb) {
    if ($VolnoGb -lt 10) { return 'stop' }
    if ($VolnoGb -lt 50) { return 'pozor' }
    return 'ok'
}

function Hodnot-Ram ([double]$RamGb) {
    # 8 GB "fyzicky" Windows hlasi jako ~7,8 GB
    if ($RamGb -lt 7.5) { return 'pozor' }
    return 'ok'
}

function Hodnot-Flutter ([string]$Text) {
    if (-not $Text) { return 'stop' }
    if ($Text -match "Flutter\s+$([regex]::Escape($FlutterVerze))(\s|$)") { return 'ok' }
    return 'stop'
}

function Verze-Javy ([string]$Text) {
    if ($Text -match 'version "1\.(\d+)') { return [int]$Matches[1] }
    if ($Text -match 'version "(\d+)') { return [int]$Matches[1] }
    # flutter doctor -v: "Java version OpenJDK Runtime Environment (build 21.0.10+...)"
    if ($Text -match 'Java version .*\(build (\d+)') { return [int]$Matches[1] }
    return 0
}

function Hodnot-Java ([string]$Text) {
    if ((Verze-Javy $Text) -eq $JavaVerze) { return 'ok' }
    return 'stop'
}

function Ma-Divne-Znaky ([string]$Cesta) { return ($Cesta -match '[^\x21-\x7E]') }

function Vypis-Bod ([string]$Stav, [string]$Co, [string]$Rada) {
    switch ($Stav) {
        'ok'    { Ok $Co }
        'pozor' { Warn $Co; if ($Rada) { Say "   -> $Rada" } }
        default { Write-Host "  STOP $Co" -ForegroundColor Red; if ($Rada) { Say "   -> $Rada" } }
    }
}

function Spust-Kontrolu ([string]$RepoDir) {
    $N = 'navod glucobite.app/navody/sestaveni-apk'
    $vysledky = @()
    Write-Host ""
    Write-Host "== GlucoBite - kontrola pocitace pred sestavenim APK (nic nestavi, nic nemeni) ==" -ForegroundColor Cyan

    $os = [Environment]::OSVersion.Version
    $s = if ($os.Major -eq 10) { 'ok' } else { 'pozor' }
    Vypis-Bod $s "Windows $($os.Major).$($os.Minor) (build $($os.Build))" "navod je vyzkouseny na Windows 10 / 11"
    $vysledky += $s

    try {
        $disk = Get-PSDrive -Name ((Resolve-Path $RepoDir).Drive.Name) -ErrorAction Stop
        $volno = [math]::Round($disk.Free / 1GB, 1)
        $s = Hodnot-Misto $volno
        Vypis-Bod $s "volne misto na disku $($disk.Name): $volno GB" "od nuly je potreba asi 50 GB (nastroje + sestaveni), samotne sestaveni aspon 10 GB"
    } catch { $s = 'pozor'; Vypis-Bod $s "volne misto na disku nezjisteno" "" }
    $vysledky += $s

    try {
        $ram = [math]::Round((Get-CimInstance Win32_ComputerSystem -ErrorAction Stop).TotalPhysicalMemory / 1GB, 1)
        $s = Hodnot-Ram $ram
        Vypis-Bod $s "pamet RAM: $ram GB" "s mene nez 8 GB muze sestaveni spadnout (Out of Memory); zavrete prohlizec a jine programy"
    } catch { $s = 'pozor'; Vypis-Bod $s "pamet RAM nezjistena" "" }
    $vysledky += $s

    $puvodni = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        if (Get-Command flutter -ErrorAction SilentlyContinue) {
            Say "zjistuji verzi Flutteru (flutter --version, nekolik sekund) ..."
            $fv = (& flutter --version 2>&1 | Select-Object -First 1) -join ''
            if (-not "$fv".Trim()) { Start-Sleep -Seconds 2; $fv = (& flutter --version 2>&1 | Select-Object -First 1) -join '' }
            $s = Hodnot-Flutter "$fv"
            Vypis-Bod $s "Flutter: $("$fv".Trim())" "potrebna je presne verze $FlutterVerze - $N, krok 2"
        } else {
            $s = 'stop'; Vypis-Bod $s "prikaz flutter neznam" "$N, krok 2 (Flutter a Path)"
        }
        $vysledky += $s

        # Rozhoduje Java, kterou pouzije FLUTTER (flutter config --jdk-dir, jinak JBR z Android Studia, jinak
        # JAVA_HOME / Path) - ne prvni java v Path (PC majitele 25. 11. 2026: v Path Java 25, Flutter bere JBR 21).
        $javy = @()
        $doctorJava = ''
        $script:doctorSdk = ''
        if (Get-Command flutter -ErrorAction SilentlyContinue) {
            Say "zjistuji, kterou Javu pouzije Flutter (flutter doctor -v, asi 10 s) ..."
            $dv = (& flutter doctor -v 2>&1 | Out-String) -split "`n"
            $bin = $dv | Where-Object { $_ -match 'Java binary at:\s*(.+)$' } | Select-Object -First 1
            $ver = $dv | Where-Object { $_ -match 'Java version ' } | Select-Object -First 1
            $sdkRadek = $dv | Where-Object { $_ -match 'Android SDK at\s+(.+)$' } | Select-Object -First 1
            if ($sdkRadek -and "$sdkRadek" -match 'Android SDK at\s+(.+)$') { $script:doctorSdk = $Matches[1].Trim() }
            if ($ver) {
                $doctorJava = "$ver"
                $s = Hodnot-Java "$ver"
                $kde = if ($bin -and "$bin" -match 'Java binary at:\s*(.+)$') { $Matches[1].Trim() } else { 'flutter doctor' }
                Vypis-Bod $s "Java $(Verze-Javy "$ver") - ta, kterou pouzije Flutter ($kde)" "potrebna je Java $JavaVerze (Java 25 z adoptium.net / noveho Android Studia sestaveni shodi); nastaveni: flutter config --jdk-dir=<slozka JDK 21> - $N, krok 3"
                $vysledky += $s
            }
        }
        if (-not $doctorJava -and $env:JAVA_HOME) { $javy += @{ Kde = "JAVA_HOME ($env:JAVA_HOME)"; Exe = (Join-Path $env:JAVA_HOME 'bin\java.exe') } }
        if (-not $doctorJava -and (Get-Command java -ErrorAction SilentlyContinue)) { $javy += @{ Kde = 'java v Path'; Exe = 'java' } }
        if (-not $doctorJava -and $javy.Count -eq 0) {
            $s = 'stop'; Vypis-Bod $s "Java nenalezena (ani JAVA_HOME, ani java v Path)" "$N, krok 3 (Java $JavaVerze)"
            $vysledky += $s
        }
        foreach ($j in $javy) {
            $jt = (& $j.Exe -version 2>&1 | Select-Object -First 1) -join ''
            $s = Hodnot-Java "$jt"
            $kolik = Verze-Javy "$jt"
            Vypis-Bod $s "Java $kolik - $($j.Kde)" "potrebna je Java $JavaVerze (Java 25 z adoptium.net / noveho Android Studia sestaveni shodi) - $N, krok 3"
            $vysledky += $s
        }
    } finally { $ErrorActionPreference = $puvodni }

    $sdk = @($script:doctorSdk, $env:ANDROID_HOME, $env:ANDROID_SDK_ROOT, (Join-Path $env:LOCALAPPDATA 'Android\Sdk')) |
        Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if ($sdk) {
        $cmd = Test-Path (Join-Path $sdk 'cmdline-tools\latest')
        $s = if ($cmd) { 'ok' } else { 'pozor' }
        Vypis-Bod $s "Android SDK: $(if ($cmd) { 'je, vcetne Command-line Tools' } else { 'je, ale CHYBI Command-line Tools (latest)' })" "$N, krok 3 (SDK Manager -> SDK Tools -> Command-line Tools (latest))"
    } else {
        $s = 'stop'; Vypis-Bod $s "Android SDK nenalezeno" "$N, krok 3 (Android Studio, pruvodce Standard)"
    }
    $vysledky += $s

    if (Ma-Divne-Znaky $env:USERPROFILE) {
        $s = if ($env:PUB_CACHE -and -not (Ma-Divne-Znaky $env:PUB_CACHE)) { 'ok' } else { 'stop' }
        Vypis-Bod $s "cesta profilu ma diakritiku nebo mezeru$(if ($s -eq 'ok') { ', PUB_CACHE je mimo profil' })" "nastavte PUB_CACHE mimo profil (napr. C:\pub-cache) - poznamka 'Uzivatelske jmeno s diakritikou' v navodu"
    } else { $s = 'ok'; Vypis-Bod $s "cesta profilu bez diakritiky a mezer" "" }
    $vysledky += $s

    $s = if (Ma-Divne-Znaky $RepoDir) { 'pozor' } else { 'ok' }
    Vypis-Bod $s "slozka s kodem: $RepoDir" "diakritika nebo mezera v ceste muze sestaveni shodit - kod dejte treba do C:\glucobite"
    $vysledky += $s

    $s = if (Test-Path (Join-Path $RepoDir 'glucobite.config.json')) { 'ok' } else { 'stop' }
    Vypis-Bod $s "glucobite.config.json (adresa serveru)$(if ($s -eq 'stop') { ' chybi' })" "$N, krok 5 (Adresa serveru)"
    $vysledky += $s

    $s = if (Test-Path (Join-Path $RepoDir 'mobile\android\key.properties')) { 'ok' } else { 'stop' }
    Vypis-Bod $s "razitko: mobile\android\key.properties$(if ($s -eq 'stop') { ' chybi' }) (obsah necte)" "$N, krok 6 (Razitko)"
    $vysledky += $s

    $stop = @($vysledky | Where-Object { $_ -eq 'stop' }).Count
    $pozor = @($vysledky | Where-Object { $_ -eq 'pozor' }).Count
    Write-Host ""
    if ($stop -eq 0) {
        Ok "Souhrn: muzete stavet ($pozor upozorneni). Sestaveni: powershell -ExecutionPolicy Bypass -File .\scripts\sestav-apk.ps1"
        return 0
    }
    Write-Host "  STOP Souhrn: $stop vec(i) chybi, $pozor upozorneni - opravte radky STOP podle navodu a spustte kontrolu znovu." -ForegroundColor Red
    return 1
}

if ($JenFunkce) { return }

$Repo   = Split-Path -Parent $PSScriptRoot
$Mobile = Join-Path $Repo 'mobile'
if (-not (Test-Path (Join-Path $Mobile 'pubspec.yaml'))) { Die "Nenasel jsem slozku mobile v $Repo." }

Write-Host ""
Write-Host "== GlucoBite - sestaveni APK ==" -ForegroundColor Cyan

if ($Kontrola) {
    $k = Spust-Kontrolu $Repo
    exit $k
}

if ($Verze) {
    Prepni-NaVerzi $Repo $Verze | Out-Null
    # Dal uz NOVA verze tohoto skriptu (bezici kopie je ze stare verze kodu).
    $novy = Join-Path $Repo 'scripts\sestav-apk.ps1'
    Say "Spoustim sestaveni z verze $Verze ..."
    & $novy -OdhadUloh $OdhadUloh
    $kodSestaveni = $LASTEXITCODE
    # VM 25. 11. (PN-08): rada z prepnuti behem sestaveni odjede z obrazovky => zopakovat na konci.
    Write-Host ""
    Say "Kod je porad na znacce $Verze. Zpet na nejnovejsi vyvojovy kod: git checkout main"
    exit $kodSestaveni
}

# --- kontroly pred startem (bez cteni tajemstvi) ---
if (-not (Get-Command flutter -ErrorAction SilentlyContinue)) { Die "Prikaz flutter neznam - navod glucobite.app/navody/sestaveni-apk, krok 2 (Flutter a Path)." }
if (-not (Test-Path (Join-Path $Repo 'glucobite.config.json'))) { Die "Chybi glucobite.config.json v koreni repa - navod glucobite.app/navody/sestaveni-apk, krok 5 (Adresa serveru)." }
if (-not (Test-Path (Join-Path $Mobile 'android\key.properties'))) { Die "Chybi mobile\android\key.properties - navod glucobite.app/navody/sestaveni-apk, krok 6 (Razitko)." }
Ok "flutter, glucobite.config.json, key.properties"

$profil = $env:USERPROFILE
if ($profil -match '[^\x21-\x7E]') {
    Warn "Cesta vaseho profilu obsahuje diakritiku nebo mezeru."
    if (-not $env:PUB_CACHE -or $env:PUB_CACHE -match '[^\x21-\x7E]') {
        Die "Nastavte PUB_CACHE mimo profil (napr. C:\pub-cache) - poznamka 'Uzivatelske jmeno s diakritikou' v navodu."
    }
    Ok "PUB_CACHE je mimo profil"
}

# --- misto na disku (VM 25. 11. 2026: plny disk shodil sestaveni syrovou vyjimkou PowerShellu) ---
try {
    $volnoGb = [math]::Round((Get-PSDrive -Name ((Resolve-Path $Repo).Drive.Name) -ErrorAction Stop).Free / 1GB, 1)
    if ((Hodnot-Misto $volnoGb) -eq 'stop') {
        Die "Na disku je jen $volnoGb GB volnych - sestaveni potrebuje aspon 10 GB. Uvolnete misto (Vyprazdnit kos, Vycisteni disku) a spustte znovu."
    }
    Ok "volne misto: $volnoGb GB"
} catch { Warn "volne misto na disku nezjisteno - pokracuji" }

# --- ocekavany pocet uloh ---
$PametDir = Join-Path $env:LOCALAPPDATA 'GlucoBite'
$PametSoubor = Join-Path $PametDir 'apk-pocet-uloh.txt'
$celkem = $OdhadUloh
$presne = $false
if (Test-Path $PametSoubor) {
    $n = 0
    if ([int]::TryParse((Get-Content $PametSoubor -TotalCount 1), [ref]$n) -and $n -gt 50) { $celkem = $n; $presne = $true }
}

# VM 13. 11. 2026: Add-Content + Write-Progress u KAZDEHO radku (vypis -v ma desitky tisic radku)
# zdrzovaly - skript skoncil za 39 min, APK bylo hotove za 11. Proto: jeden StreamWriter (FileShare.Read,
# log jde cist i za behu), Write-Progress nejvys 2x za sekundu, cas ze Stopwatch.
$Log = Join-Path $Mobile 'build\sestav-apk.log'
New-Item -ItemType Directory -Force (Split-Path $Log) | Out-Null
$fs = [IO.File]::Open($Log, [IO.FileMode]::Create, [IO.FileAccess]::Write, [IO.FileShare]::ReadWrite)
$script:pis = New-Object IO.StreamWriter($fs, (New-Object Text.UTF8Encoding($false)))
$script:pis.AutoFlush = $false
$script:pis.WriteLine("GlucoBite sestav-apk.log $(Get-Date -Format s)")

# Flutter pise UTF-8 (napr. znak u "Built"); bez tohoto ho PS 5.1 zobrazi jako nesmysl.
try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding($false) } catch { }

function Bez-Predpony ([string]$r) { return ($r -replace '^\[[^\]]*\]\s*', '' -replace '^[^\w\[]+\s*', '') }

Push-Location $Mobile
# PS 5.1: s 'Stop' by prvni radek stderr z flutteru (2>&1) shodil skript.
$ErrorActionPreference = 'Continue'
try {
    Write-Host ""
    Write-Host "[1/2] flutter pub get (asi minuta)" -ForegroundColor Cyan
    & flutter pub get --enforce-lockfile 2>&1 | ForEach-Object { $script:pis.WriteLine("$_") }
    $script:pis.Flush()
    if ($LASTEXITCODE -ne 0) { Die "flutter pub get skoncil chybou - konec souboru $Log" }
    Ok "knihovny stazene"

    Write-Host ""
    Write-Host "[2/2] flutter build apk - prvni sestaveni trva 10-30 minut, dalsi asi 5." -ForegroundColor Cyan
    Say "Okno nezavirejte. Prubeh je v pruhu nahore a kazdou minutu tady."
    $script:hodiny = [Diagnostics.Stopwatch]::StartNew()
    $script:hotovo = 0
    $script:posledniMinuta = 0
    $script:posledniPruh = -1000
    $script:ukazDalsi = 0
    $script:faze = 'Gradle se pripravuje (poprve stahuje nastroje)'
    $script:built = $false
    $script:idAplikace = ''

    & flutter build apk --release --dart-define-from-file=../glucobite.config.json -v 2>&1 | ForEach-Object {
        $r = "$_"
        $script:pis.WriteLine($r)
        if ($r.Contains('> Task :')) {
            $script:hotovo++
            if ($r -match '> Task :(\S+)') { $script:faze = $Matches[1] }
        } elseif ($script:ukazDalsi -gt 0) {
            # radky po "What went wrong" = skutecna pricina (napr. sit)
            $t = Bez-Predpony $r
            if ($t.Trim()) { Write-Host "     $t" -ForegroundColor Red; $script:ukazDalsi-- }
        } elseif ($r -match 'Installing (NDK|CMake|Build-Tools|Android SDK Platform)') {
            $script:faze = 'stahuji se nastroje Androidu'
            Say (Bez-Predpony $r)
        } elseif ($r -match 'GlucoBite: ID aplikace|RUN9-APP-ID') {
            Write-Host (Bez-Predpony $r)
            if ($r -match 'GlucoBite: ID aplikace (\S+)') { $script:idAplikace = $Matches[1] }
        } elseif ($r -match 'What went wrong') {
            Write-Host (Bez-Predpony $r) -ForegroundColor Red
            $script:ukazDalsi = 3
        } elseif ($r -match 'BUILD FAILED') {
            Write-Host (Bez-Predpony $r) -ForegroundColor Red
            Warn "Kdyz okno dal pokracuje, Flutter to zkousi znovu - pockejte. Konci-li STOP, zkontrolujte internet a spustte skript znovu."
        } elseif ($r -match 'Built build') {
            $script:built = $true
            Write-Host (Bez-Predpony $r) -ForegroundColor Green
        }

        $ms = $script:hodiny.ElapsedMilliseconds
        if ($ms - $script:posledniPruh -ge 500) {
            $script:posledniPruh = $ms
            $min = [int][math]::Floor($ms / 60000)
            $pct = [int][math]::Min(99, [math]::Floor(100 * $script:hotovo / [math]::Max(1, $celkem)))
            $kolik = if ($presne) { "$pct %" } else { "asi $pct %" }
            Write-Progress -Activity "Sestavuji APK" -Status "$kolik  ($($script:hotovo) uloh, $min min)  $($script:faze)" -PercentComplete $pct
            if ($min -gt $script:posledniMinuta) {
                $script:posledniMinuta = $min
                Say "... $min min, $kolik"
                $script:pis.Flush()
            }
        }
    }
    $kod = $LASTEXITCODE
    Write-Progress -Activity "Sestavuji APK" -Completed
    $script:pis.Flush()

    if ($kod -ne 0 -or -not $script:built) { Die "Sestaveni se nepovedlo - cely vypis: $Log (Caste chyby v navodu)." }

    if ($script:hotovo -gt 50) {
        New-Item -ItemType Directory -Force $PametDir | Out-Null
        Set-Content -Path $PametSoubor -Value $script:hotovo -Encoding ASCII
    }
    $min = [int][math]::Round($script:hodiny.Elapsed.TotalMinutes)
    Write-Host ""
    Ok "HOTOVO za $min min: mobile\build\app\outputs\flutter-apk\app-release.apk"
    $IdSoubor = Join-Path $PametDir 'apk-id-aplikace.txt'
    $idStav = Porovnej-IdAplikace $script:idAplikace $IdSoubor
    if ($idStav -eq 'zmena') {
        $drive = "$(Get-Content $IdSoubor -TotalCount 1)".Trim()
        Write-Host ""
        Warn "POZOR: ID aplikace se zmenilo - minule $drive, ted $($script:idAplikace)."
        Warn "Tahle APK se pres aplikaci v telefonu NEnainstaluje (Android ji odmitne jako jinou aplikaci)."
        Warn "Pricina: jine razitko (podpisovy klic) nebo jine GB_APPLICATION_ID v glucobite.config.json."
        Warn "Aplikaci v telefonu NEodinstalovavejte (smazala by data v telefonu) - vratte puvodni razitko /"
        Warn "konfiguraci a sestavte znovu. Navod glucobite.app/navody/sestaveni-apk, Caste chyby."
        exit 2
    }
    if ($idStav -eq 'nove' -or $idStav -eq 'stejne') {
        New-Item -ItemType Directory -Force $PametDir | Out-Null
        Set-Content -Path $IdSoubor -Value $script:idAplikace -Encoding ASCII
        if ($idStav -eq 'stejne') { Ok "ID aplikace stejne jako minule ($($script:idAplikace)) - nainstaluje se pres stavajici" }
    }
    Say "Dalsi krok: navod glucobite.app/navody/sestaveni-apk, krok 8 (Nahrajte do telefonu)."
} catch [System.IO.IOException] {
    Write-Host "  STOP Zapis na disk se nepovedl: $($_.Exception.Message)" -ForegroundColor Red
    Say "Nejcasteji dosel disk - uvolnete misto (aspon 10 GB) a spustte znovu. Kontrola: sestav-apk.ps1 -Kontrola"
    exit 1
} finally {
    try { $script:pis.Dispose() } catch { }
    Pop-Location
}

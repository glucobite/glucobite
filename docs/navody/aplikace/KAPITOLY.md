# 🗂️ Kapitoly návodu k aplikaci GlucoBite

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
>
> Kódy: kapitola `ANN`, krok `ANN-Kn` (stejný kód je v názvu snímku `obrazky/NN-ANN-Kn….png`).
> Snímky z verze aplikace `1.46.0` (kapitoly 01, 12, 13/14 a nové snímky 06, 08, 09; přefoceno 12.–13. 11. 2026; 13. 11. 2026 dopoledne znovu 28 snímků nad buildem z `9e87a7f90` — texty průvodce „Menu → …“, žlutý pruh „Menu → Senzor“, souhlas s darováním bez „(NÁVRH)“: kapitola 01 K3–K13d, 02 K1/K2/K6, 08 K3, 13 K6h; 19. 11. 2026 nad `1.48.0` 14 snímků s novými názvy — obrazovka Upozornění, Historie upozornění, Vyzkoušet upozornění, widget GlucoBite, Syai bez jména jiného systému: 01 K4g/K5/K5d, 06 K4b, 08 K2/K2b/K2c/K2d/K4/K5/K5b, 10 K2, 12 K1b/K2b),
> ostatní z `1.41.0` (testovací prostředí, vymyšlená data). ✅ kapitola je celá · ⚠️ část nešla v testovacím
> prostředí vyzkoušet naostro (kapitola to popisuje).

| # | Kapitola | Podkapitoly (kroky) | Snímky | Stav |
|---|---|---|---|---|
| 01 | [🚀 První spuštění a průvodce](kapitoly/01-prvni-spusteni-a-pruvodce.md) | K1 server · K2 účet · K3 jazyk · K4 senzor (Libre/Dexcom/Syai) · K5 upozornění a baterie · K6 Nerušit · K7 cíle a trendy · K8 senzor a záchranné sacharidy · K9 profil, ICR, ISF · K10 pero, zásoby, kontrola · K11 hodinky · K12 shrnutí · K13 souhlasy | 43 | ✅ (senzor se v testovacím prostředí bez internetu nepřipojil) |
| 02 | [🏠 Přehled](kapitoly/02-prehled.md) | K1 číslo a graf · K2 karty · K3 upravit přehled · K4 tlačítko + · K5 senzor nepřihlášený v telefonu | 6 | ✅ |
| 03 | [🧮 Jídlo a návrh dávky, korekce](kapitoly/03-kalkulacka-davky.md) | K1 výběr jídla · K2 porce a čas · K3 návrh a rozpis · K4 přijetí · K5 korekce | 7 | ✅ |
| 04 | [📖 Deník](kapitoly/04-denik.md) | K1 filtry · K2 detail jídla · K3 oprava dávky · K4 párování · K5 léčba hypo · K6 tlak | 7 | ✅ |
| 05 | [💉 Inzulin a pera (NFC)](kapitoly/05-inzulin-a-pera.md) | K1 ruční dávka · K2 přidat pero · K3 čtení přes NFC | 13 | ⚠️ NFC v emulátoru není — jen obrazovky a chybové hlášky |
| 06 | [📡 Senzory](kapitoly/06-senzory.md) | K1 přehled · K2 Libre · K3 Dexcom · K4 Syai · K5 priorita · K6 výměna · K7 ruční glykémie | 7 | ⚠️ skutečné připojení nevyzkoušeno (bez internetu) |
| 07 | [🍽️ Jídlo, katalog, databáze, AI](kapitoly/07-jidlo-katalog-ai.md) | K1 katalog · K2 předloha · K3 bez katalogu · K4 databáze a čárový kód · K5 jídlo s AI | 5 | ⚠️ Open Food Facts a ChatGPT jen stav „nedostupné / nepřihlášeno“; skener nefocen |
| 08 | [🔔 Alarmy a upozornění](kapitoly/08-alarmy-a-upozorneni.md) | K1 povolení · K2 prahy · K3 alarm v telefonu · K4 historie | 7 | ✅ (alarm vyvolaný vymyšlenou hodnotou 3,1) |
| 09 | [📊 Statistiky a report pro lékaře](kapitoly/09-statistiky-a-report.md) | K1 statistiky · K2 náhled · K3 odkaz · K4 report v prohlížeči · K5 zneplatnění | 9 | ✅ |
| 10 | [⌚ Hodinky Garmin](kapitoly/10-garmin-hodinky.md) | K1 Používám · K2 párování (dál návod hodinek v repozitáři `glucobite-garmin`) | 2 | ✅ |
| 11 | [💍 Oura, Health Connect, priorita](kapitoly/11-oura-health-connect.md) | K1 zdroje · K2 zařízení · K3 Health Connect · K4 priorita | 4 | ⚠️ bez skutečného prstenu / dat |
| 12 | [⚙️ Menu, Nastavení, profil, zásoby, karta pacienta](kapitoly/12-nastaveni-a-profil.md) | K1 Menu · K2 Nastavení · K3 Pacientský profil · K4 Zásoby · K5 Karta pacienta · K6 Čím léčím hypo | 12 | ✅ |
| 13 | [👤 Účet, souhlasy, data, smazání](kapitoly/13-ucet-data-souhlasy.md) | K1 identita · K2 souhlasy · K3 export dat · K4 odhlášení · K5 deaktivace a smazání · K6 darování dat | 6 | ✅ (smazání jen otevřeno a zrušeno) |
| 14 | [🏡 Domácnost a pozvánky](kapitoly/14-domacnost-a-pozvanky.md) | K1 kdo zve · K2 vytvořit · K3 předat kód · K4 vydané pozvánky | 4 | ✅ |

## ❌ Co návod nepopisuje

- 🔐 Biometrické přihlášení, zapomenuté heslo (obrazovky jen zmíněné).
- 📷 Skener čárových kódů a fotky jídel, asistent ChatGPT s přihlášením.
- 🧾 Pizza dávka (otázka po tučném jídle), denní připomínka dávky, Diagnostika / Export logů, Import neodeslaných záznamů, změna serveru.
- 🌙 Ranní zátěž, Oura karta, Garmin karta na Přehledu s daty (bez zařízení).
- 🌐 Slovenská a anglická verze (aplikace je má, návod je jen česky).

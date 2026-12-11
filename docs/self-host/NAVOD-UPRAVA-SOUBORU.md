# ✏️ Úprava souboru na serveru — `nano` a `crontab -e`

> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.
> 🎯 Pro každého, kdo podle návodu „otevře soubor a přidá řádek“ na serveru (Ubuntu / Debian / Raspberry Pi OS).
> 🧪 **Ověřeno 16. 11. 2026** na Ubuntu Server 24.04.4 přes SSH z Windows 11 (PowerShell). Obrázky jsou z té zkoušky.
> Kontakt: lukas@glucobite.app

Server nemá okna ani myš. Soubory se upravují v textovém editoru **nano** přímo v okně SSH. Ovládá se **jen klávesnicí**.

## 🔑 Pět kláves, které potřebuješ

| Co | Klávesa | Co uvidíš |
|---|---|---|
| uložit | **Ctrl+O**, pak **Enter** | dole `File Name to Write: …` → po Enteru `[ Wrote 1 line ]` |
| zavřít | **Ctrl+X** | zpět na řádek `gb@…$` |
| pohyb | **šipky** (myš v nano nefunguje) | — |
| vložit zkopírovaný text | **pravé tlačítko myši** v okně Terminálu / PowerShellu (nebo Ctrl+V v novém Terminálu Windows) | text se objeví u kurzoru |
| zavřít **bez uložení** | **Ctrl+X**, na otázku *Save modified buffer?* **N** | — |

💡 Dole v okně je nápověda: `^O Write Out` = Ctrl+O, `^X Exit` = Ctrl+X (`^` znamená Ctrl).

## 1️⃣ Otevřít soubor

```bash
nano poznamka.txt
```
(Když soubor neexistuje, nano ho založí — dole uvidíš `[ New File ]`.) Systémové soubory se otevírají se `sudo`
(`sudo nano /etc/…`), soubory GlucoBite v `/opt/glucobite` bez něj.

![nano — nový soubor](obrazky/UPRAVA-NANO-01-otevreno.png)

## 2️⃣ Upravit

Šipkami na místo, piš nebo vlož řádek. Hvězdička `*` vedle jména nahoře = neuložené změny.

![Napsaný řádek, nahoře *](obrazky/UPRAVA-NANO-02-napsano.png)

## 3️⃣ Uložit: Ctrl+O, Enter

Po **Ctrl+O** se dole zeptá na jméno (`File Name to Write: poznamka.txt`) — jméno nech a dej **Enter**.

![Ctrl+O — jméno souboru](obrazky/UPRAVA-NANO-03-ctrl-o-nazev.png)

✅ Dole `[ Wrote 1 line ]` a hvězdička nahoře zmizí.

![Uloženo — Wrote 1 line](obrazky/UPRAVA-NANO-04-ulozeno.png)

## 4️⃣ Zavřít: Ctrl+X

Kontrola, že je obsah uložený:
```bash
cat poznamka.txt
```

![Zavřeno, cat vypíše řádek](obrazky/UPRAVA-NANO-05-zavreno-kontrola.png)

---

## ⏰ Plánovač `crontab -e` (např. noční záloha)

`crontab -e` otevře seznam naplánovaných úloh **tvého uživatele** ve stejném editoru nano.

1. ```bash
   crontab -e
   ```
   ⭐ Úplně poprvé se zeptá na editor (*Select an editor … Choose 1-4 [1]:*) — napiš **1** (nano, *easiest*) a Enter.

   ![Výběr editoru — 1](obrazky/UPRAVA-CRON-01-vyber-editoru.png)
2. Otevře se soubor s anglickou nápovědou (řádky začínající `#` se nespouštějí). Šipkou **dolů** až **pod poslední řádek**.

   ![crontab — nápověda](obrazky/UPRAVA-CRON-02-crontab-otevreno.png)
3. Vlož řádek z návodu (pravé tlačítko myši), např.:
   ```text
   30 3 * * * bash /opt/glucobite/deploy/stehovani/zaloha.sh >> /opt/glucobite/zalohy/zaloha.log 2>&1
   ```
   (`30 3 * * *` = každý den ve 3:30.)

   ![Přidaný řádek](obrazky/UPRAVA-CRON-03-radek-pridan.png)
4. **Ctrl+O**, **Enter**, **Ctrl+X**. ✅ Vypíše `crontab: installing new crontab`.

   ![installing new crontab](obrazky/UPRAVA-CRON-04-installing-new-crontab.png)
5. Kontrola:
   ```bash
   crontab -l
   ```
   ✅ Poslední řádek je ten tvůj.

   ![crontab -l](obrazky/UPRAVA-CRON-05-kontrola.png)

⚠️ `sudo crontab -e` je **jiný** seznam (uživatele `root`) — použij ho jen tam, kde to návod výslovně píše
(např. obnova certifikátu `tailscale cert`).

## ⚠️ Pasti

| Co vidíš | Co dělat |
|---|---|
| dole `Save modified buffer?` | **Y** = uložit, **N** = zahodit, **Ctrl+C** = zpět do editoru |
| `[ Error writing …: Permission denied ]` | soubor patří systému — Ctrl+X, N a otevři znovu se `sudo nano …` |
| `crontab: installing new crontab` se nevypsalo | změna se neuložila — znovu `crontab -e`, Ctrl+O, Enter, Ctrl+X |
| v crontabu zalomený řádek | jedna úloha = **jeden** řádek; zalomený (Enter uprostřed) nefunguje |

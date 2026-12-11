# 🔁 Aktualizace aplikace přes starou verzi

> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.
> 🎯 Máš v telefonu GlucoBite a chceš novou verzi — **bez ztráty dat v telefonu**.
> 📱 Snímky z telefonu jsou ze Samsungu s One UI (20. 11. 2026). Server se aktualizuje zvlášť: [`docs/self-host/NAVOD-SESTAVENI-NA-PC.md`](../../self-host/NAVOD-SESTAVENI-NA-PC.md).

## ⭐ Tři pravidla (jinak Android aktualizaci odmítne)

| # | Pravidlo | Proč |
|---|---|---|
| 1 | **Stejný podpisový klíč** (tvůj `.jks` + `key.properties`) | Android pozná, že nová verze je od stejného autora jako ta nainstalovaná. Jiný klíč = jiná appka |
| 2 | **Stejné ID aplikace** | ID se počítá z klíče (`app.glucobite.k…`, [sestavení](../apk-sestaveni/NAVOD.md) kapitola 4) ⇒ se stejným klíčem a prázdným `GB_APPLICATION_ID` je stejné samo. ⛔ `GB_APPLICATION_ID` u nainstalované appky neměň |
| 3 | **Vyšší číslo verze** (versionCode) | Android nedovolí nainstalovat **starší** verzi přes novější |

### 🔢 Co je versionCode

V souboru `mobile/pubspec.yaml` je řádek `version:`, např. `version: 1.44.0+58`:

- `1.44.0` = verze pro lidi (ukazuje se v appce),
- **`58`** za `+` = **versionCode** — celé číslo, podle kterého Android pozná, co je novější.

Nová verze z repozitáře má versionCode vyšší — ty ho neměníš. ⚠️ Kdybys sestavil **starší** verzi (nižší číslo za `+`)
než tu v telefonu, Android ji odmítne („Aplikace nebyla nainstalována“).

💡 Kterou verzi stavět: **tu, která sedí s tvým serverem** (stejné vydání). Appka sama ukáže proužek
*„Je k dispozici verze …“*, když server po aktualizaci hlásí novější appku.

## 🔢 Postup

1. 💾 Pro jistotu: v appce nech **odeslat všechno na server** (připojení k internetu; když appka hlásí čekající
   záznamy, počkej, až zmizí).
2. Stáhni novou verzi zdrojů (stejné vydání jako server) a **sestav APK stejným klíčem** —
   [sestavení](../apk-sestaveni/NAVOD.md) kapitola 5. Ve výpisu buildu zkontroluj řádek
   `GlucoBite: ID aplikace app.glucobite.k…` — ⭐ **musí být stejné ID jako minule** (v appce: **Nastavení › O aplikaci**,
   řádek „ID aplikace a otisk podpisu“).
3. Přenes APK do telefonu stejně jako poprvé — [jak dostat APK do telefonu](../apk-do-telefonu/NAVOD.md).
4. Klepni na APK → Android ukáže **„Chcete tuto aplikaci aktualizovat?“** (ne „nainstalovat“) → **Aktualizovat**.
   ![Aktualizovat tuto aplikaci? — Aktualizovat](obrazky/AK-01-aktualizovat.png)
   ![Aplikace byla aktualizována — Otevřít](obrazky/AK-01b-aktualizovano.png)
   - S ADB: `adb install -r app-release.apk` (`-r` = nahradit, data zůstanou).
5. ✅ Otevři appku: jsi **pořád přihlášený**, nastavení alarmů zůstalo. V **Nastavení › O aplikaci** je nové číslo verze.
   Na snímku je appka autora projektu (ID `com.glucobite.mobile`, otisk zakrytý); u tebe bude ID `app.glucobite.k…`
   a tvoje číslo verze.
   ![Nastavení › O aplikaci — verze, ID aplikace a otisk podpisu](obrazky/AK-02-o-aplikaci.png)
6. ⭐ Rychlá kontrola, že běží alarmy a chodí data ([kapitola 08](../aplikace/kapitoly/08-alarmy-a-upozorneni.md)).

## ⛔ Neodinstalovávej (odinstalace = ztráta dat v telefonu)

GlucoBite má vypnuté zálohování Androidem (`android:allowBackup="false"` v `AndroidManifest.xml` — kvůli ochraně
zdravotních dat). Při **odinstalaci** se proto **smaže všechno, co je jen v telefonu**:

- přihlášení, nastavení alarmů a appky na tomhle telefonu,
- záznamy, které se ještě **neodeslaly** na server,
- povolení (notifikace, baterie, Health Connect) — musíš je dát znovu.

✅ **Na serveru** data zůstanou (glykémie, jídla, dávky, které už odešly). Po nové instalaci a přihlášení se stáhnou.
➡️ Odinstalace je jen **poslední možnost** (viz Pasti) — a vždy až po kroku 1.

## ⚠️ Pasti

### „Aplikace nebyla nainstalována“ (text systému Android)

Na Samsungu zní hláška *„Aplikace není nainstalována“* — telefon starší verzi přes novější nepustí, appka i data v telefonu
zůstanou beze změny.

![Aplikace není nainstalována — starší APK přes novější verzi](obrazky/AK-03-nenainstalovano.png)

| Příčina | Jak poznat | Co dělat |
|---|---|---|
| nová verze má **nižší versionCode** | číslo za `+` v `pubspec.yaml` je menší než v telefonu (**Nastavení › O aplikaci**) | sestav novější verzi |
| APK je podepsané **jiným klíčem** (ztracený / nový `.jks`) | při stejném ID — Android odmítne kvůli podpisu | najdi zálohu původního klíče. ⛔ Bez něj aktualizace přes starou verzi **nejde** — jen odinstalace (ztráta dat v telefonu, viz výš) a nová instalace |
| v telefonu je appka s **jiným ID**, ale stejným názvem | v telefonu jsou najednou dvě GlucoBite | viz další bod |

### 🆕 Nový klíč = nové ID = druhá appka

ID aplikace se počítá z klíče. Když sestavíš appku **novým** klíčem, má **nové ID** ⇒ Android ji nainstaluje **vedle**
staré jako **druhou aplikaci** (bez jejích dat v telefonu).

1. Přihlas se v **nové** appce ke svému serveru a ověř, že vidíš data a že fungují alarmy.
2. ⭐ Pak **starou appku odinstaluj** — jinak běží dvě a **obě můžou hlásit alarmy** (ta stará podle starých údajů).
3. Povol znovu notifikace, výjimku z baterie a Health Connect (Android bere novou appku jako jinou).
4. Na serveru je potřeba aktualizovat **`assetlinks.json`** s novým ID a otiskem (odkaz z e-mailu obnovy hesla, `deploy/README.md`).
5. 💾 Nový klíč **i** hesla hned zálohuj na dvě místa.

### Hodinky Garmin

Widget hodinek se aktualizuje zvlášť a adresu serveru má ze sestavení — viz návod k hodinkám. Aktualizace appky v
telefonu na hodinkách nic nemění.

## 📸 Snímky z telefonu (vlastní telefon; osobní údaje zakryté)

| # | Obrazovka | Stav |
|---|---|---|
| AK-01 | dialog „Aktualizovat tuto aplikaci?“ (aktualizace přes starou verzi) | ✅ 20. 11. 2026 |
| AK-02 | Nastavení › O aplikaci po aktualizaci (verze + řádek „ID aplikace a otisk podpisu“) | ✅ 20. 11. 2026, otisk zakrytý |
| AK-03 | „Aplikace není nainstalována“ (starší APK přes novější verzi) | ✅ 20. 11. 2026 |

Kontakt: lukas@glucobite.app

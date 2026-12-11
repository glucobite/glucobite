# GlucoBite

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
>
> GlucoBite je **doplňková** aplikace k oficiální aplikaci vašeho senzoru glukózy (CGM).
> **Hlavní alarmy nechte vždy zapnuté v oficiální aplikaci senzoru.** Co aplikace umí a neumí: [SAFETY.md](SAFETY.md).
> V nouzi volejte **155** (v EU **112**).

## Co to je

GlucoBite je otevřený software pro lidi s diabetem 1. typu, který si každý **sestaví a provozuje sám** — na vlastním
serveru, s vlastními klíči a vlastními daty. Neexistuje žádná společná služba „GlucoBite pro všechny“; autoři projektu
k vašim datům **nemají přístup** a nic jim neodchází automaticky.

Toto vydání je **Sestava 1.0.0**: aplikace pro Android **1.52.0**, server **1.56.11**, dohled **1.18.11**
(widget a ciferník pro hodinky Garmin v samostatném repozitáři: widget **1.31.0**, ciferník **0.3.0**).

Repozitář obsahuje:

| Část | Složka | Technologie |
|---|---|---|
| 📱 Mobilní aplikace (Android) | `mobile/` | Flutter (Dart) |
| 🖥️ Server | `backend/` | FastAPI + PostgreSQL (Alembic) |
| 📊 Dohled (správa serveru) | `admin-dashboard/` | FastAPI + Jinja |
| 🧩 Instalace serveru | `deploy/` | Docker Compose, šablony konfigurace |
| 📘 Návod k aplikaci | `docs/navody/aplikace/` | Markdown + snímky s vymyšlenými daty |

⌚ Widget a ciferník pro hodinky Garmin jsou v samostatném repozitáři **`glucobite-garmin`**
(<https://github.com/glucobite/glucobite-garmin>).

## Co aplikace dělá (popis chování)

- 📈 zobrazuje hodnoty z CGM — FreeStyle Libre přes LibreLinkUp, Dexcom přes Dexcom Share, Syai z oficiální aplikace
  Syai v telefonu (přes Health Connect);
- 💉 vede záznamy inzulinu, i načtené z pera NovoPen 6 / NovoPen Echo Plus přes NFC; jídla s katalogem potravin
  a skenerem čárových kódů; aktivity (Garmin Connect, Oura);
- 🧮 počítá aktivní inzulin (IOB) a **zobrazuje výpočet podle vašich nastavení** — o dávce rozhodujete vy podle
  plánu od lékaře;
  když aplikace návrh nenabídne, řekne proč;
- 🔔 hlásí v telefonu nízkou / vysokou glykémii a ztrátu signálu — **jako druhá pojistka vedle oficiální aplikace senzoru**;
  alarm nízké glykémie si můžete v aplikaci vyzkoušet;
- 📄 vytváří přehled (report) k návštěvě lékaře, i jako PDF k tisku;
- 🆘 **Nastavení → Podpora → „Nahlásit problém“** připraví technický balíček, ze kterého se pokusí odstranit známé citlivé údaje; osobní či zdravotní údaje
  v něm přesto mohou zůstat (známý problém V17), proto si obsah celý
  prohlédnete a odešlete sami (aplikace nic neodesílá sama).

## Co aplikace umí a co ne

| Oblast | Stav |
|---|---|
| Libre (LibreLinkUp) a Syai: při výpadku vašeho serveru | ✅ telefon dál přijímá měření a upozornění podle prahů počítá sám; doručení skutečného alarmu při výpadku serveru ověřené není; zvuk ověříte zkušebním alarmem |
| Dexcom (Dexcom Share): při výpadku vašeho serveru | 🟡 telefon čte Dexcom Share sám, i na pozadí, a upozornění počítá sám — ověřeno jen automatickými testy; doručení skutečného alarmu při výpadku serveru ověřené není; zvuk ověříte zkušebním alarmem; neplatí, když server přihlášení odmítne |
| Výpadek internetu nebo cloudu výrobce senzoru | ⛔ GlucoBite to neřeší — pomůže jen oficiální aplikace senzoru |
| Instalace serveru | ruční postup v `deploy/README.md` + pomocník `python3 deploy/glucobite.py install` / `doctor` |
| Hotové instalační soubory aplikace | ⛔ projekt je nedistribuuje — aplikaci si sestavíte sami ze zdrojového kódu |
| iOS | ⛔ není |

## Jak začít

1. 📖 Přečtěte si [SAFETY.md](SAFETY.md) — celý.
2. 🖥️ Postavte si server podle [`deploy/README.md`](deploy/README.md).
3. 📱 Sestavte si aplikaci sami podle [`docs/navody/apk-sestaveni/NAVOD.md`](docs/navody/apk-sestaveni/NAVOD.md) (Flutter, vlastní ID aplikace, vlastní podpis).
4. 📘 Návod k aplikaci krok za krokem: [`docs/navody/aplikace/README.md`](docs/navody/aplikace/README.md).
5. ❓ Otázky patří do [Discussions](https://github.com/glucobite/glucobite/discussions), chyby do Issues — viz [SUPPORT.md](SUPPORT.md).

## Projekt a pravidla

- 🤝 Jak přispět: [CONTRIBUTING.md](CONTRIBUTING.md) (podpis DCO) · pro AI agenty: [AGENTS.md](AGENTS.md)
- 🔐 Hlášení zranitelností: [SECURITY.md](SECURITY.md)
- 🏛️ Kdo rozhoduje: [GOVERNANCE.md](GOVERNANCE.md) · kodex chování: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- 📜 **Licence:** kód **AGPL-3.0-or-later** ([LICENSE](LICENSE)), dokumentace a snímky **CC BY-SA 4.0**,
  kontrakty API a vzorová data **CC0-1.0** (texty ve složce [LICENSES/](LICENSES/)). Podrobnosti: [LICENSE-PLAN.md](LICENSE-PLAN.md).
- 🧾 Cizí díla a jejich licence: [NOTICE](NOTICE), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
- 🏷️ Název a logo GlucoBite: [TRADEMARK.md](TRADEMARK.md)
- 🙋 Projekt vzniká dobrovolně ve volném čase. Nikdo není placený, nejsou sliby termínů ani podpora 24/7.
- 📮 Kontakt: `lukas@glucobite.app`

---

### English

> **GlucoBite is an application in development. You build it and use it at your own risk.**

GlucoBite is open-source software for people with type 1 diabetes that each user **builds and runs on their own server**.
This release is **Sestava 1.0.0** (Android app 1.52.0, server 1.56.11, admin dashboard 1.18.11; Garmin widget 1.31.0 and
watch face 0.3.0 in the separate repository `glucobite-garmin`). It is a **companion app**: keep the primary alarms
enabled in your sensor's official app. It shows CGM data (LibreLinkUp, Dexcom Share, Syai via Health Connect), insulin
on board and a **calculation based on your own settings** — you decide on the dose according to your doctor's plan. When
your server is down, the phone keeps receiving readings (Libre and Syai; Dexcom verified by automated tests only) and
evaluates thresholds itself; actual alarm delivery during a server outage has not been verified — use the test alarm. This
does not apply when the server rejects your login. Internet or vendor cloud outages are not covered. There is no hosted service and no pre-built app; you
build it from source and the authors have no access to your data. Read [SAFETY.md](SAFETY.md) first.
**Licence:** code AGPL-3.0-or-later (see `LICENSE`), docs CC BY-SA 4.0, API contracts CC0-1.0.
Contact: `lukas@glucobite.app`. In an emergency call **112**.

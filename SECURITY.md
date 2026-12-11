# Hlášení zranitelností

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**

## Jak nahlásit

- 🔐 Zranitelnost hlaste **soukromě**: na GitHubu záložka **Security → „Report a vulnerability“**
  (<https://github.com/glucobite/glucobite/security/advisories/new>).
- Pokud to nejde, kontakt: `lukas@glucobite.app`
- ⛔ **Nezakládejte veřejné issue** ani příspěvek v Discussions, dokud není oprava vydaná.

## Co do hlášení nepatří

- ⛔ **Skutečné osobní údaje** (glykémie, dávky, sacharidy, poznámky, exporty, snímky grafů) — vaše ani cizí.
- ⛔ Hesla, tokeny, klíče, adresy vašeho serveru, přihlašovací údaje k Dexcom / LibreLinkUp / Garmin / Oura.
- Stačí popis, verze, kroky k zopakování a případně **vymyšlená** data.

## Co se stane potom

| Krok | Orientačně |
|---|---|
| potvrzení přijetí | odpovídáme, jak nejrychleji to jde (projekt dělá jeden člověk ve volném čase) |
| posouzení závažnosti | podle dopadu; přednost mají chyby, které mohou ovlivnit **alarmy nebo návrh dávky** |
| oprava a vydání | co nejdříve; v poznámkách k vydání bude „bezpečnostní oprava“ a pořadí aktualizace |
| zveřejnění | po vydání opravy, po domluvě s vámi; uvedeme vás, pokud si to přejete |

## Podporované verze

Opravy vydáváme pro **poslední vydanou sestavu** (nyní Sestava 1.0.0). Protože si každý provozuje vlastní server a sestavuje vlastní aplikaci,
**aktualizaci si musí každý provést sám** — projekt nemá možnost aktualizovat cizí instalace.

## Rozsah

V rozsahu: mobilní aplikace, server, dohled, instalační šablony (`deploy/`), workflow v `.github/`, hodinky
(samostatné repo `glucobite-garmin`). Mimo rozsah: služby výrobců senzorů a dalších firem, vaše vlastní síť a hosting.

## 🚑 Akutní potíž není bezpečnostní hlášení

Pokud máte akutní potíž, jednejte podle plánu od lékaře a v nouzi volejte **155** (v EU **112**).
Pokud aplikace podle vás nedala alarm nebo ukázala podezřelý návrh dávky, použijte formuláře **„Alarm nepřišel / přišel špatně“** nebo **„Návrh dávky / výpočet nesedí“**
v Issues — bez osobních údajů.

---

### English

> **GlucoBite is an application in development. You build it and use it at your own risk.**

Please report vulnerabilities **privately** via GitHub *Security → Report a vulnerability* (fallback: `lukas@glucobite.app`).
Do **not** open a public issue. **Never include real personal data** (glucose values, doses, screenshots), passwords,
tokens or server addresses — synthetic data is enough. We reply as quickly as we can (the project is run by one person
in their spare time) and prioritise issues affecting alarms or dose suggestions. Fixes are released for the latest release (currently Sestava 1.0.0) only;
every user updates their own installation. An acute problem is not a security report — call **112**.

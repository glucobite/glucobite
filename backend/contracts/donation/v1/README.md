# F9 Darování dat — kontrakt balíčku v1 (`format_version` 1.1.0)

> 📅 23. 10. 2026 · agent A (backend) · podle `docs/open-source-master-public-2026-10-16/priprava/F9-IMPLEMENTACNI-SPEC.md` §5.
> ⭐ Jediný zdroj pravdy pro exportér (`backend/services/donation/`) i importér (`vyzkum/`). Importér čte schémata **odsud** (⛔ kopie).
> Darování na serveru zapíná proměnná `DONATION_ENABLED=true` (výchozí vypnuto). Před zapnutím darování posuďte dopad na ochranu dat (DPIA).

## 📦 Obálka

| Vrstva | Pravidlo |
|---|---|
| Soubor | `<donation_id>.gbdonation` (data) / `<donation_id>.gbrevoke` (odvolání) — ⛔ jméno, datum |
| Šifrování | binární **age** (`pyrage.encrypt(zip, [Recipient…])`) pro **všechny** aktivní příjemce z `backend/contracts/donation/recipients.json` |
| Uvnitř | ZIP, `ZIP_DEFLATED`, pevné `date_time=(1980,1,1,0,0,0)`, abecední pořadí, jen ploché názvy ⇒ deterministický |
| Limity | rozbaleno ≤ 200 MB (`DONATION_MAX_UNCOMPRESSED_BYTES`), šifrovaně ≤ 25 MB (`DONATION_MAX_PACKAGE_BYTES`) |

## 📄 Soubory v ZIPu (`.gbdonation`)

| Soubor | Schéma | Kategorie |
|---|---|---|
| `manifest.json` | `manifest.schema.json` | vždy |
| `meta.json` | `meta.schema.json` | vždy |
| `preview.txt` | — (UTF-8 text, vzniká z hotových bajtů ostatních souborů) | vždy |
| `entries.json` | `entries.schema.json` | `glucose` |
| `treatments.json` | `treatments.schema.json` | `insulin`, `carbs` (+`macros`), `rescue`, `sensors`, `bolus_suggestions` |
| `profile.json` | `profile.schema.json` | `profile` |
| `devicestatus.json` | `devicestatus.schema.json` | `iob` |
| `gb_alerts.json` | `gb_alerts.schema.json` | `alerts` |
| `garmin.json` / `oura.json` / `health_connect.json` | stejnojmenná schémata | `garmin` / `oura` / `health_connect` |
| `deleted.json` | `deleted.schema.json` | vždy (může být `[]`) |

⭐ Soubor vypnuté kategorie **v ZIPu není** (seznam je v `manifest.categories_off`).
`.gbrevoke` obsahuje jen `manifest.json` (`kind: "revocation"`) + `revocation.json` (`revocation.schema.json`).

## 🕶️ Čas (pseudonymizace, §5.2)

| Pole | Hodnota |
|---|---|
| `utcOffset` | skutečný offset zóny uživatele v **minutách** ve skutečném okamžiku |
| `date` / `mills` | epoch ms posunutého okamžiku `t + shift_days × 86 400 s` |
| `dateString` / `created_at` | ISO 8601 posunutého okamžiku vyjádřený se **skutečným** `utcOffset` |
| denní `date` (Garmin/Oura/HC) | původní den + `shift_days` |

⇒ místní čas dne je přesně původní, den v týdnu zachován (`shift_days` = −7 × k, 1–10 let zpět).
🔴 **R1:** změna `utcOffset` (letní čas) leží na posunutém datu přechodu ⇒ posun jde dopočítat. `meta.dst_reveals_shift = true`.

## 🔑 Identifikátory

- `identifier` = `hex(HMAC-SHA256(hmac_key, "<tabulka>:<id_řádku>"))[:32]` — stabilní mezi balíčky téhož dárce ⇒ deduplikace („novější `package_seq` vyhrává").
- `donor_id` = náhodné UUID4 (⛔ odvozené z účtu). Nové zapnutí po odvolání = nové `donor_id` a nový posun.
- `withdrawal_proof` = `"sha256:" + sha256("gb-revoke-v1:" + revocation_code)` (kód: 20 náhodných bajtů base32 bez `=`, skupiny po 4 spojené `-`, 8 skupin).
- otisk příjemce = `"sha256:" + sha256(<řetězec age1…>)`; v UI prvních 16 hex znaků po 4.
- ⭐ F9-S (25. 10. 2026, nepovinné, výchozí NE): `manifest.household_id` = náhodné označení serveru (rodina; 32 hex,
  `secrets.token_hex(16)`, ⛔ z IP / hostname) — jen když dárce zapnul `share_household`; jinak klíč chybí.
  `meta.contact = {"email": …}` — jen při výslovném `contact_opt_in` s vyplněným e-mailem; jinak klíč chybí
  (jediná výjimka z „⛔ e-mail“ níž).

## 🧮 `schema_sha256`

```text
radky = sorted("<nazev_souboru> <sha256_hex_obsahu>\n" pro každý *.schema.json v tomto adresáři)
schema_sha256 = sha256("".join(radky).encode("utf-8")).hexdigest()
```

## ⛔ DK11 — chybějící ≠ 0

Chybějící hodnota se **vynechá** a důvod je v `gb_missing: {"pole": "duvod"}` (u dokumentu) nebo v `meta.gb_missing`.
⛔ Nikdy 0 místo `null`. Exportuje se **uložená** hodnota (sacharidy 37,4 g ⇒ 37,4).

## ⛔ Nikdy v balíčku

Jména, e-mail (⭐ výjimka: dobrovolný `meta.contact` při opt-in), adresa, datum narození, poznámky (`note`), fotky, vlastní názvy kategorií jídel, sériová čísla senzoru / pera,
`idempotency_key`, `device_id`, `oura_id`, `raw_json`, `data_sources`, texty notifikací, IP, tokeny, IANA zóna.
Allowlist: `backend/services/donation/kategorie.py`.

⭐ **Názvy jídel jsou obsaženy** (majitel 23. 10. 2026, varianta C): `treatments[].gb_food_name`
(= `meal_events.meal_name_snapshot`), `manifest.gb_meal_names = true`, `meta.gb_meal_names = true`.

## 🧍 F9-M — `subject.json` a `body.json` (1.1.0, 25. 10. 2026)

- `subject.json` (jádro, s kategorií `profile`): `age_band_at_start` (5 let: `18-24` … `65-69`, `70+`; `<18`),
  `diabetes_duration_band_at_start` (`<1`, `1-4`, `5-9`, `10-19`, `20-29`, `30+`) — **k prvnímu dni dat, zmrazené
  při zapnutí** (`donation_identity`, ⛔ přepočet); `sex` (`female` / `male` / `other` / `undisclosed`), `therapy`
  (`mdi` — GlucoBite zná jen pera), souhrn `insulins_used`, `sensor_types_used`, `cgm_sources_used`.
  Kategorie `body` přidá `height_cm_5`, kategorie `cycle` (+ zvláštní souhlas `data_donation_cycle`)
  `pregnancy_status`; menstruační data backend nesbírá ⇒ `gb_missing.menstruation = cycle_data_not_collected`.
- `body.json` (kategorie `body`): `weight[]` (celé kg) a `hba1c[]` (%), posunuté datum. Náhrobky v `deleted.json`.
- ⛔ datum / rok narození, rok diagnózy, přesná výška / váha nikdy. Chybí ⇒ pole chybí + důvod v `gb_missing`.

## 🔒 Jádro je povinné

`glucose`, `insulin`, `carbs`, `rescue`, `profile`, `sensors` jsou v rámci souhlasu vždy zapnuté
(majitel 23. 10. 2026). `PUT /donation/settings` / `POST /donation/enable` s vypnutou jádrovou
kategorií ⇒ 422 `donation_core_category_required`.

## 🔢 Verze

`format_version` = semver. Importér přijme jen major **1**. Nové volitelné pole = minor; změna významu = major.

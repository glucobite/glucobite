# Řízení projektu GlucoBite

## 1. Kdo rozhoduje

GlucoBite má **jednoho správce** („laskavý diktátor"). Je to poctivější než předstírat výbor, který neexistuje.

| Role | Kdo dnes | Pravomoc |
|---|---|---|
| 👑 **Správce** | zakladatel projektu | konečné rozhodnutí; **veto nad výpočty a alarmy** (nehlasuje se); vydání; export a import |
| 🛠️ Spolusprávce | není jmenován | review a přijetí změn **mimo** chráněné oblasti, triáž |
| 🩺 Odborný recenzent | není jmenován (lékař / edukační sestra) | posouzení změn výpočtů a textů upozornění |
| 🧹 Triáž | dobrovolníci | štítky, duplicity, reprodukce |
| 🧑‍💻 Přispěvatelé | kdokoli | PR z forku podle [CONTRIBUTING.md](CONTRIBUTING.md) |
| 🤖 Exportní robot | strojový účet | jediný zapisuje do `main` veřejného repa |

⚠️ Dokud je správce sám, **přiznáváme kapacitní mezeru**: nové terapeutické funkce nepůjdou ven bez odpovídající revize.

## 2. Jak se rozhoduje

1. Návrh v **Discussions** → issue → u výpočtů písemný návrh (**RFC**) v issue: důvod, zdroj, riziko, plán ověření.
2. Rozhodnutí správce se zapisuje krátce do issue: kontext → rozhodnutí → důsledky.
3. Veřejné repo je výřez soukromého hlavního repozitáře; přijaté změny se do něj **importují** a vracejí exportem
   (viz [CONTRIBUTING.md](CONTRIBUTING.md) §2).

## 3. 🔒 Chráněné oblasti

Výpočet dávky a jeho vstupy · IOB · alarmová cesta a CGM na pozadí · texty upozornění a dávek · souhlasy, šifrování a
přihlášení · automatika (`.github/`), instalace (`deploy/`), kontrakty a závislosti.
Změny vyžadují **souhlas správce** (vynucuje `CODEOWNERS` a povinné kontroly) a u výpočtů aktualizované zlaté testy.

## 4. Jak se stát spolusprávcem

Po delší době (orientačně ≥ 6 měsíců) kvalitních příspěvků a rozhodnutím správce. Podmínkou je dvoufázové ověření účtu.
Chráněné oblasti zůstávají u správce, dokud se pravidla výslovně nezmění.

## 5. Peníze

Projekt **nepřijímá dary ani platby** a nenabízí placenou podporu.

## 6. Nástupnictví („co když správce skončí")

- Organizace na GitHubu má **dva vlastníky**; přístupy jsou zálohované mimo GitHub.
- Pro případ dlouhodobé nedostupnosti správce existuje **neveřejný postup** pro druhého vlastníka.
- Stav projektu bude vždy vyznačený v README: **aktivní / jen opravy / archivováno**.
- V krajním případě se repozitář **archivuje s jasným varováním**; kód zůstává dostupný a lze ho forkovat pod jiným jménem
  (viz [TRADEMARK.md](TRADEMARK.md)).
- ⭐ Uživatelé musí počítat s tím, že projekt může skončit — **jejich server a data zůstávají jejich**.

## 7. Změna těchto pravidel

Změnu navrhuje kdokoli v Discussions; rozhoduje správce a zapisuje ji sem s datem.

---

### English

GlucoBite has a **single maintainer** ("benevolent dictator") who has the final say and a **non-voted veto over
dose calculations and alarms**. No co-maintainer or medical reviewer is appointed. Proposals go Discussions → issue →
written RFC in the issue for calculations. Protected areas (dose maths and inputs, IOB, alarm path, alert texts,
consent/crypto/auth, CI, deploy, contracts) require maintainer approval enforced by CODEOWNERS. Co-maintainers may be
added after sustained contributions. The project accepts no donations or payments. Succession: two organisation owners,
a private continuity plan, a visible project status, and archiving with a clear warning as last resort — users' servers
and data remain theirs.

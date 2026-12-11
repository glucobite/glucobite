# Jak přispět do GlucoBite

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**

Děkujeme, že chcete pomoct. GlucoBite pracuje s **návrhem dávky inzulinu a alarmy**, proto jsou některá pravidla přísnější
než u běžného open-source projektu. Prosíme, přečtěte si je celá — a před tím [SAFETY.md](SAFETY.md).

## 1. Než začnete

1. 💬 Otázka nebo nápad ⇒ nejdřív [Discussions](https://github.com/glucobite/glucobite/discussions). Issue zakládejte až u
   potvrzené chyby (formulářem).
2. 🧭 Velká změna nebo **jakákoli změna výpočtu** ⇒ nejdřív issue s návrhem: důvod, zdroj, riziko, plán ověření.
3. 🩸 **Žádné skutečné osobní údaje** (glykémie, dávky, sacharidy, poznámky, snímky grafů) — v kódu, testech, snímcích,
   logech ani v popisu PR. Používejte jen vymyšlená (syntetická) data.

## 2. Jak se příspěvek dostane do projektu (důležité)

Veřejné repo je **výřez** soukromého hlavního repozitáře správce. Do větve `main` veřejného repa zapisuje **jen exportní
linka**. Proto:

1. Pošlete pull request z vlastního forku jako obvykle.
2. Proběhne veřejné review a automatické kontroly.
3. Když je změna přijata, správce ji **převezme do hlavního repozitáře**, kde projde stejnými kontrolami jako vlastní změny.
4. Změna se vrátí do veřejného repa **dalším exportem**. Váš PR se pak zavře se stavem „Closed“ (ne „Merged“) a odkazem
   na export. Autorství zůstává zachováno (`Co-authored-by`).

Pokud se změna nepřevezme, dozvíte se proč.

## 3. ✍️ Podpis DCO (povinný)

Každý commit musí mít podpis **Developer Certificate of Origin 1.1** (<https://developercertificate.org/>):

```text
git commit -s -m "Popis změny"
```

Tím potvrzujete, že máte právo kód přispět pod licencí projektu. Podpis obsahuje vaše jméno nebo přezdívku a e-mail
(můžete použít adresu `noreply`, kterou nabízí GitHub). Commit bez řádku `Signed-off-by:` kontrola odmítne.

> 📜 Příspěvky přijímáme pod licencí projektu: kód **AGPL-3.0-or-later**, dokumentace **CC BY-SA 4.0**, kontrakty
> **CC0-1.0** (viz [LICENSE-PLAN.md](LICENSE-PLAN.md)). Stačí podpis DCO, žádná CLA se nepodepisuje.

## 4. 🔒 Chráněné oblasti: výpočty, alarmy, texty upozornění

Tyto části smí změnit **jen se souhlasem správce** (vynucuje `CODEOWNERS`):

| Oblast | Příklady |
|---|---|
| 🧮 výpočet dávky a jeho **vstupy** | kalkulačka, IOB, korekce, sacharidy, porce, zaokrouhlení |
| 🔔 alarmová cesta a čtení CGM na pozadí | čtení senzoru, plánování upozornění, ztráta signálu |
| 🗣️ texty upozornění a návrhů dávky | i překlad může změnit význam |
| ⚙️ automatika a nasazení | `.github/`, `deploy/`, kontrakty, závislosti |

Pravidla pro tyto oblasti:

- Změna výpočtu **i drobná** (např. zaokrouhlení) ⇒ issue s důvodem → **zlaté testy** (očekávané vstupy → výstupy)
  aktualizované a zdůvodněné → výslovný souhlas správce → v poznámkách k vydání „mění výpočty: ANO“.
- **Tichá změna vstupu** (sacharidy, porce, jednotky) se posuzuje stejně jako změna výpočtu.
- I správně nalezenou chybu ve výpočtu nejdřív **nahlaste** — neopravujte ji sami v rámci jiného PR.
- ⛔ Alarm nesmí nikdy záviset na souhlasu, přepínači, placení ani na dostupnosti funkce. Ticho není „v pořádku“.
- ⛔ Nové algoritmy dávky projekt nepřijímá bez samostatného návrhu a odborné revize.

## 5. 🧪 Testy a kvalita

- Každá oprava chyby má test, který **bez opravy spadne a s opravou projde**.
- Testy pojmenovávejte česky s datem, např. `test_ztrata_signalu_po_restartu_2026_11_04`.
- ⛔ Kontroly nikdy „neopravujte“ vypnutím lintu, potlačením varování ani přeskočením testu.
- 🕳️ **Chybějící ≠ 0**: chybějící hodnota se nikdy nesmí potichu počítat jako nula. Když aplikace něco nenabídne, řekne proč.
- 🌍 Texty v aplikaci jen přes lokalizační soubory, ne natvrdo v kódu.
- 📏 Malé PR (orientačně do ~400 řádků); větší rozdělte.
- 🔁 Starší aplikace se nesmí rozbít: nekompatibilita verzí **varuje, neblokuje**.

## 6. 🤖 Příspěvky vytvořené s pomocí AI

1. **Autor PR je člověk** a podepisuje DCO za sebe. Agent není autor.
2. V šabloně PR zaškrtněte „část vytvořila AI“.
3. Autor **rozumí každému řádku** a umí ho v review vysvětlit.
4. Agent se řídí [AGENTS.md](AGENTS.md) — zejména nesmí sám měnit chráněné oblasti, `.github/` ani zlaté testy.
5. ⛔ Žádná tajemství, skutečná data ani snímky s hodnotami v promptu ani ve výstupu.
6. ⛔ Velké automatické refaktory výpočtů a alarmů se nepřijímají. Plně automatické PR bez lidského autora se zavírají.

## 7. ✅ Kontrolní seznam PR

- [ ] commity mají `Signed-off-by` (DCO)
- [ ] test, který bez opravy padá
- [ ] žádné skutečné osobní údaje, tokeny, adresy serverů
- [ ] sahá na chráněnou oblast? → popsat dopad
- [ ] mění se text upozornění nebo dávky? → uvést starý a nový význam
- [ ] dopad na starší aplikaci / server / hodinky
- [ ] část kódu vytvořila AI

## 8. Jazyk a chování

PR a issue můžete psát česky nebo anglicky. Platí [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Zranitelnosti hlaste
**soukromě** podle [SECURITY.md](SECURITY.md), nikdy v issue.

---

### English

> **GlucoBite is an application in development. You build it and use it at your own risk.**

Thank you for contributing. Every commit needs a **DCO sign-off** (`git commit -s`). Public pull requests are reviewed
here but **not merged here**: accepted changes are imported into the maintainer's private main repository, pass the same
checks and come back with the next export (your PR is closed with a link; authorship is kept via `Co-authored-by`).
Changes to **dose calculations, their inputs, alarms and alert texts** require the maintainer's explicit approval and
updated golden tests. Every bug fix needs a test that fails before and passes after. Never disable lint or skip tests.
Missing data must never silently count as zero. AI-assisted PRs are welcome if a human author signs off, understands every
line and marks the PR as AI-assisted. No real personal data anywhere — use synthetic data. Contributions are accepted under
the project licence (code AGPL-3.0-or-later, docs CC BY-SA 4.0, contracts CC0-1.0) with a DCO sign-off, no CLA.

# 📊 Dohledové centrum — průvodce po stránkách

> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.
> 📸 Všechny snímky jsou ze **zkušebního serveru s vymyšlenými daty** (pacienti „Jan Novák“ a „Pacient Test“, e-maily
> `…@zkusebna.example.com`, vymyšlené klíče) — pořízeno 9. 11. 2026. Na tvém serveru budou jiná čísla.
> 🔧 Jak dohled **zapnout** a jak se k němu bezpečně dostat (ssh tunel): [`deploy/README-dohled.md`](../../deploy/README-dohled.md).

## 🧭 Co to je a kdy se hodí

Dohledové centrum („dohled“) je **webová stránka pro správce serveru** — pro toho, kdo server provozuje. Odpovídá na
otázky *„běží server zdravě?“*, *„tečou data ze senzorů?“* a *„ozývá se telefon každého člověka?“*.

| Situace | Hodí se dohled? |
|---|---|
| 👤 Server jen pro sebe | ➖ Nepovinné. Výpadek si většinou všimneš sám v appce. Dohled se hodí jako „kontrolka“ po aktualizaci. |
| 👨‍👩‍👧 **Rodina / víc lidí na jednom serveru** (např. rodič spravuje server pro dítě) | ⭐ **Ano.** U cizího telefonu si výpadku nevšimneš — dohled ukáže, komu v noci nechodila data nebo komu se telefon dlouho neozval. |
| 🧑‍⚕️ Chci vidět glykémie člověka | ⛔ **Ne.** Dohled glykémie, jídla ani dávky **neukazuje** — jen provozní stav (běží / neběží, kdy naposled). Každý člen vidí svá data jen ve své appce. |

⭐ **Důležité:** dohled **nedělá alarmy**. Alarmy nízké / vysoké glykémie vznikají **jen v telefonu** a na dohledu
nezávisí. Server ani dohled člověku alarm poslat neumí. ⛔ Dohled nikdy nepouštěj do internetu — ukazuje stav všech účtů.

💡 Na každé stránce: tučný **lidský název** a pod ním šedý **kód pole** (pro hledání v návodech). Otazník **?** vpravo
otevře vysvětlivku. Barvy stavu: ✅ v pořádku · ⚠️ vidět, neřešit hned · ⛔ / 🔴 problém · ❔ **nevíme** (dohled nemá
data — ⛔ to neznamená „v pořádku“) · 🚧 zatím neměříme.

---

## 🔑 Přihlášení

![Přihlašovací stránka dohledu](obrazky/DOH-01-prihlaseni.png)

Otevři `http://localhost:8876` (přes ssh tunel, `deploy/README-dohled.md` krok 4) a přihlas se **e-mailem a heslem
správce** (první účet na serveru). Po 15 minutách nečinnosti tě dohled odhlásí, nejdéle po 8 hodinách.

---

## 1️⃣ Přehled — „je všechno v pořádku?“

![Přehled](obrazky/DOH-02-prehled.png)

- **Co ukazuje:** nahoře celkový stav (pruh „Platforma vyžaduje pozornost“ / v pořádku), pak karty API serveru,
  databáze, migrací a plánovaných úloh.
- **Proč:** jedna obrazovka na ranní kontrolu. Když je tady všechno ✅, většinou nemusíš chodit jinam.
- **Kdy se hodí:** po aktualizaci serveru, po výpadku proudu, když appka hlásí, že se nemůže spojit.
- ⚠️ Na serveru s **víc lidmi** se nahoře objeví červená karta *„Přibyl druhý skutečný pacient — rozhodnutí o soukromí
  se musí zvážit ZNOVU“*. Je to připomínka, že souhrnná čísla v dohledu jsou teď za víc lidí; odkazy v ní míří na
  vývojářské poznámky. **Porucha to není** a provoz neovlivní.

## 2️⃣ Pacienti — „fungovalo mu v noci sledování?“

![Pacienti — horní část](obrazky/DOH-03-pacienti.png)

![Pacienti — tabulka](obrazky/DOH-04-pacienti-tabulka.png)

- **Co ukazuje:** pro každého člověka jeden řádek. Místo jména **pseudonym** (`P-e3d28b`) — dohled jména neukazuje.
  Sloupce: stav, kdy přišla poslední glykémie ze senzoru, největší díra v datech v noci (22:00–08:00), pokrytí noci,
  kdy se naposled ozval telefon, verze appky a jestli je potřeba nová.
- **Proč:** u cizího telefonu (dítě, partner) si nevšimneš, že ho Android uspal nebo že vypadla data ze senzoru.
- **Jak číst stav:** ⛔ **„Alarmy NEFUNGUJÍ“** = v noci nechodila data nebo se telefon nikdy neozval ⇒ telefon nemohl
  alarm vyhodnotit (na snímku vymyšlený „Pacient Test“: data 6 h nepřišla, telefon se nikdy neozval) · ⚠️ **„Vidět,
  neřešit hned“** = drobnost, např. starší verze appky · ✅ v pořádku.
- **Kdy se hodí:** ráno po noci, nebo když někdo z rodiny řekne „v noci mi to nepípalo“.
- 💡 Co dělat: zkontrolovat u toho člověka v telefonu, že appka běží, má povolené notifikace a výjimku z úspory baterie
  (návod k aplikaci, kapitola o alarmech a nastavení telefonu).

## 3️⃣ Systém — „jak se má server?“

![Systém](obrazky/DOH-05-system.png)

- **Co ukazuje:** databáze, migrace schématu, plánované úlohy, úložiště souborů (jde do něj zapisovat?), přítok dat
  ze zdrojů (Dexcom, LibreLinkUp, Garmin, Oura…), kanály upozornění a dál dolů karty záloh a certifikátu.
- **Proč:** když se něco rozbije na serveru, tady je vidět **co**. „Zatím neměříme“ / ❔ = dohled to neví — ⛔ není to zelená.
- **Kdy se hodí:** když appka nesynchronizuje, po aktualizaci, když nechodí data ze senzoru.

![Systém — karty záloh na veřejné instalaci](obrazky/DOH-06-system-zalohy.png)

⚠️ **Karty záloh ukazují ❔ „Neznámé“ / „status se k dohledu nedostal“ — na běžné instalaci je to v pořádku.**
Dohled zná stav záloh jen z „potvrzenek“, které píše automatický zálohovací skript; ruční zálohy podle
`deploy/README.md` (krok 10) žádnou potvrzenku nepíšou. Texty karet zmiňují NAS a soubor `redeploy.sh` — to je
zálohovací cesta, kterou běžná instalace nemá; tyhle rady přeskoč. ❔ tu znamená „dohled o zálohách nic neví“,
⛔ ne „záloha selhala“ a ⛔ ne „vše v pořádku“. Zálohy si hlídej sám (kontrola v `deploy/README.md` krok 10).

## 4️⃣ Modely — „běží nějaký model předpovědi?“

![Modely — server bez modelu](obrazky/DOH-07-modely.png)

- **Co ukazuje:** výzkumné modely předpovědi (A, B, C) a jejich stav.
- ⭐ **Na tvém serveru:** *„Model předpovědi není součástí instalace; GlucoBite počítá podle pevných pravidel.“*
  Stav `dormant` (spí) je správně. Modely se vyvíjejí odděleně a do aplikace se dostanou jen jako nová verze kódu.
  Návrh dávky i varování o klesající glykémii počítá appka podle pevných pravidel, ne modelem.
- **Kdy se hodí:** prakticky nikdy — stránka je hlavně pro vývoj. Karta „Registry modelů“ může být ⚠️ „Zhoršené“,
  protože balík modelu na serveru není; ⛔ není to porucha.

## 5️⃣ Chyby appky — „co se nejčastěji rozbíjí?“

![Chyby appky](obrazky/DOH-08-chyby.png)

- **Co ukazuje:** souhrn chyb ze dvou zdrojů — **mobil** (jen od lidí, kteří v appce povolili diagnostiku) a **server**
  (provozní log). Bez volného textu, bez zdravotních údajů, bez jmen. Okno 7 / 30 / 90 dní.
- **Proč:** po aktualizaci uvidíš, jestli najednou nepřibyla nová chyba.
- „🚧 Zatím neměříme“ u mobilu = nikdo diagnostiku nepovolil nebo zatím nic nepřišlo.

## 6️⃣ Potraviny — „co lidé nenašli?“

![Potraviny](obrazky/DOH-09-potraviny.png)

- **Co ukazuje:** čárové kódy a hledání, které v databázi potravin (Open Food Facts) **nic nenašly** — jen kód / dotaz
  a kolikrát, bez uživatele a času.
- **Kdy se hodí:** když chceš doplnit potravinu, kterou rodina často skenuje. „OFF neodpověděl“ = služba Open Food
  Facts neodpověděla (limit, výpadek) — ⛔ neznamená, že výrobek chybí.

## 7️⃣ Účty a souhlasy — „kolik lidí server používá?“

![Účty a souhlasy](obrazky/DOH-10-ucty-souhlasy.png)

- **Co ukazuje:** jen **počty** — uživatelé celkem, aktivní, neaktivní, správci; kolik lidí dalo který souhlas.
  Žádná jména, nejde rozkliknout na člověka.
- **Kdy se hodí:** kontrola, že pozvaný člen domácnosti opravdu vznikl a že správce je jen ten, kdo má být.

## 8️⃣ Studie — zvací kódy

![Studie](obrazky/DOH-11-studie.png)

- **Co ukazuje:** přehled **zvacích kódů** (štítek, kdy vznikl, kdy vyprší, kdy byl použit). Kód samotný se ukáže jen
  jednou při vydání; dohled ho nezná a **nevydává** (jen čte).
- **Kdy se hodí:** když pozvaný člověk hlásí, že mu kód nefunguje — uvidíš, jestli nevypršel nebo už nebyl použit.
- Štítky na snímku („zkusebna Jan Novák“) jsou vymyšlené.

## 9️⃣ Provenance — odkud data jsou

![Provenance](obrazky/DOH-12-provenance.png)

- **Co ukazuje:** technické údaje o odpovědi serveru (verze rozhraní, kdy data vznikla, jak jsou čerstvá).
- **Kdy se hodí:** jen při hledání chyby (např. když dohled ukazuje „zastaralé“ údaje).

---

## 🔔 Upozornění, když je se serverem něco špatně

Dohled umí volitelně poslat krátkou zprávu (např. do Home Assistantu), když backend neodpovídá, nechodí data apod.
⛔ Neposílá glykémie ani alarmy. Postup: [`NAVOD-UPOZORNENI-DOHLEDU-WEBHOOK.md`](NAVOD-UPOZORNENI-DOHLEDU-WEBHOOK.md).

## ⚠️ Pasti

| Co vidíš | Proč | Co dělat |
|---|---|---|
| přihlášení neprojde, i když heslo sedí | v prohlížeči jiná adresa než `localhost:8876` / `127.0.0.1:8876` (ochrana formuláře) | otevři přesně `http://localhost:8876` |
| stránka se nenačte, `/ready` = 503 | kontejner dohledu nepřečte klíč `service-key` | `python3 deploy/glucobite.py doctor`, pak `deploy/README-dohled.md` krok 1 |
| všude ❔ „nevíme“ | backend neodpovídá nebo je starší než dohled | stránka Systém; `docker compose … ps` |
| karty záloh ❔ | běžná instalace potvrzenky záloh nepíše | v pořádku, viz Systém výš |

🧪 Ověřeno 9. 11. 2026 na izolovaném zkušebním serveru (Docker, vymyšlená data): všech 9 stránek se načte (HTTP 200),
snímky výš. Na skutečném serveru jiného provozovatele nevyzkoušeno.

Kontakt: lukas@glucobite.app

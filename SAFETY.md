# Co GlucoBite umí a neumí (limity a odpovědnost)

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
>
> ⭐ **Hlavní princip: GlucoBite je DOPLŇKOVÁ aplikace.**
> Hlavní alarmy (nízká / vysoká glykémie, ztráta signálu) **musí zůstat zapnuté v oficiální aplikaci vašeho senzoru**
> (Dexcom, LibreLink, Syai apod.). GlucoBite je druhá pojistka, ne náhrada.

## 1. Co GlucoBite je a není

- 🛠️ Je to **aplikace ve vývoji**, kterou si každý **sestavuje a provozuje sám** (vlastní server, vlastní aplikace).
  Za nastavení, provoz, aktualizace a zálohy odpovídá ten, kdo instalaci provozuje.
- ⛔ **Nenahrazuje lékaře**, edukaci ani oficiální aplikace a zařízení výrobců.
- 💉 Aplikace **zobrazuje návrh dávky inzulinu**. Je to výpočet z hodnot, které jste zadali (poměry, citlivost, cíle,
  sacharidy). **O dávce rozhodujete vy**, ideálně s nastavením konzultovaným s lékařem. Špatné vstupy = špatný návrh.
- 🙋 Projekt je dobrovolný; vývojáři nemají přístup k vašim datům a nemohou vám pomoci v akutní situaci.

## 2. 🔔 Alarmy: kdy přijdou a kdy ne

> Tabulka popisuje **Sestavu 1.0.0** (aplikace 1.52.0, server 1.56.11).

Tabulka rozlišuje **příjem měření** a **výpočet upozornění v telefonu** (ověřeno) od **doručení skutečného alarmu**
(při výpadku vašeho serveru ověřené není). Primární alarmy nechte zapnuté v oficiální aplikaci senzoru.

| Situace | Alarm z GlucoBite v telefonu |
|---|---|
| Libre (LibreLinkUp), váš server běží | ✅ přijde |
| Libre (LibreLinkUp), **váš server neběží** | ✅ měření přijdou — telefon čte cloud LibreLinkUp sám a upozornění podle prahů počítá sám (jen s internetem v telefonu a se senzorem přihlášeným přímo v telefonu); doručení skutečného alarmu při výpadku serveru ověřené není; zvuk ověříte zkušebním alarmem |
| Syai (oficiální aplikace Syai v telefonu), server běží | ✅ přijde — telefon čte hodnoty Syai přímo v telefonu (přes Health Connect) |
| Syai, **váš server neběží** | ✅ měření přijdou — telefon čte Syai přímo v telefonu a upozornění podle prahů počítá sám; doručení skutečného alarmu při výpadku serveru ověřené není; zvuk ověříte zkušebním alarmem |
| Dexcom (Dexcom Share), váš server běží | ✅ přijde |
| Dexcom (Dexcom Share), aplikace na pozadí, **váš server neběží** | 🟡 telefon čte Dexcom Share sám i na pozadí a upozornění podle prahů počítá sám — ověřeno jen automatickými testy; doručení skutečného alarmu při výpadku serveru ověřené není; zvuk ověříte zkušebním alarmem |
| Přihlášení k vašemu serveru se nedá obnovit (síť, timeout, chyba serveru) | ✅ Libre a Syai: telefon čte senzor dál a jen přeskočí odeslání na server (zobrazí „server nedostupný“); upozornění počítá sám, doručení skutečného alarmu v této situaci ověřené není · 🟡 Dexcom: totéž — ověřeno jen automatickými testy |
| Server přihlášení **odmítl** (odhlášení), v telefonu chybí přihlášení, nebo se během čtení přepnul účet / server | ⛔ alarmy nechodí — aplikace na to upozorní |
| V telefonu není přihlášený žádný senzor | 🟡 hodnoty chodí jen ze serveru se zpožděním a alarmy se počítají z nich — aplikace to ukáže žlutým pruhem |
| Výpadek internetu nebo cloudu výrobce senzoru | ⛔ GlucoBite data nemá — pomůže jen oficiální aplikace senzoru |
| Telefon vybitý, vypnutý, agresivní úspora baterie | ⛔ alarm se může zpozdit nebo nepřijít |

💡 Alarm nízké glykémie si můžete v aplikaci vyzkoušet. Dokud hodnota zůstává pod prahem, alarm se ozve znovu nejdříve zhruba po 15 minutách, a to při dalším platném nízkém
měření; když měření chybí nebo je staré, opakování se může zpozdit.

## 3. Pravidla, která projekt dodržuje

1. 🔔 **Alarmová cesta nikdy za zámkem** — nezávisí na souhlasu, přepínači funkcí ani placení.
2. 🕳️ **Chybějící ≠ 0** — chybějící údaj se nemá počítat potichu jako nula; když aplikace dávku nenabídne, řekne proč.
   Známé výjimky v Sestavě 1.0.0 (jen zobrazení, ne výpočet dávky): upozornění po jídle může při chybějícím měření
   ukázat „CGM 0,0“ (známý problém V13) a náhled reportu „GMI 0,0 %“ (V14). Nula tam znamená „chybí data“.
3. 🧮 **Změny výpočtů** jen s výslovným schválením správce, se zlatými testy a s vyznačením v poznámkách k vydání.
4. 🗣️ **Texty upozornění a dávek** se mění stejně opatrně jako kód — mění význam.
5. 🤝 **Nekompatibilita verzí varuje, neblokuje.**
6. 📣 Každé vydání uvádí: mění výpočty ano/ne · mění alarmy ano/ne · pořadí aktualizace.
7. ⛔ Aplikace neexistuje ve verzi „bez návrhu dávky“ — zveřejňuje se celý kód tak, jak je.

## 4. Co doporučujeme vždy (popis odpovědnosti, ne slib)

- Mít zapnuté alarmy v **oficiální aplikaci senzoru**.
- Mít postup pro hypoglykémii od svého lékaře a pohotovostní sacharidy.
- Ověřovat podezřelé hodnoty glukometrem.
- Po každé aktualizaci zkontrolovat nastavení a příchod alarmů (zkouškou alarmu v aplikaci).
- Mít funkční **zálohu** svého serveru a vědět, jak ji obnovit.

## 5. Komunita není lékařská pomoc

Discussions, Issues ani žádný komunitní kanál **nejsou lékařská pomoc**. Ostatní uživatelé sdílejí zkušenosti se softwarem,
ne lékařské rady. Nastavení terapie (poměry, citlivost, cíle) konzultujte s lékařem.

## 6. Když se něco pokazí

- 🚑 **Akutní potíž:** jednejte podle plánu od lékaře, v nouzi volejte **155** (v EU **112**). Ne GitHub.
- 🐞 **Alarm nepřišel / přišel špatně / podezřelý návrh dávky:** formuláře „Alarm nepřišel / přišel špatně“ nebo „Návrh dávky / výpočet nesedí“ v Issues —
  **bez osobních údajů** (žádné glykémie, dávky, snímky grafů). Správce se ozve soukromě, pokud bude potřeba víc.
- 🔐 **Zranitelnost:** soukromě podle [SECURITY.md](SECURITY.md).

---

### English

> **GlucoBite is an application in development. You build it and use it at your own risk.**

**GlucoBite is a companion app.** Keep the primary alarms enabled in your sensor's official app. It does not replace your
doctor and is built and run by each user on their own server; whoever runs an installation is responsible for its setup,
updates and backups. It shows a **calculation based on your own settings** — you decide on the dose according to your doctor's plan.
This page describes **Sestava 1.0.0** (app 1.52.0, server 1.56.11). When your server is down, the phone keeps
receiving readings (Libre and Syai; for Dexcom the phone reads Dexcom Share directly, also in the background, verified by
automated tests only) and evaluates thresholds itself. Actual alarm delivery during a server outage has not been verified;
use the test alarm and keep the primary alarms enabled in your sensor's official app. If the server rejects your login or no sensor is signed in on the phone, the app
tells you. Internet or vendor cloud outages are not covered. Community channels are not medical care. In an emergency
call **112**.

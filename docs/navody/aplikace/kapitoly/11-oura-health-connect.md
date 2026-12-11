# 💍 11 · Zdraví & wearables: Oura, Health Connect, priorita zdrojů

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> Kód kapitoly: **A11**. Snímky: Zkušebna. ⚠️ Prsten Oura ani Health Connect s daty tu nebyly k dispozici — snímky ukazují
> obrazovky nastavení a stav „nepřipojeno“.
> Snímky jsou z verze aplikace **1.41.0**; aktuální verze je **1.52.0** (Sestava 1.0.0, 8. 12. 2026), takže některé obrazovky u vás mohou vypadat trochu jinak.

## 🎯 Co budete umět

Říct aplikaci, které zdroje používáte, připojit prsten **Oura** a **Health Connect** (Android) a zvolit, kterému zdroji věřit u kroků, spánku, tepu.

## 👣 Kroky

### KROK 1 — Moje zdroje dat  (kód kroku: `A11-K1`)

**Proč:** aplikace hlídá výpadky jen u zdrojů, které používáte, a ty ostatní neukazuje.

**Udělejte:** **Menu → Zdraví & wearables → Moje zdroje dat**: u každého zdroje **Používám / Dočasně nehlídat / Nepoužívám**.

![Zdraví & wearables](../obrazky/10-A10-K1-zdravi-wearables.png)

### KROK 2 — Připojená zařízení  (kód kroku: `A11-K2`)

**Udělejte:** posuňte dolů na **Připojená zařízení**: **Oura Ring**, **Připojit hodinky Garmin** (kapitola 10), **Health Connect**.

| Seznam zařízení | Oura (server bez nastavení) |
|---|---|
| ![Připojená zařízení](../obrazky/11-A11-K2-pripojena-zarizeni.png) | ![Oura](../obrazky/11-A11-K2b-oura.png) |

**Uvidíte:** u Oura buď přihlášení k účtu Oura, nebo „**Oura na tomto serveru není nastavená** (správce musí doplnit přístup)“ —
přístup k Oura doplňuje do nastavení serveru jeho správce — návod [Nastavení serveru pro správce](/navody/server/nastaveni-serveru-spravce), část 1.

### KROK 3 — Health Connect  (kód kroku: `A11-K3`)

**Udělejte:** **Health Connect** → **Povolit přístup** a v systémovém okně povolte požadovaná oprávnění (kroky, spánek, tep, klidový tep,
saturace, spálené kalorie). **Otevřít Health Connect nastavení** otevře systémovou aplikaci.

![Health Connect](../obrazky/11-A11-K3-health-connect.png)

**Uvidíte:** místo „Oprávnění potřeba“ stav povoleno. ℹ️ Body Battery a stres přes Health Connect nejdou (zůstávají v Garmin Connect).

### KROK 4 — Priorita zdrojů  (kód kroku: `A11-K4`)

**Udělejte:** **Zdroje dat – priorita**: **Automaticky** (pořadí Oura → Garmin → Health Connect) nebo **Přednostně Oura / Garmin / Health Connect**.

![Zdroje dat – priorita](../obrazky/11-A11-K4-priorita-zdroju.png)

**Když ne:** hodnoty na Přehledu zdraví vypadají „dvakrát“ nebo jinak než v hodinkách ⇒ zkontrolujte prioritu a stáří dat.

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚11 Zdraví & wearables‘. Používám <Oura / Health Connect / Garmin>. U **KROKU <číslo> (A11-K…)** vidím: `<stav>`.“*

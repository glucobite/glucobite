# 📊 09 · Statistiky a report pro lékaře

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> Kód kapitoly: **A09**. Snímky: Zkušebna, vymyšlená pacientka (14 dní vymyšlených dat). Report na snímku je otevřený v prohlížeči
> počítače ze zkušebního serveru. Snímek upozornění „Lékař se k odkazu nejspíš nedostane“ je ze zkušebního APK `1.46.0`
> (12. 11. 2026) s vymyšlenou adresou serveru končící na `.ts.net`, ostatní z dřívější verze.

## 🎯 Co budete umět

Prohlížet statistiky za den / týden / měsíc / 3 měsíce a vytvořit **report pro lékaře** jako odkaz (HTML s grafy, tisk do PDF) a CSV export.

## 👣 Kroky

### KROK 1 — Statistiky  (kód kroku: `A09-K1`)

**Udělejte:** spodní lišta **Statistiky**. Nahoře **Den / Týden / Měsíc / 3 měsíce** (7, 30, 90 dní). Posouvejte dolů.

| Zásoby a inzulin | Glykémie a čas v rozmezí | IOB, kategorie jídel |
|---|---|---|
| ![Statistiky](../obrazky/09-A09-K1-statistiky.png) | ![Glykémie — přehled](../obrazky/09-A09-K1b-statistiky-glykemie.png) | ![IOB a kategorie](../obrazky/09-A09-K1c-statistiky-iob.png) |

**Uvidíte:** zásoby (na kolik dní vydrží), denní **krátký / dlouhý inzulin**, **Glykémie — přehled** (průměr, GMI, CV, SD, počet měření),
**Čas v rozmezí**, **TIR trend po dnech**, **IOB × Glykémie**, **průměrné dávkování dle kategorie jídla** a dole **Co tu zatím není**
(co chybí a proč, např. „Stres × Glykémie — potřebuje aspoň 10 párování s Garminem“). U grafů je ikona **Vysvětlení**.

- **TIR** (čas v rozmezí) — kolik procent času byla glykémie ve vašem cílovém rozmezí.
- **GMI** — odhad HbA1c spočítaný z průměrné glykémie ze senzoru. Je to odhad; od laboratorního HbA1c se může lišit.
- **SD** (směrodatná odchylka) — jak moc glykémie kolísá kolem průměru.
- **CV** (variační koeficient) — totéž kolísání vyjádřené v procentech průměru (SD děleno průměrem).
- **TITR 3,9–7,8** — čas v užším rozmezí s pevnými hranicemi 3,9–7,8 mmol/l (aplikace ho ukazuje u pruhu času v rozmezí).
- **AGP** (v reportu) — souhrnný graf glykémie za víc dní přes sebe, aby byl vidět typický den.

Další pojmy vysvětluje [Slovníček](/slovnicek). Co čísla znamenají pro vaši léčbu, proberte se svým lékařem.

**Když ne:** čísla se liší od karty na Přehledu ⇒ jiné období a jiný výpočet (Přehled počítá body ve zvoleném okně). Statistiky jen zobrazují — opravy dělejte v Deníku.

### KROK 2 — Náhled reportu  (kód kroku: `A09-K2`)

**Udělejte:** **Menu → Export pro lékaře**, zvolte **14 / 30 / 90 dní** → **Načíst náhled**.

| Výběr období | Náhled |
|---|---|
| ![Export pro lékaře](../obrazky/09-A09-K2-export-pro-lekare.png) | ![Náhled reportu](../obrazky/09-A09-K2b-nahled-reportu.png) |

**Uvidíte:** **Kompletnost druhů dat** a zvlášť **Dny s daty** (např. „13 z 14“) a **CGM přehled** (TIR, GMI, CV, průměr — zkratky vysvětluje rámeček v [KROKU 1](#a09-k1)).

### KROK 3 — Vytvořit odkaz  (kód kroku: `A09-K3`)

**Proč:** lékař otevře report v prohlížeči, bez aplikace a bez přihlášení.

**Udělejte:**
1. Před reportem načtěte dávky z pera a zkontrolujte jídla (aplikace to připomene).
2. **Vygenerovat report** → přečtěte upozornění „**Vznikne veřejný odkaz**“ → **Rozumím, vytvořit odkaz**.
3. Pokud máte data ze zařízení, která nepoužíváte, aplikace se zeptá **Vynechat** / **Zahrnout** (platí jen pro tento report).

| Před generováním | Hotovo |
|---|---|
| ![Před generováním reportu](../obrazky/09-A09-K3-pred-vytvorenim.png) | ![Report vygenerován](../obrazky/09-A09-K3c-report-hotovy.png) |

**Uvidíte:** „**Report vygenerován** — Platí ještě 47 h — do …“ (datum a čas konce platnosti), tlačítka **Otevřít v prohlížeči**, **Sdílet odkaz**, **Exportovat CGM data (CSV)**, **Exportovat inzulín (CSV)**.

⚠️ **Kdokoli s odkazem může po dobu platnosti zobrazit vaše údaje.** Posílejte ho jen lékaři. Vytvoření odkazu ho nikomu samo neposílá.

Otevře lékař odkaz i u vašeho serveru? Záleží na tom, jak je server připojený — viz [Jak dostat report k lékaři](#report-k-lekari).

### KROK 4 — Report v prohlížeči  (kód kroku: `A09-K4`)

**Uvidíte:** hlavičku se jménem z profilu (např. „Jan Novák · 38 let“) a obdobím, **Čas v rozmezí**, souhrn pro lékaře, grafy (AGP — typický den z více dní přes sebe, dny, dávky). Trvalé uložení: **Ctrl+P → Uložit jako PDF**
(nebo tlačítko **Tisknout / Uložit PDF**).

![Report v prohlížeči](../obrazky/09-A09-K4-report-v-prohlizeci.png)

### KROK 5 — Zneplatnit odkaz  (kód kroku: `A09-K5`)

**Udělejte:** **Menu → Export pro lékaře → Vydané odkazy** — uvidíte, co jste vydali, kolik zbývá do vypršení, a odkaz můžete **zneplatnit**.

## Jak dostat report k lékaři

Odkaz na report vede na **váš** server. Lékař ho otevře jen tehdy, když je váš server vidět z internetu. Záleží tedy
na tom, jak je server připojený (varianty A–E z návodů k serveru).

⭐ **U domácího serveru přes Tailscale (doporučená cesta) lékař odkaz neotevře — pošlete mu PDF.** Aplikace vás na to
sama upozorní. PDF uložíte z reportu v prohlížeči: **Tisknout / Uložit PDF → Uložit jako PDF**.

| Jak je server připojený | Otevře lékař odkaz? | Upozorní aplikace? <span class="gb-stitek gb-stitek-verze" title="Upozornění „Lékař se k odkazu nejspíš nedostane“ je v aplikaci od verze 1.45.0.">🆕 od APK 1.45.0</span> | Co dělat |
|---|---|---|---|
| ⭐ **A** doma + Tailscale (`….ts.net`) — [návod](/navody/server/tailscale) | ⛔ ne — jen zařízení ve vaší síti Tailscale | ✅ ano | pošlete **PDF** |
| **B** pronajatý server (VPS) s vlastní doménou — [návod](/navody/server/vps) | ✅ ano | ne (adresa je veřejná) | odkaz, nebo PDF |
| **C** doma + veřejná IP + DDNS + port 443 | ✅ ano, když funguje přesměrování portu | ne | odkaz, nebo PDF |
| **D** Cloudflare Tunnel | ✅ ano — obsah reportu ale jde přes Cloudflare nešifrovaně | ne | odkaz, nebo PDF |
| **E** Tailscale Funnel | ✅ jen se zapnutým Funnel (s GlucoBite nevyzkoušeno) | ✅ ano („pokud nemáte zapnutý Tailscale Funnel“) | jistota je **PDF** |
| jen domácí síť (`192.168.x.x`, `….local`) | ⛔ ne | ✅ ano | pošlete **PDF** |

Varianty C, D a E jsou jen pro pokročilé: [Přístup zvenku pro pokročilé](/navody/server/pristup-pro-pokrocile).

**Upozornění v aplikaci:** když odkaz míří na soukromou adresu — síť Tailscale (`100.x.x.x` nebo adresa končící na
`.ts.net`), domácí nebo místní síť (`192.168.x.x`, `….local` apod.) — nebo když odkaz adresu serveru vůbec neobsahuje
(správce serveru nenastavil veřejnou adresu), ukáže aplikace pod „Report vygenerován“ větu **„Lékař se k odkazu nejspíš
nedostane“** a kroky pro PDF. Nic nezakazuje — odkaz jde sdílet dál. U adres `….ts.net` aplikace nepozná, jestli máte
zapnutý Tailscale Funnel, proto píše „nejspíš“.

![Report vygenerován — Lékař se k odkazu nejspíš nedostane](../obrazky/09-A09-K3d-upozorneni-dosah-odkazu.png)

### PDF pro lékaře přes prohlížeč

GlucoBite **vlastní PDF nevyrábí**. PDF uloží **váš prohlížeč** ze stejné stránky reportu, kterou by viděl lékař —
proto jsou v něm stejná čísla i grafy.

1. 📱 **Menu → Export pro lékaře** → období → **Vygenerovat report** → **Rozumím, vytvořit odkaz**.
2. V listu „Report vygenerován“ klepněte na **Otevřít v prohlížeči**. Telefon je ve vaší síti, takže report otevře.
3. V reportu dole klepněte na **Tisknout / Uložit PDF**. Na počítači stačí **Ctrl+P**. V telefonu případně menu
   prohlížeče **Sdílet → Tisk**.
4. Jako tiskárnu zvolte **Uložit jako PDF** → **Uložit**.
5. Otevřete PDF a zkontrolujte, že jsou v něm **grafy** a celé období.
6. Pošlete PDF lékaři e-mailem (nebo zprávou).

✅ ověřeno na telefonu s Androidem (Chrome), 7. 12. 2026

**Když ne:**
- tlačítko tisku nevidíte ⇒ menu prohlížeče → **Sdílet → Tisk**;
- v PDF chybí grafy ⇒ počkejte, až se stránka načte celá, a tiskněte znovu; případně zkuste prohlížeč na počítači;
- report se neotevře ani v telefonu ⇒ zkontrolujte, že v telefonu běží Tailscale (varianta A), nebo že jste doma
  (jen domácí síť).

PDF obsahuje vaše zdravotní údaje. Na rozdíl od odkazu **nevyprší** a **nejde zneplatnit**. Posílejte ho jen lékaři.

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚09 Statistiky a report‘. U **KROKU <číslo> (A09-K…)** aplikace píše: `<hláška>`. Co to znamená?“*
⛔ Odkaz na report do AI nevkládejte (obsahuje vaše údaje).

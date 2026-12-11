# 📱 Návod k aplikaci GlucoBite

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
>
> GlucoBite je **doplňková** aplikace — hlavní alarmy nechte vždy zapnuté v oficiální aplikaci svého senzoru.
> Co aplikace umí a neumí: `SAFETY.md` v kořeni repozitáře.

## 🧭 Pro koho je návod

Pro každého, kdo už má **vlastní server GlucoBite** (postup v `deploy/README.md`) a **sestavenou aplikaci** v telefonu
s Androidem (postup v `docs/navody/apk-sestaveni/NAVOD.md`). Návod vás provede aplikací od prvního
spuštění po pokročilé funkce.

## 📸 Snímky v návodu

- Všechny snímky jsou z **testovacího prostředí projektu** (v textu „Zkušebna“) s **vymyšlenými daty** — vymyšlený
  uživatel *Jan Novák*, e-maily na doméně `example.com`, 14 dní vymyšlených glykémií, jídel a dávek. Žádná skutečná data.
- Na snímcích je vymyšlená adresa serveru `https://glucobite.xxxx.ts.net` (u starších snímků adresa testovacího serveru
  `http://10.0.2.2:18765`) a verze s příponou `-dev` — vy uvidíte adresu
  **svého** serveru a svou verzi.
- Část funkcí nešla v testovacím prostředí vyzkoušet naostro (NFC pero, skutečné přihlášení k senzoru, Oura) —
  kapitola to vždy na začátku řekne.

## 🧩 Jak je návod napsaný

Každý krok má **kód** (např. `A03-K2`) a stejné části: **Proč** → **Udělejte** → **Uvidíte** → **Když ne**.
Když se zaseknete, můžete kapitolu i s kódem kroku dát svému AI pomocníkovi — na konci kapitol je připravená věta.

## 🗺️ Kapitoly

Přehled všech 14 kapitol je v [KAPITOLY.md](KAPITOLY.md). Začněte kapitolou
[01 · První spuštění a průvodce](kapitoly/01-prvni-spusteni-a-pruvodce.md).

## ⌚ Hodinky Garmin

Sestavení widgetu a ciferníku má vlastní návod v samostatném repozitáři **`glucobite-garmin`**
(<https://github.com/glucobite/glucobite-garmin>, soubor `docs/navody/hodinky-sestaveni/NAVOD.md`).
V tomto návodu je jen část v telefonu: [kapitola 10](kapitoly/10-garmin-hodinky.md).

## ✉️ Když krok nesedí

Když narazíte na krok, který nesedí, napište nám (viz `SUPPORT.md`) —
s kódem kroku a bez osobních údajů.

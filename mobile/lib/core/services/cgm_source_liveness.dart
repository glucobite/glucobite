/// ════════════════════════════════════════════════════════════════════════
/// INVARIANT APLIKACE (2026-07-30, po smoke testu majitele):
///
///        ⚠️  MINIMÁLNĚ JEDEN CGM ZDROJ MUSÍ BÝT VŽDY ŽIVÝ.  ⚠️
///
/// Když neplatí, uživatel MUSÍ vidět červený banner na dashboardu A dostat
/// notifikaci. Bez živého zdroje totiž nefungují hodnoty v reálném čase ANI
/// alarmy — a to je bezpečnostní, ne kosmetický problém.
/// ════════════════════════════════════════════════════════════════════════
///
/// ## Proč tenhle soubor existuje
///
/// Původní detekce (29. 7.) hlídala **příznaky SELHÁNÍ** („rozbilo se to?").
/// Ty ale vzniknou jen tam, kde zdroj předtím fungoval → na čerstvé instalaci
/// pojistka mlčela. Oprava 30. 7. přešla na **pozitivní kontrolu stavu**
/// („funguje to?"), ale měla zdroje natvrdo (Dexcom + Libre).
///
/// Tenhle registr to zobecňuje: **přidání nového CGM zdroje = přidání jedné
/// položky do [_sources]**, a pojistka ho pokryje AUTOMATICKY. Bez toho by
/// nový zdroj způsobil tu nejhorší variantu chyby — pojistka by hlásila
/// „žádný zdroj" i když nový zdroj jede → falešný poplach → uživatel se
/// naučí banner ignorovat → skutečné odpojení přehlédne.
///
/// Detail a pravidlo: `docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md`.
///
/// ## ⚠️ Omezení: JEN POPŘEDÍ
///
/// Některé kontroly čtou `FlutterSecureStorage` (trezor), do kterého
/// background isolát spolehlivě nevidí. Tenhle registr proto vyhodnocuje
/// **popředí** a výsledek zrcadlí do `PrefKeys.cgmNoLiveSourceAt`, odkud ho
/// background loop čte a posílá notifikaci.
library;

import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/core/services/user_settings_service.dart';

/// Identita jednoho CGM zdroje — nezávislá na tom, jestli je právě přihlášený.
///
/// Oddělené od [CgmSourceLiveness], protože „kdo to je" potřebují i místa,
/// která nemají po ruce `UserSettingsService`/`SharedPreferences` — hlavně
/// PRIORITA ZDROJE (`cgm_source_priority.dart`), která jen mapuje sloupec
/// `glucose_readings.source` na zdroj a nabízí jeho jméno do nastavení.
class CgmSourceDescriptor {
  const CgmSourceDescriptor({
    required this.id,
    required this.label,
    required this.sourceValues,
  });

  /// Stabilní technický identifikátor (do logů/diagnostiky a do preferencí).
  ///
  /// ⚠️ MUSÍ SE SHODOVAT s `CgmSourceGuard.id` v serverovém registru
  /// `backend/services/cgm_ingest_guard.py` — pod tímhle ID se priorita
  /// ukládá do `user_profiles.data_source_preferences["cgm"]["preferred"]`
  /// a čte ji OBĚ strany. Přejmenování = tichá ztráta nastavení uživatele.
  final String id;

  /// Jméno pro uživatele (do textu varování i do výběru priority).
  final String label;

  /// Hodnoty sloupce `glucose_readings.source`, které tenhle zdroj zapisuje.
  /// (Shodné s `CgmSourceGuard.source_values` na serveru.)
  final List<String> sourceValues;
}

/// Jeden CGM zdroj z pohledu „je právě teď přihlášený a schopný dodávat data?".
///
/// [isLive] NESMÍ házet — musí sama ošetřit chyby a v nejistotě vrátit `false`
/// (fail-safe směr: raději varuj, než abys mlčel).
class CgmSourceLiveness {
  const CgmSourceLiveness({
    required this.descriptor,
    required this.isLive,
  });

  final CgmSourceDescriptor descriptor;

  String get id => descriptor.id;
  String get label => descriptor.label;

  /// Vrací `true`, když je zdroj přihlášený a schopný dodávat data.
  final Future<bool> Function() isLive;
}

/// Registr všech CGM zdrojů, které umí dodávat data do telefonu.
class CgmSourceRegistry {
  const CgmSourceRegistry._();

  /// ⭐ INT01 (Q16 B, V1-B 25. 9. 2026): `true` = uložený člověk v LLU účtu
  /// už NENÍ a data se neberou. Zapisuje `LibreLinkUpService.fetchConnections`,
  /// maže se, jakmile je člověk zase v seznamu (nebo při odpojení).
  /// Libre pak NENÍ živý zdroj ⇒ banner + notifikace „žádný živý zdroj"
  /// (*„zmizí-li ⇒ data se přestanou brát a appka to řekne"*).
  static const String prefLluPatientMissingKey = 'llu_patient_missing';

  /// ╔══════════════════════════════════════════════════════════════════╗
  /// ║  PŘIDÁVÁŠ NOVÝ CGM ZDROJ? PŘIDEJ HO SEM — A JE HOTOVO.          ║
  /// ║  Banner na dashboardu, notifikace na pozadí I VÝBĚR PRIORITY    ║
  /// ║  ZDROJE ho pak pokryjí automaticky.                              ║
  /// ║  NIKDE JINDE UŽ NIC MĚNIT NEMUSÍŠ.                               ║
  /// ╚══════════════════════════════════════════════════════════════════╝
  ///
  /// Zdroj pravdy musí být STEJNÝ, jaký ukazuje obrazovka Senzory — jinak
  /// bude UI tvrdit „nepřipojeno" a pojistka mlčet (přesně původní bug).
  ///
  /// `sourceValues` musí odpovídat tomu, co daný poller reálně zapisuje do
  /// `glucose_readings.source` (viz `libre_link_up_service.dart`,
  /// `dexcom_share_service.dart`). Hodnoty, které už žádný poller nezapisuje,
  /// ale mohou ležet v historii, jsou v [historickeZdrojeBezOdesilani].
  static const List<CgmSourceDescriptor> catalog = [
    _libre,
    _dexcom,
    _syai,
    // ── MÍSTO PRO DALŠÍ ZDROJ ───────────────────────────────────────────
    // Např. přímé BLE čtení Dexcom ONE+ (#197), Medtronic, Nightscout…
    // Vzor: konstanta níž (id shodné se serverem + label + sourceValues)
    // a jeden řádek sem + jeden do `_sources` (liveness).
  ];

  // ── Libre (LibreLinkUp) ───────────────────────────────────────────────
  // Sloučeny VŠECHNY Libre cesty (LLU / BLE / NFC / Juggluco most) do jednoho
  // zdroje — jde pořád o TENTÝŽ senzor na paži, arbitrovat mezi nimi nedává
  // smysl (duální readout by naskočil mezi dvěma režimy téhož čidla).
  // 🗑️ NEW22 (O2, 26. 9. 2026): most Juggluco odstraněn — nové řádky
  // `juggluco_bridge` už nevznikají. Hodnota tu ZŮSTÁVÁ kvůli historickým
  // řádkům v lokální DB (⛔ nemazat: jsou to změřené glykémie téhož Libre),
  // aby je grafy / statistiky dál řadily k Libre. Na alarmy ani výběr
  // priority to vliv nemá: nabízí se jen ID z [catalog] (Libre, Dexcom, Syai).
  static const CgmSourceDescriptor _libre = CgmSourceDescriptor(
    id: 'libre_linkup',
    label: 'Libre',
    sourceValues: [
      'libre_api',
      'libre2',
      'libre3',
      'libre_ble',
      'ble',
      'nfc',
      'juggluco_bridge',
    ],
  );

  // ── Dexcom (Share) ────────────────────────────────────────────────────
  static const CgmSourceDescriptor _dexcom = CgmSourceDescriptor(
    id: 'dexcom_share',
    label: 'Dexcom',
    sourceValues: ['dexcom_share', 'dexcom_g7'],
  );

  // ── Syai (broadcast z oficiální aplikace Syai) ───────────────────────
  // 🔌 Vlna Syai (S1, 27. 10. 2026, runbook vlny §3.4): plnohodnotná třetí
  // volba senzoru. ID `syai` = server `CgmSourceGuard.id`, hodnota `syai_app`
  // = `glucose_readings.source` (⛔ NIKDY nepřejmenovat). Bez téhle položky by
  // Syai v alarmech vedle Libre / Dexcom CHYBĚL (výběr alarmu jde nad
  // registrem).
  static const CgmSourceDescriptor _syai = CgmSourceDescriptor(
    id: SyaiKlice.idZdroje,
    label: SyaiKlice.popisek,
    sourceValues: [SyaiKlice.zdrojGlykemie],
  );

  /// 🗑️ NEW22 (O2, 26. 9. 2026): hodnoty `glucose_readings.source` zrušených
  /// zdrojů. Historické řádky zůstávají v telefonu (štítek na dashboardu),
  /// ale ⛔ NEPOSÍLAJÍ se na server — ten je nezná (dnes 422 na celou dávku ⇒
  /// zablokovaly by i ostatní glykémie, DK11; po V5-Z2 je odmítá po
  /// položkách). Backlog ⏸️ „Juggluco most — možná někdy".
  static const Set<String> historickeZdrojeBezOdesilani = <String>{
    'juggluco_bridge',
  };

  /// Zdroj podle hodnoty `glucose_readings.source`. `null` = ruční zadání,
  /// mock nebo neznámý zdroj — do arbitráže mezi senzory takový řádek nepatří.
  static CgmSourceDescriptor? forSourceValue(String? sourceValue) {
    if (sourceValue == null || sourceValue.isEmpty) return null;
    for (final d in catalog) {
      if (d.sourceValues.contains(sourceValue)) return d;
    }
    return null;
  }

  /// Zdroj podle jeho ID (to, co je uložené v preferencích).
  static CgmSourceDescriptor? byId(String? id) {
    if (id == null || id.isEmpty) return null;
    for (final d in catalog) {
      if (d.id == id) return d;
    }
    return null;
  }

  static List<CgmSourceLiveness> _sources({
    required UserSettingsService settings,
    required SharedPreferences prefs,
  }) {
    return [
      // Pořadí odpovídá [catalog] — Dexcom stav je v secure storage, Libre
      // v prefs; obojí je jen „jsme přihlášení?", ne dostupnost dat.
      CgmSourceLiveness(
        descriptor: _libre,
        isLive: () async {
          try {
            // Token+patientId zrcadlí LibreLinkUpService.login() do prefs,
            // protože z nich čte i background loop. Prázdný = nepřihlášeno.
            final token =
                prefs.getString(BackgroundCgmService.prefLluTokenKey) ?? '';
            final patient =
                prefs.getString(BackgroundCgmService.prefLluPatientIdKey) ?? '';
            // INT01: sledovaný člověk z účtu zmizel ⇒ data nejdou ⇒ NEživý.
            final patientMissing =
                prefs.getBool(prefLluPatientMissingKey) ?? false;
            return token.isNotEmpty && patient.isNotEmpty && !patientMissing;
          } catch (_) {
            return false;
          }
        },
      ),
      CgmSourceLiveness(
        descriptor: _dexcom,
        isLive: () async {
          try {
            return await settings.isDexcomConnected();
          } catch (_) {
            return false; // fail-safe: neznámý stav = nepovažuj za živý
          }
        },
      ),
      // Syai nemá přihlášení — jediná poctivá pozitivní detekce je
      // „zapnuto A poslední hodnota čerstvá (≤ 15 min)". Mlčí-li ⇒ NEživý ⇒
      // banner + notifikace (S8, DK11). Vypnuté Syai = neživé (jako
      // nepřihlášený Dexcom) — na alarmy Libre / Dexcom to vliv nemá.
      CgmSourceLiveness(
        descriptor: _syai,
        isLive: () async {
          try {
            return SyaiNastaveni.jeZivy(prefs, DateTime.now());
          } catch (_) {
            return false;
          }
        },
      ),
    ];
  }

  /// Jména zdrojů, které jsou právě teď živé. Prázdný seznam = **porušený
  /// invariant** (nikdo nedodává data).
  static Future<List<String>> liveSourceLabels({
    required UserSettingsService settings,
    required SharedPreferences prefs,
  }) async {
    final live = <String>[];
    for (final s in _sources(settings: settings, prefs: prefs)) {
      if (await s.isLive()) live.add(s.label);
    }
    return live;
  }

  /// Splňuje se invariant „aspoň jeden zdroj je živý"?
  static Future<bool> anyLive({
    required UserSettingsService settings,
    required SharedPreferences prefs,
  }) async {
    final live = await liveSourceLabels(settings: settings, prefs: prefs);
    return live.isNotEmpty;
  }

  /// Jména VŠECH známých zdrojů — pro text varování, ať uživatel ví, co má
  /// hledat v Nastavení → Senzory.
  ///
  /// Čte ze STEJNÉHO [_sources] jako kontrola samotná, takže se seznam nemůže
  /// rozejít s realitou (žádná ručně udržovaná kopie = žádný drift).
  static List<String> allLabels({
    required UserSettingsService settings,
    required SharedPreferences prefs,
  }) =>
      _sources(settings: settings, prefs: prefs)
          .map((s) => s.label)
          .toList(growable: false);
}

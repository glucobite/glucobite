/// 🔔 Tři upozornění na blížící se lhůtu — ⭐ a pak **ticho**.
///
/// ═══════════════════════════════════════════════════════════════════════════
/// 🔴 PROČ TENHLE SOUBOR VZNIKL (19. 9. 2026)
/// ═══════════════════════════════════════════════════════════════════════════
///
/// Majitel: *„aby se to nestalo jakoby náhodou někomu :-("*
///
/// `ReconsentService` měl strop *„3× a dost"* už od 8/2026 — ⛔ jenže to byl
/// **dialog v appce**. ⇒ Kdo appku deset dní neotevřel (dovolená, rozbitý
/// telefon), dostal **nula** upozornění, a přitom mu lhůta celou dobu běžela.
/// ⛔ Zastavilo by se mu zpracování, aniž by kdy viděl jediné slovo.
///
/// ⇒ Tohle je ta chybějící půlka: **notifikace pro člověka, který appku
/// neotevře**. „Pásek i kšandy."
///
/// ═══════════════════════════════════════════════════════════════════════════
/// ⭐⭐ TŘI, A PAK UŽ NIKDY
/// ═══════════════════════════════════════════════════════════════════════════
///
/// | Kdy | Co říká |
/// |---|---|
/// | **1. den** | změnili jsme znění, podívejte se |
/// | **v půlce** | zbývá N dní, a **tohle** se pozastaví |
/// | **poslední den** | poslední připomenutí, zítra to pozastavíme |
/// | **potom** | 🔇 **ticho — navždy pro tuhle verzi** |
///
/// ⚖️ Souhlas musí být **svobodně udělený** (GDPR čl. 7). Donekonečna
/// opakovaná výzva je nátlak ⇒ souhlas pod ním nemusí být platný — tedy
/// **horší než žádný**. ⭐⭐ *Připomínka je tlak. Oznámení o stavu je
/// informace.* Tenhle soubor dělá to první, a proto má strop.
///
/// ⛔ Oznámení o **už nastalém** zastavení sem ⛔ NEPATŘÍ a strop se na něj
/// ⛔ nevztahuje — na to je trvalý pásek na dashboardu.
///
/// ═══════════════════════════════════════════════════════════════════════════
/// ⏰ PROČ SE PLÁNUJE DOPŘEDU, ⛔ A NEBUDÍ SE APPKA
/// ═══════════════════════════════════════════════════════════════════════════
///
/// Notifikace se **naplánují na absolutní časy** přes
/// [ScheduledNotificationQueue] (přesný OS budík + fronta jako pojistka).
/// ⇒ Dorazí, i když appka mezitím ⛔ **vůbec neběží** — což je celý smysl.
///
/// 🪤 ⛔ Alternativa „ptát se každých 5 minut v background smyčce" by přidala
/// práci do cesty, která už jednou spadla na **Out Of Memory** (8. 9. 2026).
/// ⭐ Do pozadí se ⛔ nepřidává ani řádek bez měření.
///
/// ═══════════════════════════════════════════════════════════════════════════
/// ⛔ A NEJDŮLEŽITĚJŠÍ POJISTKA: NESMÍME HROZIT NAPRÁZDNO
/// ═══════════════════════════════════════════════════════════════════════════
///
/// Všechno tady visí na [LhutaObnoveni.maCoRict] — tedy na tom, že server
/// variantu C **opravdu má zapnutou**. Dokud ji nemá, po lhůtě se ⛔ nestane
/// nic ⇒ notifikace *„za 5 dní vám zastavíme…"* by byla **lež**.
/// ⭐⭐ *Věta, kterou kód neumí splnit, je lež — i když je to hrozba.*
library;

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/data/models/consent_info.dart';

/// Jedna naplánovaná připomínka — ⭐ jen data, ať jde otestovat bez pluginu.
@immutable
class PlanovanaPripominka {
  const PlanovanaPripominka({
    required this.poradi,
    required this.fireAt,
    required this.title,
    required this.body,
  });

  /// 1, 2 nebo 3. ⛔ Nikdy víc — viz strop v hlavičce.
  final int poradi;
  final DateTime fireAt;
  final String title;
  final String body;

  @override
  String toString() => 'PlanovanaPripominka($poradi, $fireAt, "$title")';
}

class ReconsentNotifikace {
  ReconsentNotifikace._();

  /// 🔇 Strop. ⛔ Nezvyšovat bez právního rozmyslu — viz hlavička.
  static const int maxPripominek = 3;

  static const String channelId = 'reconsent_lhuta';
  static const String channelName = 'Souhlasy — připomenutí';
  static const String channelDesc =
      'Upozornění, že čeká nové znění souhlasu a kdy vyprší lhůta';

  /// ⭐ Vlastní rozsah ID, ⛔ ať se nesrazí s pizza efektem ani se senzorem.
  static const int baseNotificationId = 7300;

  static String naplanovanoKlic(int verze) => 'reconsent_notif_planovano_v$verze';

  // ─────────────────────────────────────────────────────────────────────
  // ⭐ ČISTÝ VÝPOČET — ⛔ bez pluginu, bez prefs, bez hodin.
  //   Přesně tahle funkce se testuje; zbytek je jen instalatérství.
  // ─────────────────────────────────────────────────────────────────────

  /// Co a kdy poslat. ⭐ Prázdný seznam = ⛔ **neposílat nic**.
  ///
  /// [ted] se předává schválně — ⭐⭐ *test, který drží pravdu jen v den, kdy
  /// byl napsán, ⛔ není pojistka, je to odpočet.*
  static List<PlanovanaPripominka> naplanuj({
    required LhutaObnoveni lhuta,
    required DateTime ted,
    required List<String> nazvyUcelu,
  }) {
    // ⛔ Vypnuto / bez čísel ⇒ ⛔ ANI SLOVO. Viz hlavička.
    if (!lhuta.maCoRict) return const [];
    final zbyva = lhuta.nejmeneDnu;
    final celkem = lhuta.lhutaDnu;
    if (zbyva == null || celkem == null || celkem <= 0) return const [];

    // ⛔ Už je po lhůtě ⇒ ⛔ NEPŘIPOMÍNAT. Zastavení se hlásí jinudy
    // (trvalý pásek) a připomínka by v tu chvíli byla jen otravování.
    if (zbyva <= 0) return const [];

    final co = nazvyUcelu.isEmpty
        ? 'některé zpracování'
        : nazvyUcelu.join(', ');

    // ⭐ Druhá připomínka v půlce lhůty, třetí poslední den.
    // ⛔ Ne natvrdo „den 5 a 9" — lhůta je serverová a může se změnit.
    final pulka = (celkem / 2).round();
    final kandidati = <int, PlanovanaPripominka>{};

    void pridej(int poradi, int zbyvaVTenDen, String title, String body) {
      // Kolik dní od TEĎ ten okamžik je.
      final zaDnu = zbyva - zbyvaVTenDen;
      if (zaDnu < 0) return; // ⛔ Ten okamžik už minul.
      final kdy = _vPoledne(ted.add(Duration(days: zaDnu)));
      // 🪤 Naplánovat do minulosti by znamenalo okamžité fírnutí — u první
      // připomínky je to ⭐ v pořádku (právě jsme se to dozvěděli), ale
      // ⛔ nikdy u ostatních.
      if (poradi > 1 && kdy.isBefore(ted)) return;
      kandidati[poradi] = PlanovanaPripominka(
        poradi: poradi,
        fireAt: kdy.isBefore(ted) ? ted.add(const Duration(minutes: 1)) : kdy,
        title: title,
        body: body,
      );
    }

    pridej(
      1,
      zbyva,
      'Upravili jsme znění souhlasů',
      'Podívejte se prosím na nové znění a rozhodněte se. '
          'Máte na to $celkem dní. Upozornění na nízkou glykémii '
          'běží dál — ta se nikdy nezastavují.',
    );
    if (pulka > 0 && pulka < celkem) {
      pridej(
        2,
        pulka,
        'Zbývá $pulka dní na potvrzení souhlasu',
        'Pokud nové znění nepotvrdíte, pozastavíme: $co. '
            'Měření ze senzoru a upozornění na nízkou glykémii běží dál.',
      );
    }
    pridej(
      3,
      0,
      'Poslední připomenutí — dnes lhůta končí',
      'Zítra pozastavíme: $co. Stačí souhlas potvrdit v Nastavení → '
          'Souhlasy a soukromí dat a všechno se obnoví. '
          'Tohle je poslední upozornění, víc už otravovat nebudeme.',
    );

    final out = kandidati.values.toList()
      ..sort((a, b) => a.fireAt.compareTo(b.fireAt));
    // 🔇 Tvrdý strop — i kdyby někdo nahoře přidal čtvrtou větev.
    return List.unmodifiable(out.take(maxPripominek));
  }

  /// Poledne daného dne — ⭐ ⛔ nebudit lidi ve 3 ráno kvůli souhlasu.
  /// 🔴 Noční buzení je vyhrazené glykémii, ⛔ ne administrativě.
  static DateTime _vPoledne(DateTime d) =>
      DateTime(d.year, d.month, d.day, 12);

  // ─────────────────────────────────────────────────────────────────────
  // Instalatérství
  // ─────────────────────────────────────────────────────────────────────

  /// Naplánuje připomínky — ⭐ **jen jednou pro danou verzi znění**.
  ///
  /// ⛔ Fail-open: cokoli selže ⇒ ⛔ nehází. Notifikace o souhlasu ⛔ nesmí
  /// shodit obrazovku ani sběr dat.
  static Future<void> naplanujJednou({
    required LhutaObnoveni lhuta,
    required int verze,
    required List<String> nazvyUcelu,
    DateTime Function()? now,
    SharedPreferences? prefs,
  }) async {
    try {
      final p = prefs ?? await SharedPreferences.getInstance();
      await p.reload();
      // 🔇 Už naplánováno pro tuhle verzi ⇒ ⛔ znovu ne. Bez téhle značky
      // by se při každém otevření appky plán obnovil a strop „3×" by
      // přestal platit — ⭐ přesně to, čemu se vyhýbáme.
      if (p.getBool(naplanovanoKlic(verze)) ?? false) return;

      final plan = naplanuj(
        lhuta: lhuta,
        ted: (now ?? DateTime.now)(),
        nazvyUcelu: nazvyUcelu,
      );
      if (plan.isEmpty) return;

      for (final pr in plan) {
        await ScheduledNotificationQueue.enqueue(
          id: baseNotificationId + pr.poradi,
          fireAt: pr.fireAt,
          title: pr.title,
          body: pr.body,
          channelId: channelId,
          channelName: channelName,
          channelDesc: channelDesc,
          // ⛔ Ne `max` — tohle ⛔ NENÍ zdravotní poplach. Kanál `max` je
          // vyhrazený glykémii a ⛔ nesmí se ředit administrativou.
          importance: 'default',
          vibrate: false,
        );
      }
      await p.setBool(naplanovanoKlic(verze), true);
      debugPrint('[reconsent] naplánováno ${plan.length} připomínek (v$verze)');
    } catch (e) {
      debugPrint('[reconsent] plánování připomínek selhalo (nekritické): $e');
    }
  }

  /// Zruší naplánované připomínky — ⭐ volá se, když se člověk **rozhodl**.
  ///
  /// 🔴 Bez tohohle by přišlo *„zítra pozastavíme"* člověku, který souhlas
  /// před hodinou potvrdil. ⭐⭐ *Notifikace, která lže o stavu, je horší
  /// než žádná — učí ignorovat i ty pravdivé.*
  static Future<void> zrus({SharedPreferences? prefs}) async {
    try {
      for (var i = 1; i <= maxPripominek; i++) {
        await ScheduledNotificationQueue.cancel(baseNotificationId + i);
      }
      final p = prefs ?? await SharedPreferences.getInstance();
      await p.reload();
      // ⭐ Značky „naplánováno" se ⛔ nemažou: kdyby se tatáž verze znovu
      // objevila jako nepotvrzená, ⛔ nesmí se strop nastartovat odznova.
      debugPrint('[reconsent] naplánované připomínky zrušeny');
    } catch (e) {
      debugPrint('[reconsent] rušení připomínek selhalo (nekritické): $e');
    }
  }
}

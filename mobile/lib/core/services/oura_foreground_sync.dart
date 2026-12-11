import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/remote/oura_api_client.dart';

/// 💍 U12 / R5 B (majitel 18. 10. 2026 „R5 - A + B"): sync Oury při otevření
/// appky a při návratu do popředí.
///
/// PROČ: server Ouru sám stahuje jen à 6 h (varianta A zkracuje backend).
/// Telefon dřív Ouru nesynchronizoval nikdy — data se objevila až po ťuknutí
/// na „Synchronizovat" (`docs/NAVRH-OURA-SYNC-2026-10-18.md`, H1). Navíc
/// odznak na Přehledu se načetl jen jednou (H2) ⇒ i čerstvá data na serveru
/// zůstala neviditelná.
///
/// PRAVIDLA (⛔ neměnit bez rozmyslu):
///   * ⛔ **Jen popředí.** Volá se z `DashboardPage` (studený start + `resumed`),
///     ⛔ nikdy z `BackgroundCgmService` ani z WorkManageru — výpadek Oury
///     nesmí zdržet CGM sync ani alarmy (hlídá test U12).
///   * **Fire-and-forget**: volající na výsledek nečeká; ⛔ nikdy nevyhazuje.
///   * **Brzda 10 min** i v telefonu (server má vlastní). Přepnutí účtu
///     brzdu ruší (jiný člověk = jiná data).
///   * Po `completed` / `partial` se zahodí cache odznaků (`oura:*`, TTL 90 s)
///     a [obnovaOdznaku] se zvýší ⇒ odznaky na Přehledu se přenačtou.
///   * Starší backend (404) ⇒ ticho (jen debug log) — [OuraApiClient.syncIfStale].
class OuraForegroundSync {
  OuraForegroundSync({
    OuraApiClient? api,
    DateTime Function()? hodiny,
    int Function()? generaceUctu,
  })  : _api = api,
        _hodiny = hodiny ?? DateTime.now,
        _generaceUctu = generaceUctu ?? (() => AccountScope.currentGeneration);

  /// Sdílená instance pro Přehled (stav brzdy přežije přestavění stránky).
  static final OuraForegroundSync instance = OuraForegroundSync();

  /// Nejvýš jeden pokus za tuto dobu (stejný účet).
  static const Duration brzda = Duration(minutes: 10);

  final OuraApiClient? _api;
  final DateTime Function() _hodiny;
  final int Function() _generaceUctu;

  /// Zvýší se po syncu, který stáhl nová data ⇒ odznaky Oury se přenačtou.
  final ValueNotifier<int> obnovaOdznaku = ValueNotifier<int>(0);

  DateTime? _posledniPokus;
  int? _generacePokusu;
  bool _bezi = false;

  OuraApiClient? _klient() {
    if (_api != null) return _api;
    final gi = GetIt.instance;
    return gi.isRegistered<OuraApiClient>() ? gi<OuraApiClient>() : null;
  }

  /// Smí se teď zkusit sync? (brzda + jeden běh naráz)
  @visibleForTesting
  bool smiZkusit(DateTime ted, int generace) {
    if (_bezi) return false;
    final posledni = _posledniPokus;
    if (posledni == null || _generacePokusu != generace) return true;
    // Hodiny šly dozadu (ruční změna času) ⇒ brzdu nebrat vážně.
    if (ted.isBefore(posledni)) return true;
    return ted.difference(posledni) >= brzda;
  }

  /// Zavolej při studeném startu a při návratu do popředí. Vrací výsledek
  /// (pro testy); `null` = nic se neposlalo / starší backend / chyba.
  /// ⛔ Nikdy nevyhazuje.
  Future<OuraSyncResult?> naPopredi() async {
    var drzimBeh = false;
    try {
      final ted = _hodiny();
      final generace = _generaceUctu();
      if (!smiZkusit(ted, generace)) return null;
      final api = _klient();
      if (api == null) return null;
      _bezi = true;
      drzimBeh = true;
      _posledniPokus = ted;
      _generacePokusu = generace;
      final vysledek = await api.syncIfStale();
      // Mezitím se přepnul účet ⇒ výsledek patří jinému člověku, nic neobnovovat.
      if (vysledek != null &&
          vysledek.stahlNovaData &&
          _generaceUctu() == generace) {
        OuraApiClient.invalidateDashboardCache();
        obnovaOdznaku.value = obnovaOdznaku.value + 1;
      }
      return vysledek;
    } catch (e) {
      debugPrint('[Oura] sync při otevření selhal (nevadí): $e');
      return null;
    } finally {
      if (drzimBeh) _bezi = false;
    }
  }
}

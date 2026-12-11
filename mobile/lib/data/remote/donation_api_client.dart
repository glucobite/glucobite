import 'package:dio/dio.dart';

import 'package:mobile/data/models/donation_models.dart';

/// F9 „Darování dat" — REST klient pro `/api/v1/donation/*`.
///
/// Kontrakt: `F9-IMPLEMENTACNI-SPEC.md` §7 (server `backend/routers/donation.py`).
/// Stejné autentizované Dio jako zbytek appky (JWT interceptor), vždy jen
/// vlastní data přihlášeného uživatele.
///
/// ⭐ F9-S (backend ≥ 1.47.0, rozhodnutí majitele 25. 10. 2026): po
/// jednorázovém souhlasu server SÁM 1× denně postaví a odešle balíček do
/// přijímací schránky (když je darování zapnuté a schránka nastavená);
/// vypnutí = [disable]. Appka nic na pozadí neposílá — jen ukazuje stav,
/// nabízí ruční „Odeslat teď" ([sendPackage]) a dál stažení a sdílení
/// souboru (`share_plus`). Starší server balíčky jen chystá.
///
/// ⛔ Odvolací kód ze serveru se ⛔ nikam neloguje (ani `debugPrint`).
class DonationApiClient {
  DonationApiClient({required this.dio});

  final Dio dio;

  static const statusPath = '/api/v1/donation/status';
  static const settingsPath = '/api/v1/donation/settings';
  static const previewPath = '/api/v1/donation/preview';
  static const enablePath = '/api/v1/donation/enable';
  static const disablePath = '/api/v1/donation/disable';
  static const packagesPath = '/api/v1/donation/packages';
  static const revokePath = '/api/v1/donation/revoke';

  /// F9-S (25. 10. 2026, backend ≥ 1.47.0) — starší server vrátí 404.
  static const revocationSendPath = '/api/v1/donation/revocation/send';
  static const documentsPath = '/api/v1/donation/documents';

  /// Odeslání do schránky: server sám čeká na schránku až 30 s
  /// (`DONATION_DROPBOX_TIMEOUT_S`) + nahrání ≤ 25 MB ⇒ s rezervou.
  static const sendTimeout = Duration(seconds: 90);

  /// Náhled počítá počty přes celé období (spec §7) ⇒ velkorysý timeout.
  static const previewTimeout = Duration(seconds: 30);

  /// Stažení balíčku (≤ 25 MB, spec §5.5).
  static const downloadTimeout = Duration(minutes: 3);

  Future<DonationStatus> getStatus() async {
    final r = await dio.get<dynamic>(statusPath);
    return DonationStatus.fromJson(r.data);
  }

  /// [contactOptIn] / [contactEmail] / [shareHousehold] (F9-S doplněk, backend
  /// ≥ 1.47.0) se posílají JEN, když nejsou `null` (starší server je nezná).
  /// ⭐ `contactOptIn=false` ⇒ server e-mail smaže (posílá se `null`).
  Future<DonationSettings> putSettings({
    required Map<String, bool> categories,
    required int intervalDays,
    bool? contactOptIn,
    String? contactEmail,
    bool? shareHousehold,
  }) async {
    final r = await dio.put<dynamic>(
      settingsPath,
      data: <String, dynamic>{
        'categories': categories,
        'interval_days': intervalDays,
        if (contactOptIn != null) 'contact_opt_in': contactOptIn,
        if (contactOptIn != null)
          'contact_email': contactOptIn ? contactEmail?.trim() : null,
        if (shareHousehold != null) 'share_household': shareHousehold,
      },
    );
    final data = r.data;
    return DonationSettings.fromJson(
      data is Map ? Map<String, dynamic>.from(data) : const {},
    );
  }

  Future<DonationPreview> preview({
    Map<String, bool>? categories,
    int? intervalDays,
  }) async {
    final r = await dio.post<dynamic>(
      previewPath,
      data: <String, dynamic>{
        if (categories != null) 'categories': categories,
        if (intervalDays != null) 'interval_days': intervalDays,
      },
      options: Options(
        receiveTimeout: previewTimeout,
        sendTimeout: previewTimeout,
      ),
    );
    return DonationPreview.fromJson(r.data);
  }

  /// Zapnutí. ⚠️ Souhlas `data_donation` musí appka udělit PŘEDEM přes
  /// `POST /api/v1/consents` — jinak server vrátí 409 `consent_missing`.
  Future<DonationEnableResult> enable({
    required Map<String, bool> categories,
    required int intervalDays,
    required String consentVersion,
  }) async {
    final r = await dio.post<dynamic>(
      enablePath,
      data: <String, dynamic>{
        'categories': categories,
        'interval_days': intervalDays,
        // ⭐ Posílá se JEN po zaškrtnutí obou políček v průvodci.
        'adult_and_own_data': true,
        'consent_version': consentVersion,
      },
    );
    return DonationEnableResult.fromJson(r.data);
  }

  /// Pauza — souhlas i balíčky zůstávají.
  Future<DonationStatus> disable() async {
    final r = await dio.post<dynamic>(disablePath);
    return DonationStatus.fromJson(r.data);
  }

  /// „Vytvořit balíček teď" ⇒ 202 + balíček se `status='building'`.
  Future<DonationPackage> buildPackage() async {
    final r = await dio.post<dynamic>(packagesPath);
    final data = r.data;
    return DonationPackage.fromJson(
      data is Map ? Map<String, dynamic>.from(data) : const {},
    );
  }

  Future<List<DonationPackage>> listPackages() async {
    final r = await dio.get<dynamic>(packagesPath);
    final data = r.data;
    final list = data is List
        ? data
        : (data is Map && data['packages'] is List
            ? data['packages'] as List
            : const <dynamic>[]);
    return [
      for (final p in list)
        if (p is Map) DonationPackage.fromJson(Map<String, dynamic>.from(p)),
    ];
  }

  /// Uložený `preview.txt` balíčku.
  Future<String> packagePreview(int id) async {
    final r = await dio.get<dynamic>(
      '$packagesPath/$id/preview',
      options: Options(responseType: ResponseType.plain),
    );
    final data = r.data;
    return data is String ? data : (data?.toString() ?? '');
  }

  /// Stáhne šifrovaný balíček (`.gbdonation` / `.gbrevoke`).
  Future<DonationFile> downloadPackage(DonationPackage p) async {
    final r = await dio.get<List<int>>(
      '$packagesPath/${p.id}/download',
      options: Options(
        responseType: ResponseType.bytes,
        receiveTimeout: downloadTimeout,
      ),
    );
    return DonationFile(
      bytes: r.data ?? const <int>[],
      fileName: fileNameFrom(
        r.headers.value('content-disposition'),
        fallback: '${p.donationId ?? 'balicek-${p.id}'}'
            '${p.jeOdvolani ? '.gbrevoke' : '.gbdonation'}',
      ),
    );
  }

  Future<void> deletePackage(int id) async {
    await dio.delete<dynamic>('$packagesPath/$id');
  }

  /// Odvolání — ⭐ funguje i při vypnutém darování na serveru.
  Future<DonationRevokeResult> revoke() async {
    final r = await dio.post<dynamic>(
      revokePath,
      data: <String, dynamic>{'confirm': true},
    );
    return DonationRevokeResult.fromJson(r.data);
  }

  /// F9-S: odešle JEDEN vlastní balíček `ready` do přijímací schránky.
  /// Vedlejší cesta „Odeslat teď" / znovu po chybě (hlavní je automatické
  /// denní odeslání serverem). Volá se jen po klepnutí a potvrzení dialogu.
  Future<DonationSendResult> sendPackage(int id) async {
    final r = await dio.post<dynamic>(
      '$packagesPath/$id/send',
      options: Options(receiveTimeout: sendTimeout, sendTimeout: sendTimeout),
    );
    return DonationSendResult.fromJson(r.data);
  }

  /// F9-S: odešle odvolací zprávu do schránky (funguje i při vypnutém
  /// darování na serveru — odvolání vždy).
  Future<DonationRevocationSendResult> sendRevocation() async {
    final r = await dio.post<dynamic>(
      revocationSendPath,
      options: Options(receiveTimeout: sendTimeout, sendTimeout: sendTimeout),
    );
    return DonationRevocationSendResult.fromJson(r.data);
  }

  /// F9-S: návrhy dokumentů k darování v jazyce [lang] (`cs` | `en` | `sk`;
  /// server neznámý jazyk vrátí česky).
  Future<DonationDocuments> getDocuments(String lang) async {
    final r = await dio.get<dynamic>(
      documentsPath,
      queryParameters: <String, dynamic>{'lang': lang},
    );
    return DonationDocuments.fromJson(r.data);
  }

  /// Název souboru z `Content-Disposition` (sanitovaný — jde na disk).
  static String fileNameFrom(String? disposition, {required String fallback}) {
    String sanitize(String s) => s.replaceAll(RegExp(r'[^\w.\-]'), '_');
    if (disposition != null) {
      final m = RegExp(r'filename="?([^";]+)"?').firstMatch(disposition);
      final name = m?.group(1)?.trim();
      if (name != null && name.isNotEmpty) {
        final safe = sanitize(name);
        if (safe.isNotEmpty && safe != '.' && safe != '..') return safe;
      }
    }
    return sanitize(fallback);
  }
}

/// Stažený balíček — bajty + název souboru.
class DonationFile {
  const DonationFile({required this.bytes, required this.fileName});

  final List<int> bytes;
  final String fileName;
}

/// Chyba volání `/donation/*` převedená na kód důvodu (DK11).
///
/// Server balí `detail` do `error` (`backend/main.py` `http_exception_handler`)
/// ⇒ hledá se v `error`, `detail` i v kořeni; klíč `reason_code` má přednost
/// před `code` (409 `donation_unavailable` nese skutečný důvod v `reason_code`).
class DonationApiChyba {
  const DonationApiChyba({this.statusCode, this.code, this.reasonCode});

  factory DonationApiChyba.z(Object error) {
    if (error is! DioException) return const DonationApiChyba();
    final resp = error.response;
    if (resp == null) {
      return const DonationApiChyba(code: kDonationConnection);
    }
    String? code;
    String? reason;
    final data = resp.data;
    if (data is Map) {
      for (final kandidat in <dynamic>[data['error'], data['detail'], data]) {
        if (kandidat is Map) {
          code ??= _s(kandidat['code']) ?? _s(kandidat['kod']);
          reason ??= _s(kandidat['reason_code']);
        } else if (kandidat is String && code == null && kandidat != '') {
          // Holý řetězec v `detail` (např. „consent_missing").
          if (RegExp(r'^[a-z_]+$').hasMatch(kandidat)) code = kandidat;
        }
      }
    }
    return DonationApiChyba(
      statusCode: resp.statusCode,
      code: code,
      reasonCode: reason,
    );
  }

  static String? _s(dynamic v) => v is String && v.isNotEmpty ? v : null;

  final int? statusCode;
  final String? code;
  final String? reasonCode;

  bool get nenalezeno => statusCode == 404;

  /// Kód pro texty `darovani_duvody.dart`.
  ///
  /// [proStav] = volání `GET /donation/status`: 404 tam znamená, že server
  /// darování vůbec nezná (starší backend). U ostatních volání ⛔ ne.
  ///
  /// [noveRozhrani] = volání F9-S (schránka, dokumenty): 404 / 405 BEZ
  /// strojového kódu = cesta na serveru neexistuje (backend < 1.47.0)
  /// ⇒ „server to zatím neumí" (⛔ pád, ⛔ „Nevíme proč").
  String kodDuvodu({bool proStav = false, bool noveRozhrani = false}) {
    if (proStav && nenalezeno) return kDonationServerUnsupported;
    if (noveRozhrani &&
        (statusCode == 404 || statusCode == 405) &&
        code == null &&
        reasonCode == null) {
      return kDonationServerUnsupported;
    }
    if (reasonCode != null) return reasonCode!;
    if (code != null && code != 'donation_unavailable') return code!;
    return 'nevime';
  }
}

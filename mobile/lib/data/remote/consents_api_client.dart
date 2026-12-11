/// Consent (D-01): REST klient pro /api/v1/consents.
/// Vzor: ProfileApiClient / SuppliesApiClient. Vše user-scoped na serveru
/// (JWT interceptor). Server drží stav souhlasu per účel (purpose) + verzi.
library;
import 'package:dio/dio.dart';

class ConsentsApiClient {
  ConsentsApiClient({required this.dio});

  final Dio dio;

  static const _path = '/api/v1/consents';

  /// GET /api/v1/consents → stav souhlasů per účel. Přesný tvar odpovědi
  /// normalizuje ConsentsRepository (umí list i mapu keyed by purpose), tady
  /// vracíme raw dekódované JSON (List / Map / null).
  Future<dynamic> getStates() async {
    final response = await dio.get<dynamic>(_path);
    return response.data;
  }

  /// GET /api/v1/consents/texts?locale=… → AKTUÁLNÍ znění souhlasů ze serveru
  /// (+ `version` a `text_hash` každého textu). Veřejný endpoint — texty nejsou
  /// citlivé. Raw JSON parsuje [parseConsentTexts] v ConsentsRepository.
  ///
  /// PROČ: re-consent obrazovka musí ukázat text, který je právě AKTIVNÍ na
  /// serveru, ne kopii zamrzlou v APK.
  Future<dynamic> getTexts({String locale = 'cs'}) async {
    final response = await dio.get<dynamic>(
      '$_path/texts',
      queryParameters: <String, dynamic>{'locale': locale},
    );
    return response.data;
  }

  /// POST /api/v1/consents → udělení souhlasu. Tělo {purpose, version, locale}.
  ///
  /// [textHash] (nepovinný) = otisk textu, na který uživatel kýval. Server ho
  /// ověří proti aktivní verzi (409 při neshodě) — posílá ho re-consent
  /// obrazovka, která text načetla z /consents/texts.
  Future<void> grant({
    required String purpose,
    required String version,
    String? locale,
    String? textHash,
  }) async {
    await dio.post<dynamic>(_path, data: <String, dynamic>{
      'purpose': purpose,
      'version': version,
      if (locale != null && locale.isNotEmpty) 'locale': locale,
      if (textHash != null && textHash.isNotEmpty) 'text_hash': textHash,
    },);
  }

  /// POST /api/v1/consents/{purpose}/revoke → odvolání souhlasu.
  ///
  /// 🔴 AUD-07/2 (15. 9. 2026): u `third_party_integrations` vrací server
  /// **409 `revoke_stops_data_collection`**, dokud klient nepotvrdí, že ví
  /// o dopadu na alarmy. Odvolání tam totiž **opravdu zastaví sběr** —
  /// a u člověka jen s Dexcomem je serverový sběr **jediným zdrojem
  /// nočních alarmů**.
  ///
  /// ⭐ [potvrzujiVypnutiSberu] se posílá až **po** potvrzení v dialogu.
  /// ⛔ Nikdy ho neposílej automaticky — celý smysl je, aby to člověk viděl.
  Future<void> revoke(
    String purpose, {
    bool potvrzujiVypnutiSberu = false,
  }) async {
    await dio.post<dynamic>(
      '$_path/$purpose/revoke',
      data: potvrzujiVypnutiSberu
          ? <String, dynamic>{'potvrzuji_vypnuti_sberu': true}
          : null,
    );
  }
}

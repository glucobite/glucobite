import 'package:dio/dio.dart';

/// Práva subjektu údajů (GDPR) — export dat, deaktivace a smazání účtu.
///
/// Server (`backend/routers/data_subject.py`) tyhle tři operace umí od zavedení
/// nálezu D-04, ale v mobilní aplikaci na ně dosud NEVEDLO NIC — přitom text
/// zásad ochrany dat v aplikaci uživateli export i výmaz slibuje. Tenhle klient
/// tu mezeru zavírá.
///
/// Endpointy:
///   * `GET    /api/v1/data/export?format=zip|json` — kompletní export dat
///     přihlášeného uživatele (ZIP navíc obsahuje fotky jídel a lékařské
///     dokumenty; JSON je jeden dokument bez binárek). Bez step-upu — čtení
///     vlastních dat je bezpečná operace.
///   * `POST   /api/v1/account/deactivate` — MĚKKÁ, VRATNÁ deaktivace
///     (`is_active=false` + revokace tokenů). Data zůstávají.
///   * `DELETE /api/v1/account` — NEVRATNÉ smazání účtu i všech dat. Server
///     vyžaduje `{"confirm": true, "password": "…"}`; bez potvrzení vrací 400,
///     se špatným heslem 401 (a limit 5 pokusů/min na IP).
///
/// ⛔ Heslo se používá jen jako jednorázový parametr requestu — nikam se
/// neukládá, neloguje ani nekešuje.
class DataSubjectApiClient {
  DataSubjectApiClient({required this.dio});

  final Dio dio;

  static const exportPath = '/api/v1/data/export';
  static const deactivatePath = '/api/v1/account/deactivate';
  static const accountPath = '/api/v1/account';

  /// Export je SYNCHRONNÍ: server sestaví celý ZIP (streamuje řádky všech
  /// tabulek na disk) a teprve pak pošle první bajt. U uživatele s dlouhou
  /// historií CGM to znamená desítky sekund, kdy `onReceiveProgress` ještě
  /// nemá co hlásit — proto velkorysý timeout a v UI neurčitý indikátor.
  static const exportTimeout = Duration(minutes: 5);

  /// Stáhne kompletní export dat uživatele.
  ///
  /// [format] je `zip` (default, včetně fotek) nebo `json`. [onProgress] dostane
  /// (přijato, celkem) — `celkem` může být −1, dokud server nepošle
  /// `Content-Length`.
  Future<DataExportFile> exportAll({
    String format = 'zip',
    void Function(int received, int total)? onProgress,
  }) async {
    final response = await dio.get<List<int>>(
      exportPath,
      queryParameters: {'format': format},
      options: Options(
        responseType: ResponseType.bytes,
        receiveTimeout: exportTimeout,
        sendTimeout: exportTimeout,
      ),
      onReceiveProgress: onProgress,
    );
    final bytes = response.data ?? const <int>[];
    return DataExportFile(
      bytes: bytes,
      fileName: _fileNameFrom(response.headers, format),
    );
  }

  /// Měkká, VRATNÁ deaktivace účtu (data zůstávají).
  Future<void> deactivateAccount() async {
    await dio.post<dynamic>(deactivatePath);
  }

  /// NEVRATNÉ smazání účtu a všech dat.
  ///
  /// Server vyžaduje step-up ověření heslem — posílá se v těle requestu spolu
  /// s explicitním `confirm: true`. Vrací počty smazaných řádků (pro potvrzení
  /// uživateli, kolik toho zmizelo).
  Future<AccountDeleteResult> deleteAccount({required String password}) async {
    final response = await dio.delete<Map<String, dynamic>>(
      accountPath,
      data: {'confirm': true, 'password': password},
    );
    final body = response.data ?? const <String, dynamic>{};
    return AccountDeleteResult(
      totalRows: (body['total_rows'] as num?)?.toInt() ?? 0,
      filesDeleted: (body['files_deleted'] as num?)?.toInt() ?? 0,
    );
  }

  /// Název souboru z hlavičky `Content-Disposition`, jinak rozumný fallback.
  static String _fileNameFrom(Headers headers, String format) {
    final disposition = headers.value('content-disposition');
    if (disposition != null) {
      final match =
          RegExp(r'filename="?([^";]+)"?').firstMatch(disposition);
      final name = match?.group(1)?.trim();
      if (name != null && name.isNotEmpty) {
        // Sanitace — jméno ze serveru se používá jako cesta na disku.
        final safe = name.replaceAll(RegExp(r'[^\w.\-]'), '_');
        if (safe.isNotEmpty) return safe;
      }
    }
    final date = DateTime.now().toIso8601String().substring(0, 10);
    return 'glucobite_data_$date.$format';
  }
}

/// Stažený export — bajty + navržený název souboru.
class DataExportFile {
  const DataExportFile({required this.bytes, required this.fileName});

  final List<int> bytes;
  final String fileName;

  int get sizeBytes => bytes.length;
}

/// Co server po nevratném výmazu nahlásil (jen pro potvrzení uživateli).
class AccountDeleteResult {
  const AccountDeleteResult({
    required this.totalRows,
    required this.filesDeleted,
  });

  final int totalRows;
  final int filesDeleted;
}

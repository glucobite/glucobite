/// U4/D1 (2026-07): Account API client — účet/identita přihlášeného uživatele.
///
/// GET  /api/v1/auth/me              → email + username (pro account obrazovku)
/// POST /api/v1/auth/change-password → ověří staré heslo, nastaví nové
///
/// Používá AUTENTIZOVANÉ Dio (apiClient.dio s JWT interceptorem), na rozdíl od
/// [AuthApi] (login/refresh/logout na bezinterceptorovém authDio). Identitní
/// pole (jméno/příjmení/adresa) leží na user_profiles → čtou/zapisují se přes
/// ProfileRepository (/api/v1/profile); tento klient řeší jen účtové věci
/// (email z /me, změna hesla).
library;
import 'package:dio/dio.dart';

import 'package:mobile/core/constants/api_constants.dart';

class AccountApiClient {
  AccountApiClient({required this.dio});

  final Dio dio;

  /// GET /api/v1/auth/me → { id, email, username, is_active, is_admin }.
  Future<Map<String, dynamic>> getMe() async {
    final response = await dio.get<dynamic>(ApiConstants.mePath);
    return Map<String, dynamic>.from(response.data as Map);
  }

  /// ⭐ R3-9 (3. 11. 2026): POST /api/v1/auth/resend-verification.
  /// 200 ⇒ `{status: "scheduled" | "already_verified", message}`;
  /// 429 limit, 503 `{error, reason, message}` (server bez pošty / adresy).
  /// Chyby hází jako [DioException] — přeloží je `vyhodnotChybuOvereni`.
  Future<Map<String, dynamic>> resendVerification() async {
    final response =
        await dio.post<dynamic>(ApiConstants.resendVerificationPath);
    final data = response.data;
    return data is Map ? Map<String, dynamic>.from(data) : <String, dynamic>{};
  }

  /// POST /api/v1/auth/change-password.
  /// Server ověří [currentPassword] a nastaví [newPassword] (bcrypt).
  /// Hesla se NIKAM nelogují ani neukládají lokálně — jen se pošlou přes HTTPS.
  Future<void> changePassword({
    required String currentPassword,
    required String newPassword,
  }) async {
    await dio.post<dynamic>(
      ApiConstants.changePasswordPath,
      data: {
        'current_password': currentPassword,
        'new_password': newPassword,
      },
    );
  }
}

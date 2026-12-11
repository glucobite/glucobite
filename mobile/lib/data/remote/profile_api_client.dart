/// M213: Profile API client — GET/PUT /api/v1/profile
library;
import 'package:dio/dio.dart';

class ProfileApiClient {
  ProfileApiClient({required this.dio});

  final Dio dio;

  static const _path = '/api/v1/profile';

  /// GET /api/v1/profile → Map or null (profile not yet filled)
  Future<Map<String, dynamic>?> getProfile() async {
    final response = await dio.get<dynamic>(_path);
    if (response.data == null) return null;
    return Map<String, dynamic>.from(response.data as Map);
  }

  /// PUT /api/v1/profile — partial update, returns updated profile
  Future<Map<String, dynamic>> updateProfile(Map<String, dynamic> fields) async {
    final response = await dio.put<Map<String, dynamic>>(
      _path,
      data: fields,
    );
    return Map<String, dynamic>.from(response.data!);
  }
}

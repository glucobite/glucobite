/// M213: ProfileRepository — wraps ProfileApiClient, provides typed access
library;
import 'package:mobile/data/remote/profile_api_client.dart';

class ProfileRepository {
  ProfileRepository({required this.apiClient});

  final ProfileApiClient apiClient;

  Future<Map<String, dynamic>?> getProfile() => apiClient.getProfile();

  Future<Map<String, dynamic>> updateProfile(Map<String, dynamic> fields) =>
      apiClient.updateProfile(fields);
}

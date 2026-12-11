/// M213: ProfileCubit — screen-local state for ProfilePage
library;
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/data/repositories/profile_repository.dart';

// ──────────────────────────────────── State ────────────────────────────────
/// `error` = chyba ULOŽENÍ (rozdělaný formulář zůstává, E8).
/// `loadError` = profil se NEPODAŘILO NAČÍST (M24) ⇒ formulář se neukáže.
enum ProfileStatus { initial, loading, loaded, saving, saved, error, loadError }

class ProfileState {
  const ProfileState({
    this.status = ProfileStatus.initial,
    this.data,
    this.errorMessage,
    this.hasLoaded = false,
  });

  final ProfileStatus status;
  final Map<String, dynamic>? data;
  final String? errorMessage;

  /// ⭐ M24 (Q2d ✅): profil se aspoň jednou úspěšně načetl ze serveru.
  /// Dokud je `false`, formulář by ukazoval VÝCHOZÍ hodnoty (cíl 3,9–10,0,
  /// ICR prázdné = auto, strop 500 g) a Uložit by je poslal na server.
  final bool hasLoaded;

  /// Uložit jde jen nad NAČTENÝM profilem (M24) a ne během ukládání.
  bool get canSave => hasLoaded && status != ProfileStatus.saving;

  ProfileState copyWith({
    ProfileStatus? status,
    Map<String, dynamic>? data,
    String? errorMessage,
    bool? hasLoaded,
  }) =>
      ProfileState(
        status: status ?? this.status,
        data: data ?? this.data,
        errorMessage: errorMessage ?? this.errorMessage,
        hasLoaded: hasLoaded ?? this.hasLoaded,
      );
}

// ──────────────────────────────────── Cubit ────────────────────────────────
class ProfileCubit extends Cubit<ProfileState> {
  ProfileCubit({required this.repository}) : super(const ProfileState());

  final ProfileRepository repository;

  /// Načte profil. 🔁 M24 (Q2d ✅, V2a-M4 25. 9. 2026): chyba GET ⇒
  /// [ProfileStatus.loadError] (stránka ukáže „Nepodařilo se načíst —
  /// Zkusit znovu“ MÍSTO formuláře). Dřív `error` ⇒ vykreslil se editovatelný
  /// formulář s výchozími hodnotami a Uložit přepsal i to, na co uživatel
  /// nesáhl (profil 4,2–8,0 ⇒ 3,9–10,0: korekce při 12 mmol/l a ISF 2
  /// 2,95 U → 2,5 U; ruční ICR 9 ⇒ auto; strop 120 g ⇒ 500 g).
  Future<void> load() async {
    emit(state.copyWith(status: ProfileStatus.loading));
    try {
      final data = await repository.getProfile();
      emit(
        ProfileState(
          status: ProfileStatus.loaded,
          data: data,
          hasLoaded: true,
        ),
      );
    } catch (e) {
      emit(
        state.copyWith(
          status: ProfileStatus.loadError,
          errorMessage: describeApiError(
            e,
            fallback: 'Profil se nepodařilo načíst. Zkuste to prosím znovu.',
          ),
        ),
      );
    }
  }

  /// E8 / UI-SAVE (2026-08): když server hodnotu ODMÍTNE, uživatel to musí
  /// poznat — a musí se dozvědět CO opravit.
  ///
  /// Dřív se do UI lepilo `'Nepodařilo se uložit profil: $e'`, tedy syrový
  /// `DioException […] status code of 422`. Backend přitom u každé validační
  /// chyby posílá českou akční hlášku (`message`) — [describeApiError] ji
  /// vytáhne. Stav zůstává `error` (ne `saved`), takže se NEUKÁŽE zelené
  /// „Profil uložen" a rozepsaná pole na stránce zůstanou, jak jsou.
  ///
  /// ⭐ M24: bez načteného profilu se ⛔ NIC neodešle (vrací `false`).
  Future<bool> save(Map<String, dynamic> fields) async {
    if (!state.canSave) return false;
    emit(state.copyWith(status: ProfileStatus.saving));
    try {
      final updated = await repository.updateProfile(fields);
      emit(
        ProfileState(
          status: ProfileStatus.saved,
          data: updated,
          hasLoaded: true,
        ),
      );
      return true;
    } catch (e) {
      emit(
        state.copyWith(
          status: ProfileStatus.error,
          errorMessage: describeApiError(
            e,
            fallback: 'Změny se NEULOŽILY. Zkontrolujte zadané hodnoty a '
                'zkuste to znovu.',
          ),
        ),
      );
      return false;
    }
  }
}

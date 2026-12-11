class AppError:
    """Centralized error code constants. Use in HTTPException detail and API responses."""

    # Auth
    INVALID_CREDENTIALS = "invalid_credentials"
    # Web 14. kolo 3.2 (25. 11. 2026): ucet deaktivovany - vraci se JEN po spravnem hesle (bez hesla
    # se nic neprozradi = stale INVALID_CREDENTIALS), at clovek vi, ze ma napsat spravci serveru.
    ACCOUNT_DEACTIVATED = "account_deactivated"
    TOKEN_EXPIRED = "token_expired"
    TOKEN_INVALID = "token_invalid"
    INSUFFICIENT_PERMISSIONS = "insufficient_permissions"
    REGISTRATION_DISABLED = "registration_disabled"

    # Meals
    MEAL_NOT_FOUND = "meal_not_found"
    MEAL_KEY_DUPLICATE = "meal_key_duplicate"

    # Meal Events
    EVENT_NOT_FOUND = "event_not_found"
    TIMESTAMP_IN_FUTURE = "timestamp_in_future"
    TIMESTAMP_TOO_OLD = "timestamp_too_old"
    IDEMPOTENCY_HIT = "idempotency_hit"

    # Categories
    CATEGORY_NOT_FOUND = "category_not_found"
    CATEGORY_NAME_DUPLICATE = "category_name_duplicate"

    # Files (Phase 2 — STUB ONLY)
    FILE_TOO_LARGE = "file_too_large"
    FILE_TYPE_NOT_ALLOWED = "file_type_not_allowed"

    # Export
    EXPORT_RANGE_TOO_LARGE = "export_range_too_large"

    # Glucose
    GLUCOSE_BATCH_EMPTY = "glucose_batch_empty"

    # Insulin
    INSULIN_BATCH_EMPTY = "insulin_batch_empty"

    # Sync
    SYNC_PUSH_FAILED = "sync_push_failed"

    # Account / data-subject (D-04)
    CONFIRMATION_REQUIRED = "confirmation_required"

    # F9 Darování dat (23. 10. 2026) — důvod je vždy v `reason_code` (DK11)
    DONATION_UNAVAILABLE = "donation_unavailable"
    DONATION_CONSENT_MISSING = "consent_missing"
    DONATION_ALREADY_BUILDING = "donation_already_building"
    DONATION_PACKAGE_NOT_FOUND = "donation_package_not_found"
    DONATION_PACKAGE_GONE = "donation_package_gone"
    DONATION_UNKNOWN_CATEGORY = "donation_unknown_category"
    DONATION_ADULT_REQUIRED = "adult_and_own_data_required"
    DONATION_CORE_CATEGORY_REQUIRED = "donation_core_category_required"
    # F9-S (25. 10. 2026) — odeslání do přijímací schránky; důvod v `reason_code`
    DONATION_SEND_FAILED = "donation_send_failed"

    # General
    RATE_LIMIT_EXCEEDED = "rate_limit_exceeded"
    VALIDATION_ERROR = "validation_error"
    INTERNAL_ERROR = "internal_error"
    NOT_FOUND = "not_found"

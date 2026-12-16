# TG-274 — Accounts yapılandırılmış testware

Tarih: 2026-12-09. İncelenen ve önceki testlerin çalıştırıldığı main SHA: `8fec45d1ed05928d331591569d0febc029d0c5b6`.
Kaynaklar: `docs/business-rules.md` sürüm 1.3 (BR-1.1–1.9), `docs/interface-contract.md` §1.2–1.7, Accounts kaynakları ve mevcut pytest testleri.
Önceki bağımsız QA kanıtı: 24/24 Ruff lint (0 tanı), 24/24 format, 296 unit/integration PASS ve 33/33 Edge E2E PASS (68.20 s).
Bu sonuçlar aynı SHA için önceki çalışmadan aktarılmıştır. Bu belge hazırlanırken test gövdeleri tekrar çalıştırılmadı. Sayılar tüm proje testlerini veya ölçülmüş kod kapsamını ifade etmez.
Önceki kanıt dosyası yerel olarak `C:/Users/fatma/EventHub/eventhub-s7-qa/docs/qa-sprint7-tg272-tg284.md` adresindedir.
Hafta 11 raporu Bölüm 4 ve TG-269/PB-12, TG-273, TG-274 resmî Taiga açıklamalarının tam metnine bu oturumda erişilemedi.
Son Taiga erişim kanıtı yetkisiz giriş yönlendirmesidir. Kullanıcının sağladığı PB-12 kriter 1, 24 dosyanın bağımsız Ruff doğrulamasıdır.
Aşağıdaki kontrol listesi görev talebinden ve gerçek proje kurallarından türetilmiştir. Hafta 11 biçim ve resmî kabul kriteri uygunluğu ayrıca teyit gerektirir.

## Test senaryosu ve BR izlenebilirliği

Node ID'leri mevcut pytest koleksiyonundan alındı. Koleksiyon komutu --collect-only kullanır, test gövdeleri çalışmaz.
Parametreler aşağıdaki tam envanterde korunmuştur. Satırlar temsilî node ID verir, parametrik ailenin kalan üyeleri envanterdedir.

| BR | Gerçek senaryo | Gerçek node ID | Kanıt sınırı |
|---|---|---|---|
| BR-1.1 | Rol/erişim ve admin yasağı | `tests/integration/test_accounts.py::test_public_registration_cannot_create_admin[json]` | Önceki aynı-SHA regresyon kanıtı; bütün BR için kapsam yüzdesi değildir |
| BR-1.2 | E-posta geçerliliği, tekillik | `tests/unit/test_accounts.py::test_validate_email_format_invalid_patterns[plainaddress]` | Önceki aynı-SHA regresyon kanıtı; bütün BR için kapsam yüzdesi değildir |
| BR-1.3 | 8/20 şifre sınırları | `tests/unit/test_accounts.py::test_validate_password_strength_valid_boundaries` | Önceki aynı-SHA regresyon kanıtı; bütün BR için kapsam yüzdesi değildir |
| BR-1.4 | 5 hata sonrası kilit ve süre sonu | `tests/unit/test_accounts.py::test_lockout_tracker_locks_at_5_attempts` | Önceki aynı-SHA regresyon kanıtı; bütün BR için kapsam yüzdesi değildir |
| BR-1.5 | Admin onayı ve Events erişimi | `tests/e2e/test_accounts_organizer_approval_workflow.py::test_admin_approval_updates_organizer_session_and_enables_events[chromium]` | Önceki aynı-SHA regresyon kanıtı; bütün BR için kapsam yüzdesi değildir |
| BR-1.6 | Öğrenci beyanının API'de korunması | `tests/integration/test_accounts.py::test_student_status_in_registration_and_me` | Beyan gösterimi; indirim/uygunluk doğrulaması ölçülmedi |
| BR-1.7 | Profil düzenleme ve rol yükseltme yasağı | `tests/integration/test_accounts.py::test_profile_edit_validations_and_privilege_escalation_protection` | Önceki aynı-SHA regresyon kanıtı; bütün BR için kapsam yüzdesi değildir |
| BR-1.8 | Formdan geri/iptal ve veri koruma | `tests/e2e/test_accounts_form_navigation.py::test_cancel_does_not_submit_account_changes[chromium-profile-profile-form-first_name-Kaydedilmemi\u015f ad]` | Önceki aynı-SHA regresyon kanıtı; bütün BR için kapsam yüzdesi değildir |
| BR-1.9 | Öğrenci numarası/null/boş görünümü | `tests/e2e/test_accounts_student_profile.py::test_profile_shows_current_account[chromium-number-True-120501099-participant-Kat\u0131l\u0131mc\u0131-320]` | Beyan gösterimi; indirim/uygunluk doğrulaması ölçülmedi |

## Organizatör onayı karar tablosu — BR-1.5

POST approve/revoke için öncelik sırasıyla değerlendirilir. “—” sonucu etkilemeyen koşuldur.

| Oturum | Oturum rolü admin | DB'de güncel admin | CSRF geçerli | Hedef organizatör | İşlem | Beklenen |
|---|---|---|---|---|---|---|
| Yok | — | — | — | — | approve/revoke | 401, değişiklik yok |
| Var | Hayır | — | — | — | approve/revoke | 403, değişiklik yok |
| Var | Evet | Kullanıcı silinmiş | — | — | approve/revoke | 401, oturum temizlenir |
| Var | Evet | Hayır | — | — | approve/revoke | 403, değişiklik yok |
| Var | Evet | Evet | Hayır | — | approve/revoke | 403, değişiklik yok |
| Var | Evet | Evet | Evet | Hayır/yok | approve/revoke | 404, rollback |
| Var | Evet | Evet | Evet | Evet | approve | onay=1, commit, 303 |
| Var | Evet | Evet | Evet | Evet | revoke | onay=0, commit, 303 |
| Var | Evet | Evet | Evet | Evet | DB hatası | rollback, 503 |

Aynı onay durumuna tekrarlı işlem güvenlidir. GET değişim uçları 405 verir.
Events oluşturma için onaylı organizer gerekir. Admin rolü tek başına organizer uygunluğu sağlamaz.
Kanıt aileleri: test_approval_routes_require_admin, test_stale_admin_session_is_denied,
test_approval_rejects_bad_csrf, test_approval_get_cannot_change_status,
test_failed_approval_rolls_back_changes, test_failed_revoke_rolls_back_changes.

## Organizatör onayı durum diyagramı

```mermaid
stateDiagram-v2
    [*] --> Bekliyor: organizer kaydı / onay=0
    Bekliyor --> Onayli: güncel admin + geçerli CSRF / POST approve
    Onayli --> Bekliyor: güncel admin + geçerli CSRF / POST revoke
    Bekliyor --> Bekliyor: revoke tekrarı
    Onayli --> Onayli: approve tekrarı
```

Yetkisiz istek, geçersiz CSRF ve başarısız işlem kalıcı durumu değiştirmez.
Profil/panel yenilenince DB'deki güncel durum okunur. Onay kaldırılması mevcut etkinlikleri silmez.
Karşılık gelen mevcut senaryolar test_revoke_workflow_updates_open_session_and_preserves_events,
test_organizer_status_refreshes_without_login ve organizer approval workflow E2E'dir.

## Kanıt değerlendirmesi ve kapanış

24 Ruff dosyası statik araç kapsamıdır. 296 unit/integration ile 33 Edge E2E ayrı çalıştırma sonuçlarıdır.
Yüzdesel satır/dal veya BR kapsamı ölçülmedi. BR-1.6/1.9 indirim uygunluğu ve BR-1.7'nin geniş güncelleme yorumu için teyit gerekir.
TG-274 testware teknik teslimi tamamlandı. Resmî kriter ve Hafta 11 Bölüm 4 uygunluğu teyit edilince kapanış uygundur.
Taiga taslağı: “BR–test senaryosu matrisi, 329 gerçek pytest node ID, organizatör onay karar tablosu ve durum diyagramı hazırlandı. Önceki 8fec45d QA sonuçları kaynak SHA ile korundu. Ölçülmemiş kapsam veya yeni test sonucu eklenmedi. Resmî kriter/Hafta 11 biçim teyidi bekliyor.”

## Tam pytest node ID envanteri

Aşağıda 296 unit/integration + 33 Edge koleksiyon girdisi bulunur.

```text
tests/unit/test_accounts.py::test_hash_password_uses_scrypt
tests/unit/test_accounts.py::test_hash_password_empty_raises
tests/unit/test_accounts.py::test_unique_salt_per_hash
tests/unit/test_accounts.py::test_verify_password_correct_and_incorrect
tests/unit/test_accounts.py::test_is_email_registered_empty
tests/unit/test_accounts.py::test_register_user_service_validations
tests/unit/test_accounts.py::test_validate_email_format_valid[user@example.com]
tests/unit/test_accounts.py::test_validate_email_format_valid[first.last@domain.co]
tests/unit/test_accounts.py::test_validate_email_format_valid[user+tag@gmail.com]
tests/unit/test_accounts.py::test_validate_email_format_valid[student_1443@ogr.iu.edu.tr]
tests/unit/test_accounts.py::test_validate_email_format_valid[dev-accounts@eventhub.io]
tests/unit/test_accounts.py::test_validate_email_format_invalid_patterns[plainaddress]
tests/unit/test_accounts.py::test_validate_email_format_invalid_patterns[@missingusername.com]
tests/unit/test_accounts.py::test_validate_email_format_invalid_patterns[username@.com]
tests/unit/test_accounts.py::test_validate_email_format_invalid_patterns[user@domain]
tests/unit/test_accounts.py::test_validate_email_format_invalid_patterns[user@domain..com]
tests/unit/test_accounts.py::test_validate_email_format_invalid_patterns[user@domain.]
tests/unit/test_accounts.py::test_validate_email_format_invalid_patterns[user@-domain.com]
tests/unit/test_accounts.py::test_validate_email_format_invalid_patterns[user@domain-.com]
tests/unit/test_accounts.py::test_validate_email_format_invalid_patterns[user@domain.c]
tests/unit/test_accounts.py::test_validate_email_format_invalid_patterns[user name@domain.com]
tests/unit/test_accounts.py::test_validate_email_format_empty[]
tests/unit/test_accounts.py::test_validate_email_format_empty[   ]
tests/unit/test_accounts.py::test_validate_email_format_empty[None]
tests/unit/test_accounts.py::test_validate_password_strength_valid_boundaries
tests/unit/test_accounts.py::test_validate_password_strength_too_short
tests/unit/test_accounts.py::test_validate_password_strength_too_long
tests/unit/test_accounts.py::test_validate_password_strength_missing_digit
tests/unit/test_accounts.py::test_validate_password_strength_missing_letter
tests/unit/test_accounts.py::test_validate_password_strength_empty[]
tests/unit/test_accounts.py::test_validate_password_strength_empty[None]
tests/unit/test_accounts.py::test_authenticate_user_success
tests/unit/test_accounts.py::test_authenticate_user_case_insensitive_email
tests/unit/test_accounts.py::test_authenticate_user_wrong_password
tests/unit/test_accounts.py::test_authenticate_user_nonexistent_email
tests/unit/test_accounts.py::test_authenticate_user_empty_email_raises[]
tests/unit/test_accounts.py::test_authenticate_user_empty_email_raises[   ]
tests/unit/test_accounts.py::test_authenticate_user_empty_email_raises[None]
tests/unit/test_accounts.py::test_authenticate_user_empty_password_raises[]
tests/unit/test_accounts.py::test_authenticate_user_empty_password_raises[None]
tests/unit/test_accounts.py::test_get_user_by_id
tests/unit/test_accounts.py::test_authenticate_user_timing_attack_countermeasure
tests/unit/test_accounts.py::test_authenticate_user_whitespace_password_raises[   ]
tests/unit/test_accounts.py::test_authenticate_user_whitespace_password_raises[\t]
tests/unit/test_accounts.py::test_authenticate_user_whitespace_password_raises[\n]
tests/unit/test_accounts.py::test_authenticate_user_sql_injection_attempt_safely_rejected
tests/unit/test_accounts.py::test_lockout_tracker_locks_at_5_attempts
tests/unit/test_accounts.py::test_lockout_tracker_resets_counter
tests/unit/test_accounts.py::test_lockout_tracker_unlocks_after_time_expires
tests/unit/test_accounts.py::test_lockout_tracker_invalid_inputs
tests/unit/test_accounts.py::test_lockout_tracker_record_after_expiration_resets_count
tests/unit/test_accounts.py::test_login_required_decorator_blocks_without_session
tests/unit/test_accounts.py::test_login_required_decorator_passes_with_session
tests/unit/test_accounts.py::test_role_required_decorator_blocks_unauthorized_role
tests/unit/test_accounts.py::test_role_required_decorator_allows_authorized_role
tests/unit/test_accounts.py::test_register_user_with_full_name_and_student_status
tests/unit/test_accounts.py::test_register_user_without_terms_fails
tests/unit/test_accounts.py::test_update_user_profile_success
tests/unit/test_accounts.py::test_update_user_profile_empty_names_fails
tests/unit/test_accounts.py::test_change_password_success_and_verifies
tests/unit/test_accounts.py::test_change_password_wrong_current_fails
tests/unit/test_accounts.py::test_password_reset_token_lifecycle
tests/unit/test_accounts.py::test_update_notification_preferences
tests/unit/test_accounts.py::test_ensure_user_columns_backwards_compatibility
tests/unit/test_accounts.py::test_ensure_user_columns_exception_is_reported
tests/unit/test_accounts.py::test_update_user_profile_invalid_inputs
tests/unit/test_accounts.py::test_change_password_invalid_inputs
tests/unit/test_accounts.py::test_create_password_reset_token_invalid_or_nonexistent_email
tests/unit/test_accounts.py::test_reset_password_with_token_invalid_inputs
tests/unit/test_accounts.py::test_reset_password_with_token_expired
tests/unit/test_accounts.py::test_reset_password_with_token_isoformat_expiry
tests/unit/test_accounts.py::test_update_notification_preferences_invalid_user_id
tests/unit/test_accounts.py::test_update_avatar_url
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[0_0-organizer]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[0_0-participant]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[0_0-admin]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[1-organizer]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[1-participant]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[1-admin]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[2-organizer]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[2-participant]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[2-admin]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[None-organizer]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[None-participant]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[None-admin]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[0_1-organizer]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[0_1-participant]
tests/unit/test_accounts.py::test_organizer_approval_requires_exact_role_and_value[0_1-admin]
tests/unit/test_accounts.py::test_organizer_approval_invalid_id_needs_no_connection[None]
tests/unit/test_accounts.py::test_organizer_approval_invalid_id_needs_no_connection[True]
tests/unit/test_accounts.py::test_organizer_approval_invalid_id_needs_no_connection[False]
tests/unit/test_accounts.py::test_organizer_approval_invalid_id_needs_no_connection[0]
tests/unit/test_accounts.py::test_organizer_approval_invalid_id_needs_no_connection[-1]
tests/unit/test_accounts.py::test_organizer_approval_invalid_id_needs_no_connection[1]
tests/unit/test_accounts.py::test_organizer_approval_invalid_id_needs_no_connection[1.0]
tests/unit/test_accounts.py::test_organizer_approval_invalid_id_needs_no_connection[user_id7]
tests/unit/test_accounts.py::test_organizer_approval_invalid_id_needs_no_connection[9223372036854775808]
tests/unit/test_accounts.py::test_organizer_approval_uses_app_connection_without_committing
tests/unit/test_accounts.py::test_user_migration_preserves_legacy_rows_and_relations[]
tests/unit/test_accounts.py::test_user_migration_preserves_legacy_rows_and_relations[, first_name TEXT DEFAULT '']
tests/unit/test_accounts.py::test_user_migration_preserves_existing_approval_and_outer_transaction
tests/unit/test_accounts.py::test_user_migration_rolls_back_partial_schema_and_reports_error
tests/unit/test_accounts.py::test_partial_user_schema_keeps_approval_while_adding_other_columns[0]
tests/unit/test_accounts.py::test_partial_user_schema_keeps_approval_while_adding_other_columns[1]
tests/unit/test_accounts.py::test_approve_organizer_checks_actor_and_preserves_transaction[admin]
tests/unit/test_accounts.py::test_approve_organizer_checks_actor_and_preserves_transaction[participant]
tests/unit/test_accounts.py::test_approve_organizer_checks_actor_and_preserves_transaction[organizer]
tests/unit/test_accounts.py::test_approve_organizer_rejects_invalid_ids[None]
tests/unit/test_accounts.py::test_approve_organizer_rejects_invalid_ids[True]
tests/unit/test_accounts.py::test_approve_organizer_rejects_invalid_ids[0]
tests/unit/test_accounts.py::test_approve_organizer_rejects_invalid_ids[-1]
tests/unit/test_accounts.py::test_approve_organizer_rejects_invalid_ids[2]
tests/unit/test_accounts.py::test_approve_organizer_rejects_invalid_ids[9223372036854775808]
tests/unit/test_accounts.py::test_revoke_organizer_checks_actor_and_preserves_transaction[admin]
tests/unit/test_accounts.py::test_revoke_organizer_checks_actor_and_preserves_transaction[participant]
tests/unit/test_accounts.py::test_revoke_organizer_checks_actor_and_preserves_transaction[organizer]
tests/unit/test_accounts.py::test_revoke_organizer_checks_actor_and_preserves_transaction[None]
tests/unit/test_accounts.py::test_revoke_organizer_rejects_invalid_ids[None]
tests/unit/test_accounts.py::test_revoke_organizer_rejects_invalid_ids[True]
tests/unit/test_accounts.py::test_revoke_organizer_rejects_invalid_ids[0]
tests/unit/test_accounts.py::test_revoke_organizer_rejects_invalid_ids[-1]
tests/unit/test_accounts.py::test_revoke_organizer_rejects_invalid_ids[2]
tests/unit/test_accounts.py::test_revoke_organizer_rejects_invalid_ids[9223372036854775808]
tests/unit/test_accounts.py::test_revoke_organizer_rejects_non_organizer_targets[1]
tests/unit/test_accounts.py::test_revoke_organizer_rejects_non_organizer_targets[3]
tests/unit/test_accounts.py::test_revoke_organizer_rejects_non_organizer_targets[999]
tests/unit/test_accounts.py::test_revoke_organizer_only_changes_approved_value[0]
tests/unit/test_accounts.py::test_revoke_organizer_only_changes_approved_value[2]
tests/unit/test_accounts.py::test_user_lookup_returns_strict_boolean_approval_and_existing_fields[0]
tests/unit/test_accounts.py::test_user_lookup_returns_strict_boolean_approval_and_existing_fields[1]
tests/unit/test_accounts.py::test_user_lookup_returns_strict_boolean_approval_and_existing_fields[2]
tests/unit/test_accounts.py::test_user_lookup_returns_strict_boolean_approval_and_existing_fields[not-approved]
tests/integration/test_accounts.py::test_accounts_index
tests/integration/test_accounts.py::test_accounts_index_html
tests/integration/test_accounts.py::test_accounts_index_shows_navigation_for_session[False-expected_links0]
tests/integration/test_accounts.py::test_accounts_index_shows_navigation_for_session[True-expected_links1]
tests/integration/test_accounts.py::test_register_user_success
tests/integration/test_accounts.py::test_register_user_form_data
tests/integration/test_accounts.py::test_register_duplicate_email_returns_409
tests/integration/test_accounts.py::test_register_missing_fields_returns_400
tests/integration/test_accounts.py::test_password_not_stored_as_plaintext
tests/integration/test_accounts.py::test_register_user_service_directly_handles_duplicate
tests/integration/test_accounts.py::test_register_invalid_role_returns_400
tests/integration/test_accounts.py::test_register_invalid_email_format_returns_400[notanemail]
tests/integration/test_accounts.py::test_register_invalid_email_format_returns_400[@nodomain.com]
tests/integration/test_accounts.py::test_register_invalid_email_format_returns_400[user@nodomain]
tests/integration/test_accounts.py::test_register_invalid_email_format_returns_400[user@domain..com]
tests/integration/test_accounts.py::test_register_invalid_email_format_returns_400[user@.com]
tests/integration/test_accounts.py::test_register_password_too_short_returns_400
tests/integration/test_accounts.py::test_register_password_too_long_returns_400
tests/integration/test_accounts.py::test_register_password_missing_digit_returns_400
tests/integration/test_accounts.py::test_register_password_missing_letter_returns_400
tests/integration/test_accounts.py::test_register_boundary_passwords_succeed
tests/integration/test_accounts.py::test_login_success_creates_session_and_200
tests/integration/test_accounts.py::test_login_form_data_support
tests/integration/test_accounts.py::test_login_invalid_password_returns_401
tests/integration/test_accounts.py::test_login_nonexistent_email_returns_401
tests/integration/test_accounts.py::test_login_missing_fields_returns_400
tests/integration/test_accounts.py::test_logout_clears_session
tests/integration/test_accounts.py::test_me_without_session_returns_401
tests/integration/test_accounts.py::test_me_with_deleted_user_in_session_clears_session_and_returns_401
tests/integration/test_accounts.py::test_login_user_enumeration_prevention_identical_response
tests/integration/test_accounts.py::test_login_whitespace_only_password_returns_400[   ]
tests/integration/test_accounts.py::test_login_whitespace_only_password_returns_400[\t]
tests/integration/test_accounts.py::test_login_whitespace_only_password_returns_400[  \n  ]
tests/integration/test_accounts.py::test_login_sql_injection_attempt_returns_401
tests/integration/test_accounts.py::test_login_trimmed_whitespace_email_success
tests/integration/test_accounts.py::test_login_brute_force_lockout_after_5_failed_attempts
tests/integration/test_accounts.py::test_login_successful_login_resets_failed_attempts
tests/integration/test_accounts.py::test_admin_status_without_login_returns_401
tests/integration/test_accounts.py::test_admin_status_with_participant_role_returns_403
tests/integration/test_accounts.py::test_admin_status_with_admin_role_returns_200
tests/integration/test_accounts.py::test_register_with_first_and_last_name
tests/integration/test_accounts.py::test_register_empty_name_returns_400
tests/integration/test_accounts.py::test_register_missing_terms_returns_400
tests/integration/test_accounts.py::test_auth_screens_render_templates
tests/integration/test_accounts.py::test_account_form_navigation[chromium-/login-Hesaplara D\xf6n-/accounts/-False-1]
tests/integration/test_accounts.py::test_account_form_navigation[chromium-/register-Hesaplara D\xf6n-/accounts/-False-1]
tests/integration/test_accounts.py::test_account_form_navigation[chromium-/forgot-password-Giri\u015f Ekran\u0131na D\xf6n-/accounts/login-False-1]
tests/integration/test_accounts.py::test_account_form_navigation[chromium-/reset-password/demo-token-Giri\u015f Ekran\u0131na D\xf6n-/accounts/login-False-1]
tests/integration/test_accounts.py::test_account_form_navigation[chromium-/change-password-Panele Geri D\xf6n-/accounts/dashboard-True-1]
tests/integration/test_accounts.py::test_account_form_navigation[chromium-/settings-\u0130ptal-/accounts/-True-2]
tests/integration/test_accounts.py::test_account_form_navigation[chromium-/profile-\u0130ptal-/accounts/-True-1]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-organizer-0-profile]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-organizer-0-dashboard]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-organizer-1-profile]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-organizer-1-dashboard]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-participant-0-profile]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-participant-0-dashboard]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-participant-1-profile]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-participant-1-dashboard]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-admin-0-profile]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-admin-0-dashboard]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-admin-1-profile]
tests/integration/test_accounts.py::test_organizer_status_uses_current_database_user[chromium-admin-1-dashboard]
tests/integration/test_accounts.py::test_organizer_status_refreshes_without_login[chromium-profile]
tests/integration/test_accounts.py::test_organizer_status_refreshes_without_login[chromium-dashboard]
tests/integration/test_accounts.py::test_organizer_status_pages_require_login[chromium-profile]
tests/integration/test_accounts.py::test_organizer_status_pages_require_login[chromium-dashboard]
tests/e2e/test_accounts_form_navigation.py::test_guest_can_return_from_auth_form_on_mobile[chromium-login]
tests/e2e/test_accounts_form_navigation.py::test_guest_can_return_from_auth_form_on_mobile[chromium-register]
tests/e2e/test_accounts_form_navigation.py::test_password_form_returns_to_dashboard[chromium]
tests/e2e/test_accounts_form_navigation.py::test_cancel_does_not_submit_account_changes[chromium-profile-profile-form-first_name-Kaydedilmemi\u015f ad]
tests/e2e/test_accounts_form_navigation.py::test_cancel_does_not_submit_account_changes[chromium-settings-password-form-new_password-UnsavedPass123]
tests/e2e/test_accounts_form_navigation.py::test_cancel_does_not_submit_account_changes[chromium-settings-preferences-form-notify_email-None]
tests/e2e/test_accounts_form_navigation.py::test_private_forms_reject_guest_navigation[chromium-settings]
tests/e2e/test_accounts_form_navigation.py::test_private_forms_reject_guest_navigation[chromium-change-password]
tests/e2e/test_accounts_home_navigation.py::test_guest_links_are_tappable_on_narrow_screen[chromium]
tests/e2e/test_accounts_home_navigation.py::test_signed_in_account_home_links_open_with_keyboard[chromium-Profilim-profile]
tests/e2e/test_accounts_home_navigation.py::test_signed_in_account_home_links_open_with_keyboard[chromium-Ayarlar-settings]
tests/e2e/test_accounts_home_navigation.py::test_signed_in_account_home_links_open_with_keyboard[chromium-\u015eifre De\u011fi\u015ftir-change-password]
tests/e2e/test_accounts_organizer_approval.py::test_admin_approves_pending_organizer_in_browser[chromium]
tests/e2e/test_accounts_organizer_approval.py::test_admin_revokes_approval_in_responsive_browser[chromium-320]
tests/e2e/test_accounts_organizer_approval.py::test_admin_revokes_approval_in_responsive_browser[chromium-1280]
tests/e2e/test_accounts_organizer_approval.py::test_non_admin_cannot_access_organizer_approval[chromium-None-401]
tests/e2e/test_accounts_organizer_approval.py::test_non_admin_cannot_access_organizer_approval[chromium-participant-403]
tests/e2e/test_accounts_organizer_approval.py::test_non_admin_cannot_access_organizer_approval[chromium-pending-403]
tests/e2e/test_accounts_organizer_approval.py::test_non_admin_cannot_access_organizer_approval[chromium-approved-403]
tests/e2e/test_accounts_organizer_approval_workflow.py::test_admin_approval_updates_organizer_session_and_enables_events[chromium]
tests/e2e/test_accounts_organizer_status.py::test_organizer_status_refreshes_in_open_tabs_and_survives_login[chromium]
tests/e2e/test_accounts_organizer_status.py::test_other_roles_have_no_organizer_status[chromium-participant-False]
tests/e2e/test_accounts_organizer_status.py::test_other_roles_have_no_organizer_status[chromium-participant-True]
tests/e2e/test_accounts_organizer_status.py::test_other_roles_have_no_organizer_status[chromium-admin-False]
tests/e2e/test_accounts_organizer_status.py::test_guest_cannot_view_organizer_status[chromium]
tests/e2e/test_accounts_student_profile.py::test_profile_shows_current_account[chromium-number-True-120501099-participant-Kat\u0131l\u0131mc\u0131-320]
tests/e2e/test_accounts_student_profile.py::test_profile_shows_current_account[chromium-number-True-120501099-participant-Kat\u0131l\u0131mc\u0131-1280]
tests/e2e/test_accounts_student_profile.py::test_profile_shows_current_account[chromium-null-True-None-participant-Kat\u0131l\u0131mc\u0131-320]
tests/e2e/test_accounts_student_profile.py::test_profile_shows_current_account[chromium-null-True-None-participant-Kat\u0131l\u0131mc\u0131-1280]
tests/e2e/test_accounts_student_profile.py::test_profile_shows_current_account[chromium-blank-True--participant-Kat\u0131l\u0131mc\u0131-320]
tests/e2e/test_accounts_student_profile.py::test_profile_shows_current_account[chromium-blank-True--participant-Kat\u0131l\u0131mc\u0131-1280]
tests/e2e/test_accounts_student_profile.py::test_profile_shows_current_account[chromium-nonstudent-False-None-organizer-Organizat\xf6r-320]
tests/e2e/test_accounts_student_profile.py::test_profile_shows_current_account[chromium-nonstudent-False-None-organizer-Organizat\xf6r-1280]
tests/integration/test_accounts.py::test_logout_confirm_and_post_flow
tests/integration/test_accounts.py::test_dashboard_flow
tests/integration/test_accounts.py::test_guest_screen_renders
tests/integration/test_accounts.py::test_profile_and_edit_flow
tests/integration/test_accounts.py::test_profile_displays_account_details[participant-Kat\u0131l\u0131mc\u0131-True-120501099]
tests/integration/test_accounts.py::test_profile_displays_account_details[participant-Kat\u0131l\u0131mc\u0131-True-None]
tests/integration/test_accounts.py::test_profile_displays_account_details[organizer-Organizat\xf6r-False-None]
tests/integration/test_accounts.py::test_profile_displays_account_details[admin-Y\xf6netici-False-None]
tests/integration/test_accounts.py::test_profile_requires_login_for_html_requests
tests/integration/test_accounts.py::test_settings_and_change_password_endpoint
tests/integration/test_accounts.py::test_forgot_password_and_reset_flow
tests/integration/test_accounts.py::test_student_status_in_registration_and_me
tests/integration/test_accounts.py::test_legal_pages_render_successfully
tests/integration/test_accounts.py::test_preferences_endpoint
tests/integration/test_accounts.py::test_database_schema_idempotency
tests/integration/test_accounts.py::test_login_remember_me_sets_permanent_session
tests/integration/test_accounts.py::test_session_user_deleted_returns_401
tests/integration/test_accounts.py::test_profile_edit_value_error_returns_400
tests/integration/test_accounts.py::test_routes_json_negotiation
tests/integration/test_accounts.py::test_profile_edit_validations_and_privilege_escalation_protection
tests/integration/test_accounts.py::test_change_password_routes_and_negative_cases
tests/integration/test_accounts.py::test_forgot_password_and_reset_password_negative_cases
tests/integration/test_accounts.py::test_preferences_invalid_error_handling
tests/integration/test_accounts.py::test_registration_cannot_self_approve_organizer[json]
tests/integration/test_accounts.py::test_registration_cannot_self_approve_organizer[data]
tests/integration/test_accounts.py::test_init_db_migrates_users_without_losing_related_data
tests/integration/test_accounts.py::test_admin_lists_pending_and_approved_organizers_separately
tests/integration/test_accounts.py::test_admin_lists_have_separate_empty_states
tests/integration/test_accounts.py::test_approved_organizer_moves_between_admin_lists
tests/integration/test_accounts.py::test_approval_routes_require_admin[get-/accounts/admin/organizers-None-None-401]
tests/integration/test_accounts.py::test_approval_routes_require_admin[get-/accounts/admin/organizers-organizer-2-403]
tests/integration/test_accounts.py::test_approval_routes_require_admin[get-/accounts/admin/organizers-participant-3-403]
tests/integration/test_accounts.py::test_approval_routes_require_admin[post-/accounts/admin/organizers/2/approve-None-None-401]
tests/integration/test_accounts.py::test_approval_routes_require_admin[post-/accounts/admin/organizers/2/approve-organizer-2-403]
tests/integration/test_accounts.py::test_approval_routes_require_admin[post-/accounts/admin/organizers/2/approve-participant-3-403]
tests/integration/test_accounts.py::test_approval_routes_require_admin[post-/accounts/admin/organizers/4/revoke-None-None-401]
tests/integration/test_accounts.py::test_approval_routes_require_admin[post-/accounts/admin/organizers/4/revoke-organizer-2-403]
tests/integration/test_accounts.py::test_approval_routes_require_admin[post-/accounts/admin/organizers/4/revoke-participant-3-403]
tests/integration/test_accounts.py::test_admin_approval_preserves_other_user_and_event_data
tests/integration/test_accounts.py::test_approval_rejects_bad_csrf[approve-2-0-None]
tests/integration/test_accounts.py::test_approval_rejects_bad_csrf[approve-2-0-wrong-token]
tests/integration/test_accounts.py::test_approval_rejects_bad_csrf[approve-2-0-ge\xe7ersiz]
tests/integration/test_accounts.py::test_approval_rejects_bad_csrf[revoke-4-1-None]
tests/integration/test_accounts.py::test_approval_rejects_bad_csrf[revoke-4-1-wrong-token]
tests/integration/test_accounts.py::test_approval_rejects_bad_csrf[revoke-4-1-ge\xe7ersiz]
tests/integration/test_accounts.py::test_approval_rejects_token_from_another_session[approve-2]
tests/integration/test_accounts.py::test_approval_rejects_token_from_another_session[revoke-4]
tests/integration/test_accounts.py::test_approval_get_cannot_change_status[approve-2-0]
tests/integration/test_accounts.py::test_approval_get_cannot_change_status[revoke-4-1]
tests/integration/test_accounts.py::test_stale_admin_session_is_denied[approve-2-0-organizer]
tests/integration/test_accounts.py::test_stale_admin_session_is_denied[approve-2-0-participant]
tests/integration/test_accounts.py::test_stale_admin_session_is_denied[approve-2-0-None]
tests/integration/test_accounts.py::test_stale_admin_session_is_denied[revoke-4-1-organizer]
tests/integration/test_accounts.py::test_stale_admin_session_is_denied[revoke-4-1-participant]
tests/integration/test_accounts.py::test_stale_admin_session_is_denied[revoke-4-1-None]
tests/integration/test_accounts.py::test_approval_rejects_non_organizer_targets[approve-1]
tests/integration/test_accounts.py::test_approval_rejects_non_organizer_targets[approve-3]
tests/integration/test_accounts.py::test_approval_rejects_non_organizer_targets[approve-999]
tests/integration/test_accounts.py::test_approval_rejects_non_organizer_targets[approve-9223372036854775808]
tests/integration/test_accounts.py::test_approval_rejects_non_organizer_targets[revoke-1]
tests/integration/test_accounts.py::test_approval_rejects_non_organizer_targets[revoke-3]
tests/integration/test_accounts.py::test_approval_rejects_non_organizer_targets[revoke-999]
tests/integration/test_accounts.py::test_approval_rejects_non_organizer_targets[revoke-9223372036854775808]
tests/integration/test_accounts.py::test_public_registration_cannot_create_admin[json]
tests/integration/test_accounts.py::test_public_registration_cannot_create_admin[data]
tests/integration/test_accounts.py::test_failed_approval_rolls_back_changes
tests/integration/test_accounts.py::test_failed_revoke_rolls_back_changes[permission-403]
tests/integration/test_accounts.py::test_failed_revoke_rolls_back_changes[lookup-404]
tests/integration/test_accounts.py::test_failed_revoke_rolls_back_changes[database-503]
tests/integration/test_accounts.py::test_revoke_already_pending_organizer_is_safe
tests/integration/test_accounts.py::test_revoke_workflow_updates_open_session_and_preserves_events
tests/integration/test_accounts.py::test_approval_field_json_compatibility
tests/integration/test_accounts.py::test_profile_update_cannot_modify_any_organizer_approval
tests/integration/test_accounts.py::test_admin_approval_refreshes_existing_organizer_session
tests/integration/test_accounts_cli.py::test_create_admin_uses_scrypt_hides_password_and_preserves_users[8-characters]
tests/integration/test_accounts_cli.py::test_create_admin_uses_scrypt_hides_password_and_preserves_users[20-characters]
tests/integration/test_accounts_cli.py::test_create_admin_uses_scrypt_hides_password_and_preserves_users[typical-password]
tests/integration/test_accounts_cli.py::test_create_admin_accepts_interactive_email_and_password
tests/integration/test_accounts_cli.py::test_create_admin_aborted_prompt_does_not_create_user
tests/integration/test_accounts_cli.py::test_cli_is_registered_per_app_without_creating_accounts
tests/integration/test_accounts_cli.py::test_create_admin_rejects_invalid_input_without_inserting_user[7-characters]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_invalid_input_without_inserting_user[21-characters]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_invalid_input_without_inserting_user[no-letter]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_invalid_input_without_inserting_user[no-digit]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_invalid_input_without_inserting_user[missing-at]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_invalid_input_without_inserting_user[missing-domain-extension]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_invalid_input_without_inserting_user[missing-local-part]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_invalid_input_without_inserting_user[consecutive-dots]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_existing_email_without_modifying_account[exact-match-admin]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_existing_email_without_modifying_account[exact-match-participant]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_existing_email_without_modifying_account[exact-match-organizer]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_existing_email_without_modifying_account[case-variant-admin]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_existing_email_without_modifying_account[case-variant-participant]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_existing_email_without_modifying_account[case-variant-organizer]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_existing_email_without_modifying_account[case-and-surrounding-spaces-admin]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_existing_email_without_modifying_account[case-and-surrounding-spaces-participant]
tests/integration/test_accounts_cli.py::test_create_admin_rejects_existing_email_without_modifying_account[case-and-surrounding-spaces-organizer]
```

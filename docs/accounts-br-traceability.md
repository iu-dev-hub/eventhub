# Team Accounts — İş Kuralları İzlenebilirlik ve Tamamlanma Tablosu (`BR-1.1` – `BR-1.9`)

Bu belge, `docs/business-rules.md` dosyasındaki **BR-1 (Hesaplar — `team-accounts`)** iş kurallarının hangi Sprint, Taiga Kullanıcı Hikâyesi, GitHub Pull Request, kaynak kod ve test kanıtlarıyla karşılandığını gösterir.

* **Modül:** `team-accounts` (`app/accounts/`)
* **İlgili Taiga Hikâyesi:** `TG-269` (`PB-12 | BR-1 — Accounts Statik Testler (ruff), İnceleme Raporu ve Testware Çıktıları`)
* **Hazırlayan:** Polat Bilir (`@polat1443` — Product Owner)
* **Güncelleme Tarihi:** 09.12.2026 (Sprint 7)
* **Referans Belgeler:** [İş Kuralları](business-rules.md) · [Arayüz Sözleşmesi](interface-contract.md) · [ADR 0002](decisions/0002-accounts-auth-and-organizer-approval.md)

---

## 1. Gereksinim – Kod – Test İzlenebilirlik Matrisi (`BR-1.1` – `BR-1.9`)

| Kural Kodu | İş Kuralı Özeti | Sprintler | Taiga Hikâyeleri | GitHub PR Kanıtları | Kod / Şema Kanıtı | Test / Doğrulama Kanıtı | Durum |
|---|---|---|---|---|---|---|---|
| **BR-1.1** | Platformu katılımcı (`participant`), organizatör (`organizer`) ve yönetici (`admin`) rolleri kullanır. | S1–S3, S6 | `#7`, `#48`, `#68`, `#78`, `#214 (PB-10)` | `#6`, `#23`, `#26`, `#30`, `#105`, `#106`, `#107`, `#112` | `app/accounts/cli.py` (`create-admin`), `app/accounts/security.py` (`@role_required`), `app/templates/accounts/dashboard.html` | `tests/integration/test_accounts_cli.py`, `test_admin_auth.py`, `test_admin_dashboard.py` | ✅ **Tamamlandı** |
| **BR-1.2** | Herkes e-posta adresiyle kayıt olur; bir e-posta adresiyle yalnızca bir hesap açılabilir. | S1, S3, S6 | `#7` (`TG-8`–`TG-10`), `#68`, `#214` | `#6`, `#7`, `#30`, `#112` | `app/core/schema.sql` (`users.email UNIQUE`), `app/accounts/services.py` (`DuplicateEmailError`), `app/accounts/routes.py` (`409 Conflict`) | `tests/unit/test_accounts.py`, `tests/integration/test_accounts.py`, `test_accounts_cli.py` | ✅ **Tamamlandı** |
| **BR-1.3** | Şifre 8–20 karakter olmalı, en az bir harf ve bir rakam içermelidir. | S1, S3, S6 | `#7` (`TG-9`), `#75`, `#76`, `#214` | `#6`, `#7`, `#30`, `#112` | `app/accounts/services.py` (`validate_password`, `scrypt` parola özetleme) | `tests/unit/test_accounts.py`, `tests/integration/test_accounts.py`, `test_accounts_cli.py` | ✅ **Tamamlandı** |
| **BR-1.4** | Art arda çok sayıda hatalı giriş denemesinde hesap geçici olarak kilitlenmelidir. | S2, S3 | `#48` (`TG-52`–`TG-54`), `#69` | `#26`, `#30` | `app/accounts/security.py` (`lockout_tracker`), `app/accounts/routes.py` (`429 Too Many Requests`) | `tests/unit/test_accounts.py`, `tests/integration/test_accounts.py` | ✅ **Tamamlandı** |
| **BR-1.5** | Organizatör olarak kaydolan kullanıcılar, bir yönetici hesaplarını onaylayana kadar etkinlik oluşturamaz. | S5, S6 | `#177 (PB-09)`, `#215 (PB-11)` | `#86`, `#88`, `#93`, `#98`, `#108`, `#109`, `#110`, `#111`, `#118` | `app/core/schema.sql` (`organizer_approved`), `app/accounts/services.py` (`is_approved_organizer`, `approve_organizer`, `revoke_organizer`), `app/templates/accounts/admin_organizers.html` | `tests/integration/test_tg185_organizer_approval.py`, `test_event_approval_transitions.py`, `tests/e2e/test_accounts_organizer_*.py` | ✅ **Tamamlandı** |
| **BR-1.6** | Öğrenci olan katılımcılar öğrenci indiriminden (`BR-4.2`) yararlanabilir. | S3, S4 | `#78`, `#163 (PB-08)` | `#30`, `#76`, `#77` | `app/core/schema.sql` (`is_student`, `student_number`), `app/accounts/routes.py` (`/accounts/me`), `app/templates/accounts/profile.html` | `tests/integration/test_accounts.py`, `tests/e2e/test_accounts_student_profile.py` | ✅ **Accounts Hazır** *(İndirim hesabı `team-payments` / `BR-4.2` kapsamında)* |
| **BR-1.7** | Katılımcılar ve organizatörler kendi hesap, profil ve rol detaylarını profil detay sayfasından görüntüleyebilmeli ve güncelleyebilmelidir. | S3, S4 | `#72`, `#73`, `#163 (PB-08)` | `#30`, `#67`, `#76`, `#77` | `app/accounts/routes.py` (`/accounts/profile`, `/accounts/profile/edit`), `app/templates/accounts/profile.html` | `tests/integration/test_accounts.py`, `tests/e2e/test_accounts_student_profile.py` | ✅ **Tamamlandı** *(PO kapsam kararı: Ad/Soyad güncellemesi)* |
| **BR-1.8** | Hesap modülündeki tüm form ve işlem sayfalarında geri dönüş/iptal butonları bulunmalıdır. | S4 | `#163 (PB-08)` (`TG-165`, `166`, `168`, `169`) | `#67`, `#74`, `#75`, `#77` | `app/templates/accounts/*.html` (login, register, profile, settings, change/forgot/reset password, index) | `tests/e2e/test_accounts_form_navigation.py`, `tests/e2e/test_accounts_home_navigation.py` | ✅ **Tamamlandı** |
| **BR-1.9** | Öğrenci indiriminden (`BR-1.6`) yararlanacak katılımcıların öğrenci statüsü kayıt veya profil sayfasında doğrulanabilir olmalıdır. | S4 | `#163 (PB-08)` (`TG-167`, `TG-170`) | `#67`, `#76`, `#77` | `app/templates/accounts/register.html`, `app/templates/accounts/profile.html` (**Öğrenci Hesabı** rozeti) | `tests/e2e/test_accounts_student_profile.py`, `tests/integration/test_accounts.py` | ✅ **Tamamlandı** *(PO kapsam kararı: kayıt beyanı ve profil rozeti)* |

---

## 2. Sprint 7 Kalite, Belge ve Canlı Yayın İzlenebilirliği

| Çalışma | Taiga Hikâyesi | GitHub PR / Kanıt | Durum |
|---|---|---|---|
| Accounts `ruff` statik analiz ve biçimlendirme (0 hata) | `#269 (PB-12)` / `TG-284`, `TG-272` | `PR #145` | ✅ **Tamamlandı** |
| Accounts arayüz sözleşmesi ("1. Accounts" bölümü) | `#270 (PB-13)` / `TG-291` | `PR #146` (`docs/interface-contract.md`) | ✅ **Tamamlandı** |
| Accounts Mimari Karar Kaydı (ADR 0002) | `#270 (PB-13)` | `PR #143` (`docs/decisions/0002-accounts-auth-and-organizer-approval.md`) | ✅ **Tamamlandı** |
| Manuel statik inceleme ve yapılandırılmış testware | `#269 (PB-12)` / `TG-273`, `TG-274` | `PR #149`, `PR #150` | 🔄 **PO Onaylı (Merge Bekliyor)** |
| Canlı EventHub Flask API & Kalıcı SQLite (PythonAnywhere) | `#271 (PB-14)` / `TG-299`, `TG-300` | `https://eventhub76.pythonanywhere.com` (17/17 HTTP & Reload kalıcılık PASS) | ✅ **Tamamlandı** |

---

## 3. PO Kapsam ve Kabul Kararları Özeti

1. **`BR-1.5` (HTML 302 vs JSON 403 — Taiga `#215` PO Kararı):** Onaysız veya onayı kaldırılmış organizatörün `/events/<id>/publish` isteğinde JSON akışında `403 Forbidden`, HTML akışında ise `team-events` modülünün mevcut hata flash mesajı + `302` yönlendirmesiyle etkinliğin taslak (`draft`) kalması PO tarafından kabul edilmiştir; `team-events` uygulama koduna müdahale edilmez.
2. **`BR-1.7` (Profil Düzenleme Sınırı):** Mevcut sürümde kullanıcı profilinde Ad ve Soyad alanları güncellenir; e-posta ve rol değişikliği güvenlik/yetki sınırları gereği bu kapsam dışındadır.
3. **`BR-1.6` & `BR-1.9` (Öğrenci Beyanı ve İndirim Sınırı):** `team-accounts` modülü kullanıcının `is_student` ve `student_number` beyanını kalıcı olarak saklar, profilde **Öğrenci Hesabı** rozeti gösterir ve `/accounts/me` üzerinden paylaşır; `%25` indirim hesaplaması `BR-4.2` gereği `team-payments` modülünün sorumluluğundadır.

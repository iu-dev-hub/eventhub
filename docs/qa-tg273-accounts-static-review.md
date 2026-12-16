# TG-273 — Accounts manuel statik inceleme

Tarih: 2026-12-09. İncelenen ve önceki testlerin çalıştırıldığı main SHA: `8fec45d1ed05928d331591569d0febc029d0c5b6`.
Kaynaklar: `docs/business-rules.md` sürüm 1.3 (BR-1.1–1.9), `docs/interface-contract.md` §1.2–1.7, Accounts kaynakları ve mevcut pytest testleri.
Önceki bağımsız QA kanıtı: 24/24 Ruff lint (0 tanı), 24/24 format, 296 unit/integration PASS ve 33/33 Edge E2E PASS (68.20 s).
Bu sonuçlar aynı SHA için önceki çalışmadan aktarılmıştır. Bu belge hazırlanırken test gövdeleri tekrar çalıştırılmadı. Sayılar tüm proje testlerini veya ölçülmüş kod kapsamını ifade etmez.
Önceki kanıt dosyası yerel olarak `C:/Users/fatma/EventHub/eventhub-s7-qa/docs/qa-sprint7-tg272-tg284.md` adresindedir.
Hafta 11 raporu Bölüm 4 ve TG-269/PB-12, TG-273, TG-274 resmî Taiga açıklamalarının tam metnine bu oturumda erişilemedi.
Son Taiga erişim kanıtı yetkisiz giriş yönlendirmesidir. Kullanıcının sağladığı PB-12 kriter 1, 24 dosyanın bağımsız Ruff doğrulamasıdır.
Aşağıdaki kontrol listesi görev talebinden ve gerçek proje kurallarından türetilmiştir. Hafta 11 biçim ve resmî kabul kriteri uygunluğu ayrıca teyit gerektirir.

## Kontrol listesi

| Kontrol | BR | İncelenen kanıt | Sonuç |
|---|---|---|---|
| Rol değerleri ve açık kayıtta admin yasağı | 1.1 | services.py VALID_ROLES, routes.py:80–82, test_public_registration_cannot_create_admin | Uygun |
| E-posta normalizasyonu ve tekillik | 1.2 | services.py validate_email_format/register_user, core/schema.sql:49; kayıt testleri | Uygun, DB UNIQUE mevcut |
| Şifre sınırları ve saklama | 1.3 | services.py:60–113; 8/20 sınır ve eksik harf/rakam testleri | Uygun |
| Hatalı giriş sayacı ve süre | 1.4 | security.py AccountLockoutTracker; routes.py login; kilit testleri | Tek süreçte mevcut, F-03 riski |
| Organizatör başlangıç onayı ve admin güncel yetkisi | 1.5 | services.py:150–260; routes.py:282–360; CSRF ve rollback testleri | İncelenen akış uygun |
| Öğrenci indirimi hakkı | 1.6 | interface-contract.md:268–273, kayıt beyanı | F-02, Accounts kanıtı indirim hesabını doğrulamıyor |
| Profil görüntüleme/güncelleme | 1.7 | services.py:439–467, routes.py:397–443 | F-01 |
| Geri/iptal navigasyonu | 1.8 | accounts şablonları, test_accounts_form_navigation.py ve home_navigation.py | Mevcut senaryolarla eşleşiyor |
| Öğrenci statüsü doğrulanabilirliği | 1.9 | kayıt is_student/student_number, test_accounts_student_profile.py | F-02, beyan ile gerçek doğrulama ayrımı gerekli |
| Testlerin negatif yolları | 1.1–1.9 | CSRF, eski admin oturumu, onay kaldırma, yetki yükseltme ve rollback assertion'ları | Mevcut testlerde incelendi |
| Değişiklik sınırı | tümü | docs dışındaki diff boş olmalı | Commit öncesi Git ile kontrol edilir |

## İzlenebilir bulgular

Önem ölçeği: yüksek = ana iş kuralı için eksik güvence, orta = sınırlı işlev/dağıtım riski. Bulgular statik inceleme sonucudur. Yeni bir dinamik hata tekrarı yapılmadı.

| ID | BR | Konum (incelenen SHA) | Gözlem ve etkisi | Önem / tür | Mevcut test kanıtı ve eksik güvence |
|---|---|---|---|---|---|
| F-01 | BR-1.7 | app/accounts/services.py:439,460; docs/interface-contract.md:263 | Profil güncelleme yalnızca ad/soyadı değiştirir. İş kuralındaki hesap/profil/rol güncellemesi daha geniştir. Yetkisiz rol yükseltmesine izin vermeden izinli güncelleme kapsamı PO tarafından netleştirilmeli. | Orta, gereksinim/sözleşme farkı | tests/integration/test_accounts.py::test_profile_edit_validations_and_privilege_escalation_protection; mevcut test rol değişikliğini engellemeyi doğrular. Tam BR yorumu için kabul kararı gerekli. |
| F-02 | BR-1.6,1.9 | app/accounts/services.py:307,333; docs/interface-contract.md:268–273 | Öğrenci numarası isteğe bağlıdır, statü kullanıcı beyanıdır. Doğrulanmış uygunluk ve indirim hesabı Accounts içinde bulunmaz. | Yüksek, gereksinim teyidi ve modüller arası izlenebilirlik açığı | tests/integration/test_accounts.py::test_student_status_in_registration_and_me; tests/e2e/test_accounts_student_profile.py::test_profile_shows_current_account (numara/null/boş/öğrenci olmayan). Bunlar beyanın gösterilmesini kanıtlar. BR-4.2 indiriminin uygulanmasını kanıtlamaz. |
| F-03 | BR-1.4 | app/accounts/security.py:21–105 | Kilit kayıtları _records sözlüğünde süreç belleğindedir. Süreç yeniden başladığında sıfırlanır, farklı worker'lar aynı sayacı paylaşmaz. Thread-safe docstring'ine rağmen senkronizasyon görünmüyor. | Orta, dağıtım/eşzamanlılık riski | tests/unit/test_accounts.py::test_lockout_tracker_locks_at_5_attempts ve ::test_lockout_tracker_unlocks_after_time_expires tek tracker davranışını kapsar. Çok worker/restart sonucu ölçülmedi. |

## İnceleme sonucu ve kapanış yorumu

Manuel inceleme ve izlenebilir rapor teslim edildi. F-01/F-02 için PO kapsam kararı, F-03 için ekip değerlendirmesi gerekir. Bu rapor BR-1.1–1.9'un koşulsuz fonksiyonel kabulü değildir.
TG-273 teknik teslimi tamamlanmıştır. Resmî kriter ve Hafta 11 Bölüm 4 teyidi sonrasında görev kapatılabilir.

Taiga taslağı: “Accounts BR-1.1–1.9 manuel statik inceleme tamamlandı. Kontrol listesi ve 3 izlenebilir bulgu docs/qa-tg273-accounts-static-review.md içinde. Profil kapsamı, öğrenci doğrulama/indirim izlenebilirliği ve süreç belleğindeki kilit riski raporlandı. Resmî kriter/Hafta 11 biçim teyidi bekliyor.”

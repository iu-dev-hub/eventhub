# 0002 — Organizatör Yönetici Onayı (BR-1.5) ve Yetkilendirme Sözleşmesi: Tek Boolean Sütun + Servis Delegasyonu mu, Ayrı Durum Tablosu mu?

**Durum:** Önerildi · **Tarih:** 2026-12-08 · **Hikâye:** TG-270 · **Ekip:** team-accounts

## Bağlam

İş kuralı `BR-1.5` gereği `organizer` rolüyle kaydolan kullanıcılar, bir yönetici (`admin`) hesaplarını onaylayana kadar etkinlik oluşturamaz ve yayınlayamaz. `team-events` modülünün (`create_draft_event` ve `publish_event`) bu kuralı `users` tablosuna sıkı bağımlılık kurmadan ve mevcut yerel/canlı SQLite veritabanlarını kırmadan doğrulayabilmesi; ayrıca `team-accounts` admin ekranında onaylama ve "Onayı Kaldır" işlemlerinin geriye dönük uyumlu yönetilebilmesi için ortak bir veri ve servis sözleşmesine ihtiyaç duyuldu.

## Ölçütler

| Ölçüt | Sonuç | Kanıt |
|---|---|---|
| 1. `team-events` kodunda değişiklik gerektirmeden otomatik entegrasyon | Sağlandı | Discussion #85 mutabakatı, PR #86 (`is_approved_organizer` delegasyonu) |
| 2. Mevcut SQLite veritabanlarında veri kaybı olmadan geriye dönük uyumluluk | Sağlandı | PR #86 (`app/core/db.py` içinde `ensure_user_columns`), PR #108 (`TG-220`) |
| 3. Onaylama, listeleme ve "Onayı Kaldır" yaşam döngüsünün tek şema ile desteklenmesi | Sağlandı | PR #93 (`TG-179`), PR #88 (`TG-180`), PR #109 (`TG-221`), PR #118 (`TG-222`) |
| 4. Sunucu tarafı rol/oturum doğrulaması ve açık oturumda anlık durum yansıması | Sağlandı | PR #106 (`TG-218`), PR #110 (`TG-223`), PR #111 (`TG-224`) |

## Karşılaşılan sorunlar

| Sorun | Etkisi | Durum |
|---|---|---|
| Eski `team-events` ve E2E testlerinde geçici `ALTER TABLE users ADD COLUMN organizer_approved` satırları vardı | Gerçek sütun `schema.sql`'e eklenince mükerrer sütun hatası riski doğurdu (`team-events` ve QA onayını gerektirdi) | Çözüldü (PR #86'da geçici satırlar temizlendi, `team-events` ve QA onayladı) |
| Onaysız organizatörün HTML `/events/<id>/publish` isteğinde `team-events` `403` yerine flash + `302` döndürüyor | `app/events/routes.py`'ye müdahale etme riski oluştu; başka ekibin UI davranışını bozmamak gerekti | Çözüldü (PR #111 geri alındı; PO Taiga `#215` yorumunda JSON `403` + HTML `302`/draft kalmasını kabul etti) |
| Bağımlı (stacked) PR'da hedef dalın (`base branch`) `main` yerine ara dalda kalması (PR #87) | Değişiklik `main`'e geçmedi; ek cherry-pick PR'ı (#93) açıldı | Çözüldü (Sprint 5 retrospektifine `base == main` kontrolü eklendi) |

## Ölçülen değerler

- `app/accounts/` satır + dal kapsamı (Hafta 11 raporu, `pytest --cov --cov-branch`): **%99,5**
- Sprint 5 bütünleşik doğrulama (PR #98, güncel `main`): **731 PASS**, 0 FAIL, **39/39 Playwright E2E**, **294/294 Events regresyon**
- Sprint 6 nihai tam regresyon (PR #112 ve #118 sonrası, güncel `main`): **1004 PASS**, 0 FAIL, 7 SKIP, **2/2 Edge demo**, **96/96 mobil test**
- Statik analiz (`ruff check app/accounts/ tests/*/test_accounts*.py`): **0 hata / 0 uyarı**

## Seçenekler

1. **Tek Boolean Sütun (`users.organizer_approved`) + Servis Delegasyonu (`is_approved_organizer`):**
   - *Artıları:* `team-events` içindeki mevcut `is_approved_organizer` adaptörüyle sıfır kod değişikliğiyle uyumlu; `BOOLEAN NOT NULL DEFAULT 0` sayesinde eski sorgular ve test fixture'ları kırılmaz; `ensure_user_columns()` ile eski SQLite dosyaları veri kaybı olmadan taşınır; "Onayı Kaldır" (`organizer_approved = 0`) işlemi ek `schema.sql` değişikliği gerektirmez.
   - *Eksileri:* "Onay Bekliyor" ile "Reddedildi" arasında ayrı bir üçüncü durum tutulamaz (ikisi de `0` olarak temsil edilir).
   - *Kalan riskler:* İleride ret gerekçesi veya tarihçe istenirse ayrı bir denetim tablosu gerekecektir.
2. **Ayrı `organizer_approvals` Tablosu veya `organizer_status` (`pending` / `approved` / `rejected`) Sütunu:**
   - *Artıları:* Reddedilen başvurular ile bekleyen başvurular ayrıştırılabilir; onay/ret tarihçesi tutulabilir.
   - *Eksileri:* `app/core/schema.sql` üzerinde daha büyük değişiklik ve `team-events` adaptöründe/testlerinde zorunlu kod güncellemesi gerektirir; mevcut dönem kapsamının ötesinde (gold plating riski) bakım ve regresyon maliyeti doğurur.

## Öneri

Ekip **Seçenek 1 (`users.organizer_approved` + `is_approved_organizer` servis delegasyonu)** seçeneğini öneriyor, çünkü:
1. `team-events` ile Discussion #85'te kararlaştırılan arayüz sözleşmesini modüller arası gevşek bağlılıkla (loose coupling) ve sıfır kırılımla sağlar.
2. `ensure_user_columns()` geçişi sayesinde mevcut yerel ve canlı SQLite veritabanlarını (PythonAnywhere dahil) güvenle korur.
3. Hem onaylama (Sprint 5) hem "Onayı Kaldır" ve yeniden onaylama (Sprint 6) gereksinimlerini ek şema karmaşıklığı yaratmadan %99,5 test kapsamıyla karşılar.

## Karar

Scrum of Scrums (Discussion #85 — `team-accounts` & `team-events` mutabakatı) ve Product Owner onayları (Taiga `#177` ve `#215`) doğrultusunda **Seçenek 1** uygulanmıştır. Bu ADR kaydı, `docs/decisions/` altında kurumsal hafıza olarak kalıcılaştırılmak üzere `@iu-dev-hub/scrum-masters` onayına sunulmaktadır.

## Sonuçları

- **`team-events` etkisi:** `create_draft_event()` ve `publish_event()` çağrıları `app.accounts.services.is_approved_organizer(user_id, db)` üzerinden canlı yetki denetimi yapar; `team-events` tarafında ek kod değişikliği gerekmez.
- **Sözleşme ve belgeler:** `docs/interface-contract.md` içindeki "1. Accounts" bölümünde `is_approved_organizer`, `users.organizer_approved` ve `@role_required("admin")` sözleşmesi kalıcı test esası olarak belgelenir (`TG-270`).
- **Gelecek yol haritası:** İlerleyen dönemlerde reddetme gerekçesi veya onay tarihçesi istenirse, bu kaydın yerini alacak yeni bir ADR ile ayrı bir `organizer_approval_logs` tablosu eklenebilir.

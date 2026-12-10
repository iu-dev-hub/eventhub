# TG-312 — Team Events Yapılandırılmış Testware, Kapsama ve BR İzlenebilirlik Raporu (Hafta 6, 7, 9 / Sprint 7)

- **Tarih:** 2026-12-10
- **Hazırlayan:** Emircan (`@Emircn10` — Team Events QA / Testçi)
- **Baz `main` SHA:** `5852056ad9f49b29f01eacb27586e6f8c94dc3f5`
- **Referanslar:** `docs/business-rules.md` (Sürüm 1.3), `docs/decisions/0003-events-lifecycle-and-cancellation-boundary.md`, `docs/qa-tg312-events-static-review.md`, `docs/interface-contract.md` (Bölüm 2).

---

## 1. Hafta 6 — Manuel ve AI Destekli Test Üretimi Karşılaştırması

Team Events test geliştirme sürecinde (Sprint 3–7; `TG-176`, `TG-195`, `TG-196`, `TG-197`, `TG-311`, `TG-313`) manuel olarak tasarlanan senaryolar ile AI destekli üretilen testler aynı modül üzerinde karşılaştırılmıştır:

| Ölçüt | Manuel Tasarlanan Testler | AI Destekli Üretilen Testler | QA Gözlemi ve Birleşik Strateji |
|---|---|---|---|
| **İş kuralı doğruluğu** | İş kurallarının (`BR-2.1`–`BR-2.7`) gerçek Türkçe hata metinleri ve rol sınırlarına birebir uyumlu. | İlk taslakta eski kuralları veya genel varsayımları kullanabiliyor (ör. `BR-3.1` için 4 yerine 2 bilet, Türkçe `I/ı` vs. `S/Ş` farkı). | AI'a her zaman gerçek `routes.py` / `services.py` ve `business-rules.md` bağlamı verilip her assertion QA tarafından tek tek doğrulandı. |
| **Sınır değer ve negatif yollar** | Temel mutlu yol ve ana hata durumları hızlıca yazılır; tüm kombinasyonlar zaman alır. | Çoklu parametrik vakaları (`@pytest.mark.parametrize`: `0`, `-1`, `12.5`, `abc`, `59 dk`/`60 dk`, `1 dk` çakışma) yüksek hızda üretir. | Parametrik sınır değer tabloları AI ile hızlandırıldı; veritabanı kalıcılığı ve rollback assertion'ları manuel kontrol edildi. |
| **Arayüz & gerçek tarayıcı (keşif)** | Kırmızı `İptal Edildi` rozeti, `150.0 TL` biçim bozukluğu, onayı kaldırılan organizatörde `Yayınla` butonu ve 401/403 ham JSON yanıtı gibi 4 gerçek kullanıcı hatası (PR #151) manuel keşif ve canlı testle yakalandı. | Yalnızca mevcut şablona bakarak yazıldığında görünmeyen UX kusurlarını tek başına fark edemeyebilir. | Keşif testi (manuel) + kalıcı regresyon/E2E testi (AI destekli + QA doğrulamalı) birlikte kullanıldığında en yüksek hata yakalama oranına ulaşıldı. |
| **Kalite ve sahte yeşil riski** | Düşük; doğrudan iş kuralı odaklı. | Gözden geçirilmezse zayıf assertion veya yalnız durum kodu kontrolü riski taşır. | `assert True` / `except: pass` kesinlikle yasaklandı; her test hem HTTP/UI yanıtını hem SQLite veritabanı durumunu doğrulayacak şekilde düzenlendi. |

---

## 2. Hafta 7 — Karar Tabloları, Durum Geçiş Diyagramı ve Sınır Değer Analizi

### 2.1 Etkinlik Yayınlama Karar Tablosu (`POST /events/<id>/publish` — `PB-04`, `BR-1.5`, `BR-2.3`, `BR-2.4`, `BR-2.5`)

Koşullar öncelik sırasıyla değerlendirilir (`—` sonucu etkilemeyen koşuldur):

| Oturum | Rol = `organizer` | Yönetici Onaylı (`organizer_approved=1`) | Etkinlik Mevcut | Sahibi mi? | Durum = `draft` | Alanlar & Kapasite Geçerli | Başlangıca ≥ 60 dk (`BR-2.5`) | Aynı Salonda Çakışma Yok (`BR-2.4`) | Beklenen Sonuç (JSON / HTML) |
|---|---|---|---|---|---|---|---|---|---|
| Yok | — | — | — | — | — | — | — | — | `401` (DB değişmez) |
| Var | Hayır (`admin`/`participant`) | — | — | — | — | — | — | — | `403` (DB değişmez) |
| Var | Evet | Hayır | — | — | — | — | — | — | JSON `403` / HTML `302` + hata flash (DB değişmez) |
| Var | Evet | Evet | Hayır | — | — | — | — | — | JSON `404` / HTML `302` + `"Etkinlik bulunamadı."` |
| Var | Evet | Evet | Evet | Hayır | — | — | — | — | JSON `403` / HTML `302` + yetki flash (DB değişmez) |
| Var | Evet | Evet | Evet | Evet | Hayır (`published`/`cancelled`) | — | — | — | JSON `409` / HTML `302` + `"Yalnızca taslak..."` |
| Var | Evet | Evet | Evet | Evet | Evet | Hayır | — | — | JSON `400` / HTML `302` + doğrulama hatası (`draft` kalır) |
| Var | Evet | Evet | Evet | Evet | Evet | Evet | Hayır (`< 60 dk`) | — | JSON `400` / HTML `302` + `"en az 1 saat kala..."` (`draft` kalır) |
| Var | Evet | Evet | Evet | Evet | Evet | Evet | Evet | Hayır (çakışma var) | JSON `409` / HTML `302` + `"Aynı salonda..."` (`draft` kalır) |
| Var | Evet | Evet | Evet | Evet | Evet | Evet | Evet | Evet | **JSON `200` / HTML `302` (`/events/`) + `status='published'` commit** |

### 2.2 Etkinlik İptal Karar Tablosu (`POST /events/<id>/cancel` — `BR-2.7`)

| Oturum | Rol = `organizer` | Yönetici Onaylı | Etkinlik Mevcut | Sahibi mi? | Durum | Şema `'cancelled'` Destekli | Beklenen Sonuç | Bilet/Rezervasyon Kayıtları |
|---|---|---|---|---|---|---|---|---|
| Yok | — | — | — | — | — | — | `401` | Değişmez |
| Var | Hayır | — | — | — | — | — | `403` | Değişmez |
| Var | Evet | Hayır | — | — | — | — | JSON `403` / HTML `302` + hata flash | Değişmez |
| Var | Evet | Evet | Hayır | — | — | — | JSON `404` / HTML `302` + `"Etkinlik bulunamadı."` | Değişmez |
| Var | Evet | Evet | Evet | Hayır | — | — | JSON `403` / HTML `302` + hata flash | Değişmez |
| Var | Evet | Evet | Evet | Evet | `draft` | — | JSON `409` / HTML `302` + `"Yalnızca yayınlanmış..."` | Değişmez |
| Var | Evet | Evet | Evet | Evet | `cancelled` | — | JSON `409` / HTML `302` + `"Etkinlik zaten iptal edilmiş."` | Değişmez |
| Var | Evet | Evet | Evet | Evet | `published` | Hayır (eski şema) | JSON `503` / HTML `302` + şema hatası (rollback) | Değişmez |
| Var | Evet | Evet | Evet | Evet | `published` | Evet | **JSON `200` / HTML `302` + `status='cancelled'` commit** | **Silinmeden korunur** |

### 2.3 Etkinlik Yaşam Döngüsü Durum Geçiş Diyagramı

```mermaid
stateDiagram-v2
    [*] --> draft: Onaylı organizatör POST /events/create (BR-1.5, BR-2.2, BR-2.3)
    draft --> published: Onaylı sahip POST /events/{id}/publish\n(BR-2.3, BR-2.4, BR-2.5 geçerli)
    draft --> draft: Yayınlama doğrulama/çakışma/yetki hatası (rollback)
    published --> cancelled: Onaylı sahip POST /events/{id}/cancel\n(BR-2.7; bilet/rezervasyon silinmez)
    cancelled --> [*]
```

> **Geçersiz geçişler (sunucu tarafında reddedilir):** `draft -> cancelled` (`409`), `published -> published` (`409`), `cancelled -> published` (`409`), `cancelled -> cancelled` (`409`).
> **Not (`ADR 0003`):** `docs/business-rules.md` tablosundaki `sales_closed` ve `completed` durumlarının ayrı DB geçişi mi yoksa `start_time`/`end_time` üzerinden türetilen görünüm mü olacağı PO ve `team-tickets` ile ortak kararla izlenmektedir.

### 2.4 Sınır Değer Analizi (Boundary Value Analysis)

| Alan / Kural | Geçersiz Alt Sınır | Geçerli Alt Sınır | Geçerli İç / Üst Sınır | Geçersiz Üst Sınır | İlgili Test Kanıtı |
|---|---|---|---|---|---|
| **Salon kapasitesi (`BR-2.1`)** | `-50`, `-1`, `0`, `12.5`, `"abc"` | `1` | `100`, `500` | — *(tamsayı dışı / boş)* | `tests/unit/test_venues.py`, `tests/integration/test_events_venues_ui.py` (`TG-313`) |
| **Salon adı uzunluğu (`BR-2.1`)** | `""`, `"   "` | 1 karakter | 100 karakter (`MAX_VENUE_NAME_LENGTH`) | 101 karakter | `tests/unit/test_venues.py`, `tests/integration/test_events_venues_ui.py` (`TG-313`) |
| **Etkinlik kapasitesi (`BR-2.3`)** | `-1`, `0` | `1` | `salon_kapasitesi` (ör. `100`) | `salon_kapasitesi + 1` (ör. `101`) | `tests/unit/test_event_drafts.py`, `tests/integration/test_publish_event.py`, `tests/e2e/test_events.py` |
| **Bilet fiyatı (`BR-2.2`)** | `-0.01`, `-10`, `NaN`, `inf` | `0` (`Ücretsiz`) | `0.01`, `99.50` (`99.50 TL`), `150` (`150 TL`) | Sayısal olmayan metin | `tests/integration/test_events_qa_regression.py`, `tests/e2e/test_events.py` |
| **Yayınlama ön süresi (`BR-2.5`)** | `59 dk` (`now + 59m`) | `60 dk` (`now + 60m`) | `61 dk`, `+10 gün` | Geçmiş tarih | `tests/unit/test_events_publish_lead_time.py`, `tests/e2e/test_events_lifecycle_and_search.py` (`TG-311`) |
| **Zaman çakışması (`BR-2.4`)** | 1 dk örtüşme (`11:59` < `12:00`) | Uç uca bitiş == başlangıç (`12:00` == `12:00`) | Aynı saatte farklı salon | Birebir aynı aralık / kapsayan aralık | `tests/integration/test_publish_event.py`, `tests/integration/test_publishing_validations.py` |

---

## 3. Hafta 9 — Kod Kapsama Raporu (`pytest --cov=app/events`) ve Keşif Testi

### 3.1 Ölçülen Kod Kapsaması (Satır & Dal)

1. **`main` (`5852056`) baz ölçümü** (`pytest tests/unit tests/integration --cov=app/events --cov-report=term-missing -q` → **1136 passed, 7 skipped**):

| Modül | Stmts | Miss | Branch | BrPart | Kapsama | Eksik Satırlar (`5852056`) |
|---|---:|---:|---:|---:|---:|---|
| `app/events/__init__.py` | 12 | 0 | 2 | 0 | **100%** | — |
| `app/events/cancellation.py` | 30 | 4 | 14 | 1 | **89%** | `49-50`, `66-67` |
| `app/events/migrations.py` | 46 | 10 | 20 | 6 | **73%** | `33`, `39`, `47`, `73`, `79`, `115`, `117-120` |
| `app/events/routes.py` | 187 | 28 | 68 | 2 | **85%** | `130-131`, `295-296`, `310-311`, `374-417` |
| `app/events/services.py` | 294 | 18 | 138 | 10 | **93%** | `69`, `73`, `131-133`, `139-146`, `199`, `322`, `369`, `381`, `435`, `440-441`, `495-496` |
| **TOPLAM (`app/events/`)** | **569** | **60** | **242** | **19** | **88.78%** | *(Zorunlu eşik: %70.0)* |

2. **`TG-313` (`tests/integration/test_events_venues_ui.py`) eklenmesi sonrası ölçüm** (Events unit + integration paketi → **652 passed, 3 skipped**, Ruff 0 hata):
   - `app/events/routes.py` kapsaması **%85 → %99**'a yükselmiştir (kalan 2 satır: `130-131` savunmacı `except` bloğu).
   - `app/events/services.py` kapsaması **%93 → %94**'e yükselmiştir (satır `69` salon adı maksimum uzunluk dalı kapandı).
   - **Toplam `app/events/` kapsaması:** **%88.78 → %93.46**.

3. **Playwright E2E ölçümü (`TG-311` ile birlikte):**
   - `tests/e2e/test_events.py` (6 test) + `tests/e2e/test_events_lifecycle_and_search.py` (6 yeni test) → Chromium'da **12/12 PASSED** (16.08 s).

### 3.2 Keşif Testi (Exploratory Testing) Oturum Charter'ı ve Canlı Ortam Bulguları

- **Charter (Amaç):** Canlı `https://eventhub76.pythonanywhere.com` ve yerel sunucuda **Anonim**, **Katılımcı**, **Onaysız Organizatör**, **Onaylı Organizatör** ve **Yönetici** rolleriyle tüm Events iş akışlarını (`/events/`, `/events/create`, `/events/<id>`, `/publish`, `/cancel`, `/events/venues`, `/events/venues/create`) sınır değerleri, doğrudan URL erişimi ve rol geçişleriyle keşfetmek.
- **Süre / Tarih:** 9 Aralık 2026 (2 oturum: yerel + canlı PythonAnywhere).
- **Doğrulanan Temel Akışlar (Canlıda PASS):** `/health`, salon ekleme (`QA Demo Salonu - Events`), taslak oluşturma, yayınlama, Türkçe karakter ve kategori/tarih filtreleme, 41/40 kapasite aşımı engeli, çakışan saat yayınlama engeli, bitiş < başlangıç engeli, iptal sonrası anonim kullanıcıda 404 gizliliği, çapraz rol URL erişim engelleri.
- **Keşif Testinde Yakalanan ve PR #151 ile Giderilen 4 Bulgu:**
  1. İptal edilen etkinlikte ham `cancelled` metni → Kırmızı `İptal Edildi` rozetine çevrildi.
  2. Onayı kaldırılan organizatörde `Yayınla` butonunun görünmesi → Gizlendi.
  3. Fiyatın `150.0 TL` görünmesi ve ondalıklı fiyat girişinin engellenmesi → `150 TL` / `99.50 TL` + `step="0.01"` eklendi.
  4. Doğrudan tarayıcı erişiminde 401/403 ham JSON dönmesi → HTML `forbidden.html` ekranına bağlandı.
- **Açık Canlı Doğrulama Takibi:** PR #151 ve `TG-306` (`BR-2.5`) değişikliklerinin PythonAnywhere ortamına dağıtımı sonrası canlı tekrar doğrulaması **`TG-310`** görevinde takip edilmektedir.

---

## 4. Gereksinim – Kod – Test İzlenebilirlik Matrisi (`BR-1.5`, `BR-2.1` – `BR-2.7`)

> **Dal / Merge Durumu Notu (`5852056` bazına göre):** Aşağıdaki matriste geçen **`tests/integration/test_events_venues_ui.py` (`TG-313` / PR #161)** `5852056` baz sürümünde bulunmamakta olup hemen ardından `main`e merge edilmiştir (`0b7a4dd`); **`tests/e2e/test_events_lifecycle_and_search.py` (`TG-311` / PR #162)** ise inceleme aşamasında **açık PR** olup henüz `main` dalına birleştirilmemiştir. Diğer tüm node ID'leri doğrudan `5852056` üzerinde mevcuttur.

| Kural | İş Kuralı Özeti | Kaynak Kod Kanıtı (`5852056`) | Birim / Entegrasyon Pytest Node ID Örnekleri | E2E Test Kanıtı | Durum |
|---|---|---|---|---|---|
| **BR-1.5** | Yalnızca yönetici onaylı organizatör etkinlik oluşturabilir / yayınlayabilir / iptal edebilir. | `app/events/services.py:120–147`, `routes.py:92–113, 167–184`, `services.py:462–473`, `cancellation.py:26–35` | `tests/integration/test_events_qa_regression.py::test_revoked_organizer_no_publish_button`, `tests/integration/test_publish_event.py::test_unapproved_organizer_cannot_publish`, `tests/integration/test_event_cancel_route.py::test_unapproved_organizer_cannot_cancel` | `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_unapproved_organizer_blocked_from_create_and_publish_button[chromium]` *(PR #162 — henüz `main`de değil)* | **Tamamlandı** |
| **BR-2.1** | Salonları yalnızca yöneticiler tanımlar (ad, adres, kapasite, tekil ad). | `app/events/routes.py:322–417`, `services.py:51–105`, `app/core/schema.sql:23–29` (`venues`), `app/templates/events/venues.html:1–35`, `create_venue.html:1–34` | `tests/unit/test_venues.py::test_duplicate_name_rejected`, `tests/integration/test_venues.py::test_admin_can_create_venue_json`, `tests/integration/test_events_venues_ui.py::test_admin_create_venue_ui_success_redirects_and_renders_in_list` *(PR #161 — `5852056` sonrası merge edildi)* | `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_admin_creates_venue_and_unauthorized_gets_html_error[chromium]` *(PR #162 — henüz `main`de değil)* | **Tamamlandı** |
| **BR-2.2** | Başlık, kategori, salon, başlangıç/bitiş, kapasite, fiyat (`0 TL = Ücretsiz`). | `app/events/services.py:156–265`, `templates/events/create.html`, `index.html`, `detail.html` | `tests/unit/test_event_drafts.py::test_approved_organizer_saves_draft_and_reads_it_back`, `tests/integration/test_events_qa_regression.py::test_integer_and_decimal_price_in_list`, `tests/integration/test_events_qa_regression.py::test_create_price_accepts_cents` | `tests/e2e/test_events.py::test_zero_price_is_shown_as_free[chromium]` (`main`), `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_event_detail_and_draft_cancelled_privacy[chromium]` *(PR #162 — henüz `main`de değil)* | **Tamamlandı** |
| **BR-2.3** | Etkinlik kapasitesi salon kapasitesini aşamaz. | `app/events/services.py:225–242` (`238–242`), `services.py:360–378` (`373–374`) | `tests/unit/test_event_drafts.py::test_venue_id_capacity_limit_uses_real_venue_capacity`, `tests/integration/test_publishing_validations.py::test_capacity_over_venue_limit_prevents_publishing`, `tests/integration/test_publishing_validations.py::test_capacity_equal_to_venue_limit_is_valid` | `tests/e2e/test_events.py::test_e2e_01_valid_capacity_saves_draft[chromium]`, `tests/e2e/test_events.py::test_e2e_02_capacity_over_hall_limit_shows_error[chromium]` (`main`) | **Tamamlandı** |
| **BR-2.4** | Aynı salonda zamanı çakışan iki etkinlik yayınlanamaz. | `app/events/services.py:421–442` | `tests/integration/test_publish_event.py::test_publish_time_conflict_returns_conflict_409`, `tests/integration/test_publishing_validations.py::test_adjacent_time_slots_can_be_published[2027-12-01T12:00-2027-12-01T13:00]`, `tests/integration/test_publishing_validations.py::test_same_time_in_different_venue_is_allowed` | `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_organizer_create_publish_overlap_and_lead_time[chromium]` *(PR #162 — henüz `main`de değil)* | **Tamamlandı** |
| **BR-2.5** | Etkinlikler başlangıcından yeterince önceden (en az 60 dk) yayınlanmalıdır. | `app/events/services.py:403–419` (`TG-306` / PR #158) | `tests/unit/test_events_publish_lead_time.py::test_publish_boundary_values[59-False]`, `tests/unit/test_events_publish_lead_time.py::test_publish_boundary_values[60-True]`, `tests/unit/test_events_publish_lead_time.py::test_exact_second_before_boundary_is_rejected` | `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_organizer_create_publish_overlap_and_lead_time[chromium]` *(PR #162 — henüz `main`de değil)* | **Tamamlandı** |
| **BR-2.6** | Başlık, kategori ve tarihe göre hızlı ve Türkçe uyumlu arama (`I/ı`, `İ/i`). | `app/events/services.py:508–563`, `routes.py:49–89`, `templates/events/index.html:23–53` | `tests/unit/test_events_search.py::test_title_contains_search_and_turkish_case_insensitive`, `tests/integration/test_events_search.py::test_guest_search_combines_filters`, `tests/integration/test_events_search.py::test_turkish_characters_and_empty_date_protected` | `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_search_and_filter_events_with_turkish_characters[chromium]` *(PR #162 — henüz `main`de değil)* | **Tamamlandı** |
| **BR-2.7** | Bileti satılmış etkinlik silinemez; yalnızca iptal edilir, bilet/rezervasyon korunur. | `app/events/cancellation.py:16–67`, `migrations.py:22–123`, `services.py:566–612`, `routes.py:284–318` | `tests/unit/test_event_cancellation.py`, `tests/unit/test_events_booking_summary.py`, `tests/unit/test_events_migration_safety.py`, `tests/integration/test_event_cancel_route.py::test_cancel_success_and_ticket_preserved`, `tests/integration/test_events_tickets_payments_contract.py` (`TG-307`) | `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_organizer_cancel_published_event_with_confirm_dialog[chromium]` *(PR #162 — henüz `main`de değil)* | **Events Tamam** *(İade `BR-4.5` & bilet güncelleme `team-tickets`/`team-payments` kapsamında)* |

---

## 5. Team Events Test Dosyaları Özeti

- **Unit testleri (`tests/unit/` — 14 dosya, 230 test):** `test_draft_events.py`, `test_event_cancellation.py`, `test_event_detail_template.py`, `test_event_detail_unit.py`, `test_event_drafts.py`, `test_events.py`, `test_events_booking_summary.py`, `test_events_migration.py`, `test_events_migration_safety.py`, `test_events_publish_lead_time.py`, `test_events_search.py`, `test_publish_event.py`, `test_venues.py`, `test_venues_pb02.py`.
- **Entegrasyon testleri (`tests/integration/` — `5852056`'da 30 dosya / 366 test; `TG-313` PR #161 ile +27 test = 393 test):** `test_draft_events.py`, `test_event_cancel_button.py`, `test_event_cancel_route.py`, `test_event_cancel_visibility.py`, `test_event_detail.py`, `test_event_detail_contract_and_regression.py`, `test_event_detail_negotiation.py`, `test_event_detail_route.py`, `test_event_details.py`, `test_event_draft_privacy_and_404.py`, `test_event_publishing.py`, `test_event_visibility.py`, `test_events.py`, `test_events_button_visibility.py`, `test_events_create_form_ui.py`, `test_events_datetime_display.py`, `test_events_forbidden_page.py`, `test_events_qa_regression.py`, `test_events_schema.py`, `test_events_search.py`, `test_events_tickets_payments_contract.py`, `test_events_venues_ui.py` *(PR #161, `5852056` sonrası `main`e merge edildi)*, `test_publish_event.py`, `test_publish_ui.py`, `test_publishing_authorization.py`, `test_publishing_validations.py`, `test_venues.py`, `test_venues_pb02_auth.py`, `test_venues_schema.py`, `test_event_approval_transitions.py`, `test_organizer_status_transitions.py`.
- **E2E testleri (`tests/e2e/` — `5852056`'da 1 dosya / 6 test; `TG-311` PR #162 ile toplam 12 Chromium testi):** `test_events.py` (6 test, `main`) + `test_events_lifecycle_and_search.py` *(6 test, PR #162 — açık PR, henüz `main`de değil)*.

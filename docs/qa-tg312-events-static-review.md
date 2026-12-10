# TG-312 — Team Events Manuel Statik İnceleme ve Ruff Raporu (Hafta 5 / Sprint 7)

- **Tarih:** 2026-12-10
- **Hazırlayan:** Emircan (`@Emircn10` — Team Events QA / Testçi)
- **İncelenen `main` SHA:** `5852056ad9f49b29f01eacb27586e6f8c94dc3f5`
- **Kaynaklar:** `docs/business-rules.md` (Sürüm 1.3, `BR-1.5`, `BR-2.1`–`BR-2.7`), `docs/decisions/0003-events-lifecycle-and-cancellation-boundary.md`, `docs/interface-contract.md` (Bölüm 2), `app/events/` (5 Python modülü), `app/templates/events/` (7 şablon) ve 45 Events test dosyası.

---

## 1. Otomatik Statik Analiz (`ruff`) Sonucu

İncelenen `5852056` sürümü üzerinde çalıştırılan statik analiz komutları:

| Komut / Kapsam | İncelenen Dosya | Hata Sayısı | Sonuç |
|---|---|---|---|
| `ruff check app/events` | 5 Python dosyası (`__init__.py`, `routes.py`, `services.py`, `cancellation.py`, `migrations.py`) | 0 | **PASS** |
| `ruff check` (Events test dosyaları: 14 unit, 30 integration, 1 E2E) | 45 test dosyası | 0 | **PASS** |
| `ruff check .` (tüm depo) | Tüm Python dosyaları | 0 | **PASS** |

---

## 2. Manuel Statik Kod İnceleme Kontrol Listesi

| Kontrol Alanı | İlgili Kural | İncelenen Kod Konumu (`5852056`) | Değerlendirme |
|---|---|---|---|
| Salon oluşturma yalnızca `admin`, `name`/`address`/`capacity` zorunlu ve `UNIQUE` | `BR-2.1` | `app/events/routes.py:322–417`, `app/events/services.py:51–105`, `app/core/schema.sql:23–29` (`venues`), `app/templates/events/venues.html:1–35`, `create_venue.html:1–34` | **Uygun** — Yetki `@role_required("admin")` / `@_events_html_role_required("admin")` ile sunucu tarafında zorlanıyor; `venues_list_ui` DB'den güncel admin rolünü doğruluyor (`routes.py:329–338`). |
| Etkinlik zorunlu alanları, `draft` başlangıç durumu, `0 TL = Ücretsiz`, ondalıklı fiyat | `BR-2.2` | `app/events/services.py:156–265`, `app/templates/events/create.html:62` (`step="0.01"`), `index.html:85`, `detail.html:89–97` | **Uygun** — `price < 0`, `NaN`/`inf` ve geçersiz tarihler reddediliyor; ücretsiz etkinlikler `"Ücretsiz"` gösteriliyor. |
| Etkinlik kapasitesi salon kapasitesini aşamaz | `BR-2.3` | `app/events/services.py:225–242` (`238–242` taslak), `services.py:360–378` (`373–374` yayınlama) | **Uygun** — Hem oluşturma hem yayınlama aşamasında `venues.capacity` ile doğrulanıyor. |
| Aynı salonda zaman çakışması engeli (bitiş == başlangıç serbest) | `BR-2.4` | `app/events/services.py:421–442` (`start < other_end and end > other_start`) | **Uygun** — Yalnızca aynı salondaki `published` etkinliklerle çakışma engelleniyor; uç uca eklenen etkinliklere izin veriliyor. |
| Etkinlik başlangıcından en az 60 dakika önce yayınlama | `BR-2.5` | `app/events/services.py:403–419` (`UTC+03:00` normalizasyonu, `TG-306` / PR #158) | **Uygun** — Saat dilimsiz girdiler İstanbul saatine (`UTC+03:00`) normalize ediliyor; sınır değer testleri `tests/unit/test_events_publish_lead_time.py` içinde mevcut. |
| Başlık, kategori, tarih arama ve Türkçe harf normalizasyonu (`I/ı`, `İ/i`) | `BR-2.6` | `app/events/services.py:508–563` (`_events_tr_casefold`, `search_events`) | **Uygun** — Tüm kullanıcı girdileri SQL parametreleriyle aktarılıyor (SQL enjeksiyon riski yok); geçersiz tarih formatı güvenli biçimde `[]` dönüyor. |
| Etkinlik iptali, bilet/rezervasyon kayıtlarının korunması ve migration güvenliği | `BR-2.7` | `app/events/cancellation.py:16–67`, `app/events/migrations.py:22–123`, `app/events/services.py:566–612` (`get_event_booking_summary`) | **Uygun** — Yalnızca `events.status = 'cancelled'` güncelleniyor; `tickets`/`reservations` tabloları yalnızca okunuyor; migration öncesi/sonrası `PRAGMA foreign_key_check` ve hata hâlinde `ROLLBACK` uygulanıyor. |
| Organizatör yönetici onayı ve sahiplik kontrolü | `BR-1.5` | `app/events/services.py:120–147`, `routes.py:92–113`, `routes.py:167–184`, `services.py:462–473`, `cancellation.py:26–35` | **Uygun** — Onay sütunu yoksa güvenli varsayılan `False` dönüyor; `organizer_id` istek gövdesinden değil oturumdan (`g.user_id`) alınıyor. |
| HTML / JSON içerik pazarlığı ve 401/403/404 hata yönetimi | `PB-07`, `PR #151` | `app/events/routes.py:20–46`, `routes.py:145–222`, `templates/events/forbidden.html`, `not_found.html` | **Uygun** — Tarayıcı istekleri kullanıcı dostu HTML hata ekranı alırken API istekleri JSON sözleşmesini koruyor; yetkisiz taslak/iptal detay erişimi `404` dönüp başlık sızdırmıyor. |
| Modül sahipliği ve `CODEOWNERS` sınırları | `CONTRIBUTING.md` | `app/events/` ve `app/templates/events/` | **Uygun** — Accounts (`security.py`), Tickets, Payments veya Mobile dosyalarına doğrudan mutasyon yapılmıyor. |

---

## 3. PR #151 ile Kapatılan QA Bulguları Özeti

Önceki manuel/otomatik QA kontrol listesi denetiminde tespit edilen 4 bulgunun `5852056` sürümünde kalıcı olarak giderildiği statik ve dinamik olarak doğrulanmıştır:

| Bulgu | Önceki Sorun | Çözüm Konumu (PR #151) | Durum |
|---|---|---|---|
| **QA-B1** | İptal edilen etkinlik rozeti ham `cancelled` metniyle gösteriliyordu. | `app/templates/events/index.html:69–72`, `detail.html:31–34` (kırmızı `İptal Edildi` rozeti) | **Kapatıldı** (`tests/integration/test_events_qa_regression.py`) |
| **QA-B2** | Onayı kaldırılan organizatör kendi taslak etkinliğinde `Yayınla` butonunu görüyordu. | `app/events/routes.py:77, 167–174`, `index.html:93`, `detail.html:104` | **Kapatıldı** (`test_revoked_organizer_no_publish_button`) |
| **QA-B3** | Fiyatlar `150.0 TL` şeklinde görünüyor ve formda kuruşlu giriş yapılamıyordu. | `app/templates/events/create.html:62` (`step="0.01"`), `index.html:85`, `detail.html:89–97` | **Kapatıldı** (`test_integer_and_decimal_price_in_list`, `test_create_price_accepts_cents`) |
| **QA-B4** | Tarayıcıdan yetkisiz Events GET isteklerinde ham JSON 401/403 yanıtı dönüyordu. | `app/events/routes.py:20–46` (`_events_html_role_required`), `forbidden.html:9` | **Kapatıldı** (`test_direct_browser_forbidden_is_html`, `test_api_forbidden_stays_json`) |

---

## 4. İzlenebilir Açık Gözlemler (Statik İnceleme Bulguları)

| ID | İlgili Kural | Konum (`5852056`) | Gözlem ve Etki | Önem | Takip / Aksiyon |
|---|---|---|---|---|---|
| **F-01** | `BR-2.1`–`BR-2.7` | `docs/interface-contract.md` (Bölüm 2, satır 340–425) | `TG-305` (PR #159) yalnızca `venues.name UNIQUE` ve iki tablo satırını güncellemiştir. Bölüm 2.4'te hâlâ *"`cancelled` henüz yoktur"* ifadesi ve *"Öneri / Açık karar"* etiketleri durmakta; `publish_event`, `cancel_event`, `get_event_booking_summary` ve `search_events` sözleşmeye işlenmemiştir. | **Orta** (dokümantasyon tutarlılığı) | Scrum Master (`@EmreEmir-17`) tarafından `docs/interface-contract.md` Bölüm 2 tamamlama PR'ı ile kapatılmalıdır. |
| **F-02** | `events.status` | `docs/business-rules.md` (Durumlar tablosu) vs. `app/core/schema.sql` | Müşteri dokümanında `sales_closed` ve `completed` durumları listelenmektedir; şemada yalnızca `draft`, `published`, `cancelled` bulunur. | **Orta** (kapsam / durum modeli) | `docs/decisions/0003-events-lifecycle-and-cancellation-boundary.md` kaydına uygun olarak PO ve `team-tickets` ile DB geçişi mi yoksa zamana bağlı türetme mi olacağı kesinleştirilmelidir. |
| **F-03** | `BR-2.2`, `BR-2.3` | `app/events/services.py:8–48` (`validate_event_creation`) | Sprint 1 prototipinden kalan sabit `hall_capacity = 100` doğrulayıcısı dosyada durmaktadır. Üretim rotaları bu fonksiyonu çağırmamaktadır (`create_draft_event` kullanılır), ancak yeni geliştiriciler için kafa karışıklığı oluşturabilir. | **Düşük** (bakım / teknik borç) | Eski unit testler (`tests/unit/test_events.py`) bu fonksiyona bağlı olduğu için bilinçli bırakılmıştır; ileride temizlik görevinde işaretlenebilir. |
| **F-04** | `BR-2.1`, `BR-2.7`, E2E | `app/events/routes.py:295–296, 310–311, 374–417`, `tests/e2e/test_events.py` | `5852056` baz sürümünde `create_venue_ui` ve HTML iptal hata yolları entegrasyon testleriyle kapsanmamıştı (`routes.py` %85); E2E testleri ise yalnızca `/events/create` akışını kapsıyordu. | **Orta** (test kapsaması) | Ayrı QA görevleri ve ayrı PR'lar ile kapatılmaktadır: **`TG-313`** (`tests/integration/test_events_venues_ui.py`, PR #161 — `5852056` sonrası `main`e merge edildi) ve **`TG-311`** (`tests/e2e/test_events_lifecycle_and_search.py`, PR #162 — açık PR, henüz `main`de değil). |

---

## 5. İnceleme Sonucu ve Kapanış

`app/events/` kod tabanı `5852056` sürümü itibarıyla `ruff` statik analizinden **0 hata** ile geçmekte; rol/yetki kontrolleri, iş kuralları (`BR-1.5`, `BR-2.1`–`BR-2.7`), SQL enjeksiyon güvenliği ve yabancı anahtar bütünlüğü açısından kritik bir güvenlik veya mantık açığı barındırmamaktadır. Açık gözlemler (`F-01`–`F-04`) izlenebilir şekilde kayıt altına alınmış olup ilgili SM/QA görevleriyle takip edilmektedir.

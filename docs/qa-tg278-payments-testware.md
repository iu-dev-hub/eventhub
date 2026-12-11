# TG-278 — Team Payments Yapılandırılmış Testware, Kapsama ve BR İzlenebilirlik Raporu (Hafta 6, 7, 9 / Sprint 6)

- **Tarih:** 2026-12-10
- **Hazırlayan:** Mısra Can (`@Misracan165` — Team Payments QA / Testçi)
- **Baz `main` SHA:** `361f34f`
- **Referanslar:** `docs/business-rules.md` (Sürüm 1.3), `docs/decisions/0001-payment-seat-lock-and-idempotency.md`, `docs/qa-tg278-payments-static-review.md`, `tests/unit/test_payments_coverage.py` (PR #137), `tests/integration/test_payments_coverage.py` (PR #137), `tests/e2e/test_payments_e2e.py` (PR #138).

---

## 1. Hafta 6 — Manuel ve AI Destekli Test Üretimi Karşılaştırması

| Ölçüt | Manuel Tasarlanan Testler | AI Destekli Üretilen Testler | QA Gözlemi |
|---|---|---|---|
| **İş kuralı ve Türkçe mesaj uyumu** | `BR-4.3` kart kuralları (`4242` / `0000`) ve Türkçe hata metinleri (`"Yetersiz bakiye"`, `"Geçersiz kart"`) doğrudan koda/kurala göre yazılır. | İlk taslaklarda genel HTTP/İngilizce mesaj varsayımı yapabilmektedir. | Gerçek `gateway.py` ve `index.html` mesajları verilerek her assertion doğrulandı. |
| **Sınır değer ve hata enjeksiyonu** | `MAX_FAILED_ATTEMPTS` (4 vs 5) ve `sqlite3.Error` rollback senaryoları tek tek kurgulanır. | `@pytest.mark.parametrize` ile `None`, sayısal tür, boş metin ve `HTTP 400` payload kombinasyonları hızla üretilir. | `TG-280` (PR #137) kapsamında 21 yeni birim/entegrasyon testiyle tüm sınır ve rollback dalları doğrulandı. |
| **Keşif ve E2E** | `0000` sonrası aynı sayfada tekrar denemede ikinci `/api/seats/lock` çağrısının `409` dönmesi canlı keşifte fark edildi (`PF-03`). | Şablon seçicileri üzerinden hızlı E2E taslağı üretir. | `TG-281` (PR #138) ile `sleep` kullanmayan 5 Playwright E2E testi eklendi ve Chromium'da doğrulandı. |

---

## 2. Hafta 7 — Karar Tablosu, Durum Geçiş Diyagramı ve Sınır Değer Analizi

### 2.1 Ödeme İşlemi Karar Tablosu (`process_payment` — `BR-4.3`, ADR `0001`)

| Hız Sınırı Aşıldı mı? (`>= 5`) | `idempotency_key` Mevcut mu? | Kart 16 Haneli Sayısal mı? | Son 4 Hane | Koltuk Durumu | Beklenen Sonuç |
|---|---|---|---|---|---|
| Evet | — | — | — | — | `success=False`, `"Çok fazla başarısız deneme..."` |
| Hayır | Evet (kayıtlı) | — | — | — | `success=True`, `idempotent=True` (tekrar çekim yok) |
| Hayır | Hayır | Hayır | — | — | `success=False`, `"Geçersiz kart"` |
| Hayır | Hayır | Evet | `0000` | — | `success=False`, `"Yetersiz bakiye"` (hata sayacı +1) |
| Hayır | Hayır | Evet | `4242` | `sold` | `success=False`, `"Koltuk zaten satılmış"` |
| Hayır | Hayır | Evet | `4242` | `available` (kilitsiz) | `success=False`, `"Koltuk kilitli değil"` |
| Hayır | Hayır | Evet | `4242` | `locked` | **`success=True`, koltuk `sold` + `reservations` kaydı** |

### 2.2 Koltuk Durum Geçiş Diyagramı

```mermaid
stateDiagram-v2
    [*] --> available: Koltuk ilk sorgu / kayıt
    available --> locked: POST /api/seats/lock (10 dk kilit)
    locked --> available: POST /api/seats/unlock veya 10 dk süre aşımı (_release_expired)
    locked --> sold: process_payment başarılı (4242 kart)
    sold --> [*]
```

### 2.3 Sınır Değer Analizi Örnekleri

| Alan | Geçerli Sınır | Geçersiz Sınır | Test Konumu |
|---|---|---|---|
| Kart uzunluğu (`BR-4.3`) | 16 hane (`4242424242424242`) | 15 hane / 17 hane / harf | `tests/unit/test_payment_gateway.py` |
| Hız sınırı (`MAX_FAILED_ATTEMPTS = 5`) | 4 başarısız deneme (`True`) | 5 başarısız deneme (`False`) | `tests/unit/test_payments_coverage.py` |
| Zaman penceresi (`FAILED_WINDOW_SECONDS = 300`) | 301. saniyede sıfırlanır (`True`) | 11. saniyede engelli (`False`) | `tests/unit/test_payments_coverage.py` |

---

## 3. Hafta 9 — Kapsama ve İş Kuralı (`BR-4`) İzlenebilirlik Özeti

* **Kapsama (PR #136 + PR #137 doğrulamaları):** `app/payments/` modülünde 85 mevcut test + 21 ek test = **106 ödeme testi** geçmekte; `app/payments/routes.py` **%99**, `app/payments/gateway.py` **%96**, `app/payments/services.py` (tekil `get_seats_status` ile) **%89+** dal/satır kapsamasına ulaşmaktadır.

| Kural Kodu | Açıklama | Durum | İlgili Test Dosyaları |
|---|---|---|---|
| `BR-4.1` | Erken kayıt indirimi (%20, ≥14 gün) | **Eksik** (`PF-01`) | Henüz yok (`amount=100` sabit) |
| `BR-4.2` | Öğrenci indirimi (%25) | **Eksik** (`PF-01`) | Henüz yok (`amount=100` sabit) |
| `BR-4.3` | 16 haneli kart, `0000` yetersiz bakiye reddi | **Var** | `test_payment_gateway.py`, `test_payments.py`, `test_payments_e2e.py` (PR #138) |
| `BR-4.4` / `BR-4.5` | İade kuralları | **Eksik** (`PF-02`) | Henüz yok |
| `BR-4.7` | Organizatör / yönetici raporları | **Eksik** (`PF-02`) | Henüz yok |

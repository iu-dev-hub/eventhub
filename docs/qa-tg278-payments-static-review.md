# TG-278 — Team Payments Manuel Statik İnceleme ve Ruff Raporu (Hafta 5 / Sprint 6)

- **Tarih:** 2026-12-10
- **Hazırlayan:** Mısra Can (`@Misracan165` — Team Payments QA / Testçi)
- **İncelenen `main` SHA:** `361f34f`
- **Kaynaklar:** `docs/business-rules.md` (Sürüm 1.3, `BR-4.1`–`BR-4.7`), `docs/decisions/0001-payment-seat-lock-and-idempotency.md`, `app/payments/` (`__init__.py`, `gateway.py`, `routes.py`, `services.py`), `app/templates/payments/index.html` ve Team Payments test dosyaları.

---

## 1. Otomatik Statik Analiz (`ruff`) Sonucu

| Komut / Kapsam | İncelenen Dosya | Hata Sayısı | Sonuç |
|---|---|---|---|
| `ruff check .` (`main` `361f34f`) | Tüm depo | 0 | **PASS** |
| `ruff check app/payments` | 4 Python dosyası (`__init__.py`, `gateway.py`, `routes.py`, `services.py`) | 0 | **PASS** |
| `ruff format --check app/payments` | 4 Python dosyası | 4 dosya biçimlendirme farkı | **OPEN** (PR #136 `TG-279` ile kapatılıyor) |

---

## 2. Manuel Statik Kod İnceleme Kontrol Listesi

| Kontrol Alanı | İlgili Kural | İncelenen Kod Konumu | Değerlendirme |
|---|---|---|---|
| Kart numarası temizleme, 16 hane kontrolü ve `0000` test kartı reddi | `BR-4.3` | `app/payments/services.py` (`sanitize_card_number`), `app/payments/gateway.py` (`SimulatedPaymentGateway.charge`) | **Uygun** — Boşluk/tire temizleniyor; `0000` ile biten 16 haneli kart `"Yetersiz bakiye"` (`INSUFFICIENT_FUNDS`), `4242` ile biten `"Ödeme başarılı"`, diğerleri `"Geçersiz kart"` dönüyor. |
| Kart bilgisi gizliliği (yalnızca son 4 hane saklanır) | Güvenlik | `app/payments/services.py` (`process_payment`) | **Uygun** — Tam kart numarası, CVV ve son kullanma tarihi veritabanına yazılmıyor; yalnızca `card_last4` kaydediliyor. |
| Koltuk kilitleme, 10 dk süre aşımı ve yarış durumu koruması | `TG-201`, ADR `0001` | `app/payments/services.py` (`lock_seats`, `unlock_seats`, `get_seats_status`, `_release_expired`) | **Uygun** — `BEGIN IMMEDIATE` ile yazma kilidi alınıyor ve geçici kilitlerde kısa bekleme ile tekrar deneniyor. |
| Mükerrer ödeme engeli (idempotency) ve hız sınırı | Güvenlik / ADR `0001` | `app/payments/services.py` (`process_payment`, `check_rate_limit`, `record_failed_attempt`) | **Uygun** — `idempotency_key` tekrarında mevcut rezervasyon döndürülüyor; 5 ardışık başarısız denemede 300 sn hız sınırı uygulanıyor. |
| Veritabanı hata yönetimi ve iç detay gizleme | Güvenlik | `app/payments/routes.py` (`@bp.errorhandler(sqlite3.Error)`) | **Uygun** — Hata detayı sunucu loguna yazılıyor, istemciye genel `"Veritabanı hatası, lütfen tekrar deneyin."` mesajı ve HTTP `500` dönüyor. |
| Modül sahipliği ve `CODEOWNERS` sınırları | `CONTRIBUTING.md` | `app/payments/`, `app/templates/payments/` | **Uygun** — Yalnızca Team Payments kapsamındaki dosyalar üzerinde çalışılmaktadır. |

---

## 3. İzlenebilir Açık Gözlemler (Statik İnceleme & Keşif Bulguları)

| ID | İlgili Kural | Konum | Gözlem ve Etki | Önem | Takip / Aksiyon |
|---|---|---|---|---|---|
| **PF-01** | `BR-4.1`, `BR-4.2` | `app/payments/services.py` (`_decide_payment`) | Ödeme tutarı `gateway.charge(card_number, amount=100)` şeklinde sabit değer (`hard-coded`) olarak geçilmektedir. Erken kayıt (%20) ve öğrenci (%25) indirimleri henüz hesaplanmamaktadır. | **Yüksek** | Sprint 6/7 geliştirmelerinde dinamik fiyat ve indirim hesaplaması eklenmelidir. |
| **PF-02** | `BR-4.4`, `BR-4.5`, `BR-4.7` | `app/payments/` | İade kuralları (7+ gün tam iade, 2–6 gün %50, <48 saat iade yok; organizatör iptalinde tam iade) ve organizatör/yönetici raporları henüz modülde bulunmamaktadır. | **Orta** | İade ve raporlama hikâyeleriyle tamamlanacaktır. |
| **PF-03** | UX / Keşif | `app/templates/payments/index.html` (`form` submit) | `0000` test kartıyla başarısız ödeme denemesinden sonra koltuk `locked` kalmaktadır; kullanıcı aynı sayfada hemen `4242` ile tekrar denerse ikinci `/api/seats/lock` çağrısı `409` dönebilmektedir. | **Orta** | Ödeme formu yeniden denemede mevcut kendi kilidini tanıyacak şekilde iyileştirilmelidir. |
| **PF-04** | Kapsama / E2E | `app/payments/`, `tests/` | `main` (`361f34f`) üzerinde Payments kapsaması ve Playwright E2E testleri eksiktir. | **Orta** | Açık QA PR'ları ile kapatılmaktadır: **PR #136** (`TG-279`), **PR #137** (`TG-280`), **PR #138** (`TG-281`). |

---

## 4. İnceleme Sonucu

`app/payments/` kod tabanı `361f34f` sürümünde `ruff check .` kontrolünden **0 hata** ile geçmektedir. Kart güvenliği, idempotency, hız sınırı ve SQLite işlem bütünlüğü (`BEGIN IMMEDIATE`, `rollback`) sağlanmıştır. Açık iş kuralı eksikleri (`PF-01`–`PF-03`) ve QA kapsaması (`PF-04`) izlenebilir şekilde kayıt altına alınmıştır.

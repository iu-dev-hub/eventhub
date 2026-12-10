# 0001 — Koltuk Kilitleme Eşzamanlılığı ve Ödeme Mükerrerlik (Idempotency) Mimarisi

**Durum:** Önerildi · **Tarih:** 2026-12-08 · **Hikâye:** TG-283 · **Ekip:** team-payments

## Bağlam

EventHub'da birden fazla katılımcının aynı etkinlik koltuğunu eşzamanlı seçmesi durumunda çifte satış (race condition) oluşmasını ve ödeme formunun çift gönderimi ya da ağ tekrarı nedeniyle aynı sipariş için mükerrer tahsilat/bilet üretilmesini engellememiz gerekiyordu. Projenin ortak veritabanı altyapısı tek dosyalı SQLite (`app/core/db.py`) olduğundan, harici servis (Redis vb.) eklemeden deterministik ve atomik bir kilitleme/ödeme stratejisine karar verdik.

## Ölçütler

| Ölçüt | Sonuç | Kanıt |
|---|---|---|
| 1. Eşzamanlı koltuk kilitleme ve ödeme isteklerinde aynı koltuğun yalnızca bir kullanıcıya ayrılması | Sağlandı | `app/payments/services.py` (`BEGIN IMMEDIATE`), `tests/integration/test_concurrency_race_condition.py` (`TG-146`, `TG-147`) |
| 2. Ödemesi tamamlanmayan kilitli koltukların belirlenen süre sonunda otomatik serbest kalması | Sağlandı | `app/payments/services.py` (`LOCK_MINUTES = 10`, `_release_expired`), `tests/integration/test_payment_failure_and_idempotency.py` |
| 3. Aynı `idempotency_key` ile tekrarlanan ödeme isteklerinde mükerrer tahsilat/bilet oluşmaması | Sağlandı | `app/payments/services.py` (`process_payment`), `tests/integration/test_payment_failure_and_idempotency.py` (`TG-139`, `TG-144`) |
| 4. Harici ödeme sağlayıcısına geçiş için soyut sağlayıcı adaptörü sunulması | Sağlandı | `app/payments/gateway.py` (`PaymentGateway`, `SimulatedPaymentGateway`), `tests/unit/test_payment_gateway.py` (`TG-148`, `TG-149`) |
| 5. `team-tickets` ile kilit süresi (10 dk vs 15 dk) ve sözleşme uç noktalarının hizalanması | Kısmen | `docs/interface-contract.md` "4. Payments" bölümü henüz boş (Discussion #128 kapsamında tamamlanacak) |

Ölçüt 5'te `team-payments` kodunda `LOCK_MINUTES = 10` kullanılmaktadır; `team-tickets` tarafındaki 15 dakikalık rezervasyon süresi gereksinimiyle tek bir ortak değerin `docs/interface-contract.md` içinde belgelenmesi eksiktir.

## Karşılaşılan sorunlar

| Sorun | Etkisi | Durum |
|---|---|---|
| Eşzamanlı isteklerde SQLite `database is locked` hatası | Paralel kilitleme/ödeme testlerinde geçici kilit çakışmaları yaşandı (`TG-146`) | Çözüldü (`BEGIN IMMEDIATE` + kısa süreli retry mekanizması) |
| Merge çakışmaları sonrası `app/payments/services.py` içinde mükerrer `get_seats_status` tanımları (`F811`) | Statik analiz (`ruff`) kalite kapısını kırdı ve bakım riskini artırdı | Çözüldü (`PR #136` / `TG-279`, inceleme aşamasında) |
| `team-payments` (10 dk) ve `team-tickets` (15 dk) kilit süresi farkı | Uçtan uca koltuk rezervasyonu ve ödeme akışında tutarsızlık riski | Açık (Scrum of Scrums'ta hizalanacak) |

## Ölçülen değerler

- Paralel koltuk kilitleme testi (`tests/integration/test_concurrency_race_condition.py` / `TG-147`): `threading.Barrier` ile 10 eşzamanlı thread aynı koltuğu kilitlemeye çalıştığında tam 1 başarılı, 9 red (`False`) sonucu ölçüldü.
- Paralel ödeme testi (`tests/integration/test_concurrency_race_condition.py` / `TG-147`): 5 eşzamanlı thread aynı kilitli koltuk için ödeme denediğinde tam 1 başarılı rezervasyon ve bilet üretildi.
- `app/payments/` modülü test kapsaması (`PR #137` / `TG-280` çıktısına göre): %70.83 (106 ödeme testi).
- Üretim ortamında yüksek eşzamanlı yük altındaki yanıt süresi (latency): ölçülmedi.

## Seçenekler

1. **SQLite `BEGIN IMMEDIATE` + Tembel Süre Dolumu (`_release_expired`) + Uygulama İçi Idempotency + `PaymentGateway` Adaptörü:**
   - *Artıları:* Ek altyapı (Redis, arka plan cron/worker) gerektirmez; ortak SQLite şemasıyla ve CI/pytest ortamıyla %100 uyumlu ve deterministik test edilebilir; gerçek ödeme sağlayıcısına geçiş `PaymentGateway` arayüzüyle izole edilmiştir.
   - *Eksileri / Riskler:* Çok yüksek eşzamanlı yazma trafiğinde SQLite dosya seviyesi kilitleme darboğazı oluşturabilir; kilit süresi dolan koltuklar bir sonraki okuma/yazma çağrısında serbest bırakılır.
2. **Harici Bellek-İçi Kilit Servisi (Redis TTL) ve Arka Plan Süre Temizleme İşçisi:**
   - *Artıları:* Yüksek eşzamanlılıkta daha iyi ölçeklenir ve kilitler milisaniye hassasiyetinde otomatik silinir.
   - *Eksileri / Riskler:* Projenin ders kapsamındaki sade Flask + SQLite mimarisine ve GitHub Actions CI ortamına ek servis bağımlılığı ve kurulum karmaşıklığı getirir.

## Öneri

Ekip **1. seçeneği** öneriyor, çünkü:
1. EventHub'ın mevcut Flask + SQLite mimarisine ek bağımlılık getirmeden doğrudan uyum sağlıyor.
2. `BEGIN IMMEDIATE` işlemi ve `idempotency_key` doğrulamasıyla çifte satış ve mükerrer tahsilat risklerini atomik olarak engelliyor.
3. CI ortamında ek servis gerektirmeden yüksek kapsama ve deterministik eşzamanlılık testleriyle doğrulanabiliyor.

## Karar

Henüz onaylanmadı (`Önerildi`). Scrum of Scrums'ta `@iu-dev-hub/scrum-masters` incelemesi ve `team-tickets` ile kilit süresi mutabakatı sonrasında güncellenecektir.

## Sonuçları

- `team-payments`, koltuk kilitleme (`/api/seats/lock`, `/api/seats/status`, `/api/seats/unlock`) ve ödeme (`/api/payment/pay`) davranışlarını bu karar doğrultusunda `docs/interface-contract.md` "4. Payments" bölümünde belgeleyecektir.
- `team-tickets` ve `team-mobile` ekipleri, dolu/kilitli koltuk durumlarında dönen `409 Conflict` yanıtını ve ortak kilit süresini bu mimariye göre hizalamalıdır.
- Gelecekte SQLite'tan PostgreSQL/Redis mimarisine geçilirse bu kayıt yeni bir ADR ile `"Yerini aldı"` durumuna çekilecektir.

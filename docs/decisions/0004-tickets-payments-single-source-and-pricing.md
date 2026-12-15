# 0004 — Bilet ve Ödeme Tek Kaynak Mimarisi, 15 Dakika Rezervasyon Süresi ve İndirimli Fiyatlandırma

**Durum:** Kabul Edildi · **Tarih:** 2026-12-15 · **Ekip:** team-tickets & team-payments (Birleştirme Haftası)

## Bağlam

Tickets modülü bilet sahipliğini, kontenjan hesabını, bekleme listesini ve QR giriş durumunu `tickets` tablosunda (`reserved`, `paid`, `used`, `cancelled`) yönetirken; Payments modülü koltuk kilitleme (`seats`), ödeme deneme logları (`payments`) ve `reservations` / `reservation_seats` tablolarını kullanmaktadır. İki modülün farklı kilit süreleri (`10 dk` vs `15 dk`) ve sabit tutar (`amount=100`) kullanması entegrasyon tutarsızlığına yol açmaktaydı.

## Karar

1. **Tek Kaynak Sorumluluk Sınırı:**
   - Kullanıcı bilet sahipliği, etkinlik kontenjanı, 15 dakikalık ödeme zaman aşımı ve QR giriş doğrulaması için tek gerçek kaynak **`tickets`** tablosudur (`reserved` -> `paid` -> `used` / `cancelled`).
   - `seats`, `payments` ve `reservations` tabloları koltuk eşzamanlılık kilidi (`BEGIN IMMEDIATE`), `idempotency_key` ve ödeme deneme denetimi için kullanılır.
   - `process_payment()` başarılı olduğunda aynı transaction içinde `tickets` kaydını `'paid'` (arayüzde `"Geçerli"`) durumuna geçirir ve benzersiz `qr_code` atar; ödeme başarısız olursa `reserved` biletleri `'cancelled'` yaparak kontenjanı geri açar.
2. **Süre Hizalaması (`BR-3.5`):**
   - `app/payments/services.py` içindeki `LOCK_MINUTES` değeri `10`'dan **`15`** dakikaya çıkarılarak `app/tickets/services.py` (`PAYMENT_TIMEOUT_MINUTES = 15`) ile hizalanmıştır.
3. **Dinamik İndirimli Fiyatlandırma (`BR-4.1`, `BR-4.2`):**
   - Sabit tutar yerine `events.price` baz alınır.
   - Etkinliğe 14 gün veya daha fazla varsa %20 erken kayıt indirimi (`BR-4.1`), kullanıcı öğrenci (`users.is_student = 1`) ise %25 öğrenci indirimi (`BR-4.2`) sunucu tarafında `calculate_discounted_unit_price()` ile hesaplanır.

## Sonuçları

- Ücretsiz etkinlikler (`price == 0`) dışında tüm ücretli ödemeler sunucu tarafından doğrulanmış indirimli tutar üzerinden işlenir.
- QR giriş doğrulaması (`validate_and_use_ticket`) doğrudan `process_payment()` tarafından üretilen `tickets.qr_code` kayıtlarıyla çalışır.

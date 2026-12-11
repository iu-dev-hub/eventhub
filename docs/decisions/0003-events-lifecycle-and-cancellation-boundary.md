# 0003. Etkinlik Yaşam Döngüsü, İptal Sınırları ve Şema Geçiş Kararları

- **Durum:** Kabul Edildi (Sprint 6 — 18/12/2026 Teslim Hedefi)
- **Tarih:** 2026-12-10
- **Sahiplik:** `@iu-dev-hub/team-events` / `@iu-dev-hub/scrum-masters`
- **İlgili İş Kuralları ve Kayıtlar:** `BR-2.1`–`BR-2.7`, `BR-3.1`, `BR-3.3`, `BR-4.5`, `docs/interface-contract.md` (Bölüm 2)

## Bağlam

EventHub uygulamasında etkinlik oluşturma, salon tanımlama ve listeleme, taslak kaydetme, yayınlama, başlık/kategori/tarih arama ve etkinlik iptali akışları geliştirilmiştir. Sprint 6 kapsamında `18/12/2026` teslim hedefine giderken etkinlik durum geçişlerinin, salon-kapasite-zaman çakışması kurallarının, iptal işleminin modüller arası sorumluluk sınırlarının ve mevcut SQLite veritabanlarının veri kaybı olmadan yükseltilmesinin tek ve net bir mimari karara bağlanması gerekmektedir.

## Ölçütler

- **Veri ve yabancı anahtar bütünlüğü:** Mevcut etkinlik, salon, kullanıcı, bilet, rezervasyon ve ödeme kayıtları korunmalı; foreign key ilişkileri bozulmamalıdır.
- **Modül sınırları ve yetki:** Yalnızca yönetici onaylı (`organizer_approved`) ve ilgili etkinliğin sahibi olan organizatör iptal işlemi yapabilmeli; Events modülü başka ekiplerin tablolarını doğrudan mutasyona uğratmamalıdır.
- **Tutarlı sözleşme ve testlenebilirlik:** Servis katmanı, HTTP uç noktaları ve arayüz sözleşmesi (`docs/interface-contract.md`) birbirini tutmalı; birim, entegrasyon ve E2E testleriyle doğrulanmalıdır.

## Karşılaşılan Sorunlar

- İlk SQLite şemasında `events.status` kısıtı yalnızca `'draft'` ve `'published'` değerlerine izin vermekteydi; `'cancelled'` durumunun eklenmesi SQLite'ta doğrudan `ALTER COLUMN` ile yapılamamaktadır.
- `docs/business-rules.md` metninde `sales_closed` ve `completed` durumları geçerken bu durumların veritabanında ayrı bir durum geçişi olarak mı yoksa `start_time` / `end_time` zaman bilgisine göre mi ele alınacağı netleştirilmelidir.
- Etkinlik iptal edildiğinde (`BR-2.7`) bilet durum güncellemesi, otomatik iade (`BR-4.5`) ve katılımcı bildirimlerinin hangi modülün sorumluluğunda olduğu açık bir sınırla tanımlanmalıdır.
- Bilet alım üst sınırında eski notlarda geçen 4 yerine `BR-3.1` gereği kişi başı en fazla 2 bilet kuralının esas alınması gerekmektedir.

## Ölçülen Değerler

- Events birim ve entegrasyon test paketi tüm senaryolarda başarılı çalışmakta ve `app/events/` kapsaması `%70` zorunlu kalite eşiğinin üzerinde yer almaktadır.
- `ruff check` statik analiz kontrolleri `app/events/` kapsamında hatasız (`0` hata) tamamlanmaktadır.
- `migrate_events_cancelled_status` geçişi test ortamında yabancı anahtar kontrolü (`PRAGMA foreign_key_check`), tek seferlik/tekrarlanabilir (`idempotent`) çalışma ve hata durumunda `ROLLBACK` ile doğrulanmıştır.

## Seçenekler

1. **Seçenek A (Kabul Edilen — Kontrollü Durum Geçişi, Salt Okunur Özet ve Güvenli Tablo Yeniden Yapılandırması):**
   - `events.status` için `'draft' -> 'published' -> 'cancelled'` akışı tanımlanır; `sales_closed` ve `completed` durumlarının DB geçişi mi yoksa zaman/iş kuralı türetmesi mi olacağı PO ve Tickets ile kesinleştirilir.
   - Events yalnızca `events.status = 'cancelled'` güncellemesi yapar ve mevcut bilet/rezervasyon kayıtlarını silmeden `get_event_booking_summary` ile salt okunur özet sunar.
   - Eski SQLite şemaları, ön kontroller ve `PRAGMA foreign_keys` yönetimiyle korunan `migrate_events_cancelled_status` ile yükseltilir.
2. **Seçenek B (Mevcut Bilet/Rezervasyon Kayıtlarını Doğrudan Silme veya Başka Modüllere Yazma):**
   - İptal sırasında Events modülünün `tickets` veya `reservations` satırlarını silmesi ya da güncellemesi. Modüller arası bağımlılığı ve iade/denetim izini zayıflatacağı için tercih edilmemiştir.
3. **Seçenek C (Kontrolsüz Şema Değişikliği veya Veritabanını Sıfırlama):**
   - `cancelled` desteği için mevcut veritabanını sıfırlamak veya ön/son foreign key doğrulaması yapmadan şema değiştirmek. Veri kaybı riski nedeniyle reddedilmiştir.

## Öneri

Seçenek A'nın uygulanması; salon-etkinlik ilişkisi (`events.venue_id -> venues.id`), organizatör sahipliği (`events.organizer_id -> users.id`), salon kapasitesi (`BR-2.3`) ve aynı salonda zaman çakışması (`BR-2.4`) kurallarının servis ve veritabanı katmanında korunarak sürdürülmesi önerilmektedir.

## Karar

Seçenek A kabul edilmiştir:

1. **Etkinlik yaşam döngüsü:** Temel durum geçişleri `draft -> published -> cancelled` olarak uygulanır; yayınlanmış etkinlikler yalnızca onaylı sahip organizatör tarafından iptal edilebilir. `sales_closed` ve `completed` durumlarının veritabanı kısıtına dahil edilip edilmeyeceği veya zaman/satış kurallarına göre nasıl türetileceği PO ve `team-tickets` ile ortak kararla netleştirilir.
2. **Salon–etkinlik bütünlüğü:** Her etkinlik geçerli bir salon (`venue_id`) ve organizatör (`organizer_id`) ile ilişkilendirilir; etkinlik kapasitesi salon kapasitesini aşamaz (`BR-2.3`) ve aynı salonda çakışan zaman aralıklarına izin verilmez (`BR-2.4`). İptal edilmiş ve taslak etkinlik detayları yalnızca etkinlik sahibi organizatör ve yöneticiye (`admin`) görünür; diğer kullanıcı ve anonim isteklerde `404` döner.
3. **İptal sorumluluk sınırı (`BR-2.7` / `BR-4.5`):** Events modülü yalnızca `events.status = 'cancelled'` geçişini gerçekleştirir ve mevcut bilet/rezervasyon kayıtlarını silmez. Aktif bilet ve rezervasyon sayıları `get_event_booking_summary(db, event_id)` ile salt okunur olarak sağlanır. Bilet statülerinin güncellenmesi, otomatik iade süreçleri (`BR-4.5`), kullanıcı bildirimleri, etkinlik başlangıcından 1 saat önce satış kapanışı (`BR-3.3`) ve kişi başı en fazla 2 bilet (`BR-3.1`) uygulaması `team-tickets` ve `team-payments` sorumluluk alanındadır.
4. **SQLite migration yaklaşımı:** Mevcut veritabanları yedek alınarak ve açık transaction bulunmadığı doğrulanarak `migrate_events_cancelled_status` ile güncellenir; sütun yapısı, indeks/tetikleyici bütünlüğü ve foreign key kontrolleri sağlanır, herhangi bir hatada değişiklik geri alınır.

## Sonuçları

- Events iptal akışı, bilet ve rezervasyon kayıtlarını bozmadan güvenli biçimde çalışır; `team-tickets` ve `team-payments` kendi iade/satış kurallarını `events.status` ve `get_event_booking_summary` üzerinden güvenle entegre edebilir.
- Eski şemaya sahip veritabanları veri kaybı olmadan `'cancelled'` durumunu destekleyecek şekilde yükseltilebilir.
- `docs/interface-contract.md` Bölüm 2 ve ilgili birim/entegrasyon/E2E testleri bu kararlarla hizalı tutulur.
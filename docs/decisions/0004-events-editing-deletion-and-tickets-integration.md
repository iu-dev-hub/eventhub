# 0004. Salon/Etkinlik Düzenleme, Güvenli Salon Silme Politikası ve Events → Tickets Bilet Al Entegrasyonu

- **Durum:** Kabul Edildi (Events Kapsamı) — Şema/Diğer Ekip Bağımlılıkları Açık Karar Olarak İşaretli
- **Tarih:** 2026-12-15
- **Sahiplik:** `@iu-dev-hub/team-events` / `@iu-dev-hub/scrum-masters`
- **İlgili Belgeler:** `docs/decisions/0003-events-lifecycle-and-cancellation-boundary.md`, `docs/interface-contract.md` (Bölüm 2), `docs/qa-events-management-test-plan.md`, `docs/business-rules.md` (`BR-1.5`, `BR-2.1`–`BR-2.7`, `BR-3.1`, `BR-3.2`, `BR-3.3`, `BR-3.5`, `BR-4.5`)

---

## Bağlam

`0003` numaralı ADR etkinlik yaşam döngüsünü (`draft → published → cancelled`), iptal sorumluluk sınırlarını ve SQLite migration yaklaşımını belirlemişti. `feat/events-complete-management-integration` kapsamında yönetim ekranlarının tamamlanması ve Events → Tickets entegrasyonunun doğrulanması sırasında aşağıdaki mimari kararlar kesinleştirilmiş ve açık bağımlılıklar ayrıştırılmıştır.

---

## Ölçütler

- **Veri ve yabancı anahtar bütünlüğü:** Mevcut etkinlik, salon, bilet, rezervasyon ve ödeme kayıtları korunmalıdır.
- **Modül sınırları:** Events modülü Accounts, Tickets, Payments, Mobile kaynak kodlarına ve `app/core/schema.sql` ortak şemasına SM/ekip onayı olmadan dokunmaz.
- **Gerçekçi ve şeffaf entegrasyon:** Kırık `404` yönlendirme yapılmaz; kesin olarak doğrulanamayan kalan kontenjan sayısı kullanıcıya gerçek bilgi gibi gösterilmez.
- **Sunucu tarafı yetki ve geri alma:** Arayüzde buton gizleme tek başına yeterli kabul edilmez; tüm kritik işlemler güncel DB yetkisi ve `rollback` ile korunur.

---

## Kararlar

### 1. Salon Düzenleme (`GET/POST /events/venues/<id>/edit`, `BR-2.1`, `BR-2.3`)
- Yalnızca oturumda ve veritabanında güncel `admin` rolüne sahip kullanıcılar salon adı, adresi ve kapasitesini güncelleyebilir (`_is_current_admin`).
- `venues.name` tekilliği (`id != venue_id`), maksimum 100 karakter sınırı ve pozitif tam sayı kapasite zorlanır.
- Yeni salon kapasitesi, salona bağlı mevcut etkinliklerin en yüksek kapasitesinden (`MAX(events.capacity)`) küçük olamaz; güncelleme tüm `events.venue_id` ilişkilerini korur ve hata durumunda `rollback` uygulanır.

### 2. Güvenli Salon Silme (`POST /events/venues/<id>/delete`) ve Devre Dışı Bırakma Sınırı
- **Uygulanan — İlişkisiz salonun güvenli silinmesi:** Yalnızca güncel DB `admin`, tarayıcı onay penceresi sonrasında hiçbir etkinliğe bağlı olmayan (`COUNT(events) == 0`) salonları fiziksel olarak silebilir. `GET` isteği `405` ile engellenir.
- **Bağlı salonların korunması:** Salona bağlı en az 1 etkinlik varsa fiziksel silme `409 Conflict` ve Türkçe hata mesajıyla engellenir; etkinlik, bilet, rezervasyon ve ödeme kayıtları korunur.
- **Uygulanmayan — Salon devre dışı bırakma (`venues.is_active`):** Mevcut `app/core/schema.sql` içinde `is_active` sütunu bulunmadığından ortak şemaya dokunulmamış ve sahte devre dışı bırakma butonu eklenmemiştir. Devre dışı bırakma (geçmiş etkinliklerde salon bilgisini koruyup yeni etkinlik seçiminden gizleme) ayrı bir **Scrum Masters şema değişikliği önerisi** olarak raporlanmıştır.

### 3. Taslak Etkinlik Düzenleme (`GET/POST /events/<id>/edit`) ve Durum Sınırları (`BR-1.5`, `BR-2.2`–`BR-2.4`)
- Yalnızca yönetici onaylı etkinlik sahibi organizatör kendi `draft` etkinliğini düzenleyebilir; başka organizatör, onaysız organizatör, katılımcı ve `admin` sunucu tarafında `403` ile engellenir.
- Çakışma kontrolünde düzenlenen etkinliğin kendi kimliği (`id != event_id`) hariç tutulur; aynı salondaki `published` etkinliklerle saat çakışması engellenir.
- `cancelled` etkinlikler düzenlenemez (`409`).
- `published` etkinliklerde salon, saat, fiyat ve kapasite değişikliği bilet/ödeme kayıtlarını etkileyeceği için **PO kararı olmadan kapalı tutulur (`409`)**.

### 4. Etkinlik İptali ve Güvenli Fiziksel Silme Politikası (`BR-2.7`)
- **Mevcut iptal akışı korunmuştur:** `app/events/cancellation.py` ve `POST /events/<id>/cancel` üzerinden yalnızca onaylı etkinlik sahibi organizatör yayınlanmış etkinliği onay penceresiyle `cancelled` yapabilir; bilet, rezervasyon ve ödeme kayıtları silinmez.
- **Uygulanan — Biletsiz/rezervasyonsuz etkinliğin güvenli silinmesi (`POST /events/<id>/delete`, `services.delete_event`):**
  - Yalnızca yönetici onaylı etkinlik sahibi organizatör, `draft` veya `published` durumunda olan ve hiçbir `tickets`, `reservations`, `reservation_seats`, kilitli/satılmış `seats` veya `waitlist` kaydına bağlı olmayan etkinliği tarayıcı onay penceresi sonrasında fiziksel olarak silebilir (`GET` → `405`).
  - Bilet, rezervasyon, ödeme veya kilitli/satılmış koltuk kaydı bulunan etkinlikler fiziksel olarak silinemez (`409 Conflict`); bunun yerine iptal akışı kullanılır.
  - İptal edilmiş (`cancelled`) etkinliklerin geçmiş kayıtları korunur; fiziksel olarak silinemez (`409 Conflict`).
  - Hata veya yabancı anahtar ihlali durumunda `rollback` yapılır; başka modüllerin tabloları değiştirilmez.
- İptal sonrası bilet durum güncellemesi ve gerçek para iadesi (`BR-4.5`) **Team Tickets & Team Payments** sorumluluğundadır.

### 5. Events → Tickets `Bilet Al` Yönlendirmesi ve Kalan Kontenjan Sınırı (`BR-3.1`, `BR-3.2`, `BR-3.3`, `BR-3.5`)
- `main` (`159e519`) üzerinde `/tickets/select/<id>` adresi HTTP `404` döndüğü için Events detay sayfasındaki **Bilet Al** bağlantısı çalışan `url_for("tickets.index", event_id=event.id)` (`/tickets/?event_id=<id>`) adresine güncellenmiştir; Tickets ucu kayıtlı değilse kırık bağlantı gösterilmez.
- `draft` ve `cancelled` etkinliklerde **Bilet Al** bağlantısı gösterilmez; `published` etkinliklerde `BR-3.3` gereği başlangıca 60 dakikadan az kala satış kapanışı engeli uygulanır.
- **Kalan Kontenjan düzeltmesi (Bölüm 6.3):** `app/tickets/services.py` içindeki `get_remaining_capacity(event_id)` incelendiğinde:
  1. Süresi dolmuş `reserved` kayıtlarının salt okunur sorguda filtrelenmediği,
  2. `used` durumundaki biletlerin `ACTIVE_TICKET_STATUSES` dışında kaldığı için boş yer gibi sayıldığı,
  3. Payments'ın `reservations` tablosundaki kayıtların sorguya yansımadığı
  tespit edilmiştir. Bu nedenle kesin olmayan `Kalan Kontenjan: X Kişi` gösterimi Events detay şablonundan kaldırılmış, yalnızca toplam `events.capacity` bilgisi korunmuş ve doğrulanmamış sayı satış kararında kullanılmamıştır.
- **Tickets / Payments Bağımlılıkları (`BLOCKED — Tickets/Payments`):** `app/tickets/routes.py` içindeki `index()` fonksiyonu şu an `event_id` okumadan `event=None` döndürmekte ve istemci tarafında `localStorage` sayaçları kullanmaktadır (`docs/business-rules.md` `BR-3.1` metni `2` bilet yazarken Tickets tarafı eğitmen dokümanına dayalı `4` bilet sınırı uygulamaktadır; bu farklılık ayrı dokümantasyon uyuşmazlığı olarak izlenmektedir). Events ekibinin talepleri GitHub **Discussion #204** (Tickets) ve **Discussion #205** (Payments) üzerinden iletilmiştir; gerçek uçtan uca satın alma, birleşik kontenjan ve iade akışları ilgili açık PR'ların (`#138`, `#200`, `#201`, `#202`, `#214`) tamamlanmasına bağlıdır.

---

## Sonuçları

- Salon düzenleme, ilişkisiz salonun güvenli silinmesi, taslak etkinlik düzenleme ve `BR-2.7` biletsiz/rezervasyonsuz etkinlik güvenli silme (`POST /events/<id>/delete`) mevcut sistemi bozmadan çalışır hâle getirilmiştir.
- Doğrulanmamış kalan kontenjan verisinin kullanıcıya kesin bilgi gibi sunulması engellenmiştir.
- Şema değişikliği (`venues.is_active`), yayınlanmış etkinlik düzenleme ve Tickets/Payments uçtan uca rezervasyon/iade bağımlılıkları şeffaf biçimde açık karar / `BLOCKED` olarak kaydedilmiştir.

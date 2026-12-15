# 0004. Salon/Etkinlik Düzenleme, Silme/Devre Dışı Bırakma Politikası ve Events → Tickets Bilet Al Entegrasyonu

- **Durum:** Önerildi (Team Events — İnceleme ve SM/PO Onayı Bekleyen Maddeler İşaretli)
- **Tarih:** 2026-12-15
- **Sahiplik:** `@iu-dev-hub/team-events` / `@iu-dev-hub/scrum-masters`
- **İlgili Belgeler:** `docs/decisions/0003-events-lifecycle-and-cancellation-boundary.md`, `docs/interface-contract.md` (Bölüm 2), `docs/business-rules.md` (`BR-1.5`, `BR-2.1`–`BR-2.7`, `BR-3.1`, `BR-3.2`, `BR-3.3`, `BR-4.5`)

---

## Bağlam

`0003` numaralı ADR etkinlik yaşam döngüsünü (`draft → published → cancelled`), iptal sorumluluk sınırlarını ve SQLite migration yaklaşımını belirlemişti. Yönetim ekranlarının tamamlanması ve Events → Tickets geçişinin uçtan uca bağlanması sürecinde beş ek karar noktası ortaya çıkmıştır:

1. Salon düzenleme yetkisi ve bağlı etkinlik kapasite bütünlüğü,
2. Salon devre dışı bırakma (`is_active`) veya fiziksel silme politikası,
3. Taslak etkinlik düzenleme ile yayınlanmış/iptal edilmiş etkinliklerin korunması,
4. Etkinlik fiziksel silme ile iptal (`BR-2.7`) arasındaki sınır,
5. Events detay sayfasındaki **Bilet Al** yönlendirmesi (`/tickets/?event_id=<id>`) ve kalan kontenjanın yetkili veri kaynağı.

---

## Ölçütler

- **Veri ve yabancı anahtar bütünlüğü:** Mevcut etkinlik, salon, bilet, rezervasyon ve ödeme kayıtları korunmalıdır.
- **Modül sınırları:** Events modülü `app/tickets/`, `app/payments/`, `app/accounts/` ve `app/core/schema.sql` dosyalarını ilgili ekip / SM onayı olmadan değiştirmemelidir.
- **Gerçek çalışan entegrasyon:** Arayüzdeki **Bilet Al** bağlantısı `404` dönen sahte/eksik bir URL'ye gitmemeli; satış kapanışı (`BR-3.3`) ve kontenjan doluluğu (`BR-3.2`) gözetilmelidir.
- **Şeffaf kapsam:** PO veya SM kararı bekleyen işlemler tamamlanmış gibi gösterilmemelidir.

---

## Kararlar

### 1. Salon Düzenleme (`BR-2.1`, `BR-2.3`)
- Yalnızca oturumda ve veritabanında güncel `admin` rolüne sahip kullanıcılar `GET/POST /events/venues/<id>/edit` üzerinden salon adı, adresi ve kapasitesini güncelleyebilir.
- `venues.name` tekilliği (`id != venue_id`), maksimum 100 karakter sınırı ve pozitif tam sayı kapasite zorlanır.
- Yeni salon kapasitesi, bu salona bağlı mevcut etkinliklerin en yüksek kapasitesinden (`MAX(events.capacity)`) küçük olamaz; güncelleme tüm `events.venue_id` ilişkilerini korur.

### 2. Salon Devre Dışı Bırakma ve Silme Politikası *(SM / PO Kararı Bekleniyor)*
- Bağlı etkinliği olan bir salon **asla fiziksel olarak silinmez**.
- Mevcut `app/core/schema.sql` içindeki `venues` tablosunda `is_active` sütunu bulunmamaktadır. Ortak şema Scrum Masters onayı gerektirdiğinden **devre dışı bırakma (`venues.is_active INTEGER NOT NULL DEFAULT 1`) şema önerisi olarak raporlanmıştır** ve SM onayı alınmadan uygulanmamıştır.
- İlişkili kaydı olmayan salonların fiziksel silinmesi için PO/SM onayı beklenmektedir.

### 3. Taslak Etkinlik Düzenleme ve Yayınlanmış/İptal Sınırı (`BR-1.5`, `BR-2.2`–`BR-2.4`)
- Yalnızca yönetici onaylı etkinlik sahibi organizatör kendi `draft` etkinliğini `GET/POST /events/<id>/edit` ile düzenleyebilir.
- `admin` rolü denetim amaçlı görüntüleme yetkisine sahiptir; organizatör yerine etkinlik düzenlemez.
- Çakışma kontrolünde düzenlenen etkinliğin kendi kaydı (`id != event_id`) hariç tutulur; aynı salondaki `published` etkinliklerle çakışma engellenir.
- `cancelled` etkinlikler kesinlikle düzenlenemez (`409`).
- `published` etkinliklerde salon, saat, fiyat ve kapasite değişikliği bilet/ödeme kayıtlarını etkileyeceği için **PO kararı olmadan düzenlemeye kapalı tutulur (`409`)**.

### 4. Etkinlik Silme vs. İptal Politikası (`BR-2.7`)
- Bileti satılmış, aktif rezervasyonu bulunan veya yayınlanmış etkinlikler fiziksel olarak silinmez; iptal (`POST /events/<id>/cancel` → `status = 'cancelled'`) akışı kullanılır.
- İlişkisiz `draft` etkinliklerin fiziksel silinmesi için açık PO/SM iş kuralı onayı bulunmadığından şimdilik uygulanmamıştır.

### 5. Events → Tickets `Bilet Al` Yönlendirmesi ve Kalan Kontenjan (`BR-3.1`, `BR-3.2`, `BR-3.3`, `BR-4.5`)
- `main` (`159e519`) üzerinde `app/tickets/routes.py` yalnızca `GET /tickets/` (`tickets.index`) uç noktasını sunar (`/tickets/select/<id>` HTTP `404` dönmektedir); `app/templates/tickets/index.html` ise `?event_id=<id>` parametresini okuyarak ilgili etkinliği seçer.
- Bu nedenle Events detay sayfasındaki **Bilet Al** bağlantısı `url_for("tickets.index", event_id=event.id)` (`/tickets/?event_id=<id>`) ile dinamik olarak üretilir; Tickets uç noktası kayıtlı değilse kırık bağlantı yerine bilgilendirme gösterilir.
- `draft` ve `cancelled` etkinliklerde **Bilet Al** bağlantısı gösterilmez.
- `published` etkinliklerde:
  - `BR-3.3` gereği başlangıca 60 dakikadan az kaldıysa satış kapalı uyarısı gösterilir ve satın alma bağlantısı gizlenir.
  - `BR-3.2` gereği kalan kontenjan yalnızca `app.tickets.services.get_remaining_capacity(event_id)` üzerinden **salt okunur** okunur; `0` ise **"Kontenjan dolmuştur."** uyarısı gösterilir ve satın alma bağlantısı gizlenir.
- **Açık entegrasyon bağımlılığı:** `app.tickets.services.get_remaining_capacity` şu an süresi dolmuş `reserved` kayıtları salt okunur sorguda filtrelememekte ve Payments'ın `reservations` tablosuyla tek kaynakta birleşmemektedir. Ayrıca `app/tickets/routes.py`'deki `index()` fonksiyonu `event=None` döndürdüğü için gerçek etkinlik başlığı/tarihi/kontenjanının Tickets sayfasında gösterilmesi ve `BR-3.1` (4 yerine 2 bilet sınırı) hizalaması `team-tickets` sorumluluğundadır.

---

## Sonuçları

- Salon ve taslak etkinlik yönetimi mevcut verileri bozmadan, sunucu tarafı yetki ve geri alma (`rollback`) güvencesiyle tamamlanmıştır.
- Events detay sayfasındaki kırık `404` Bilet Al bağlantısı çalışan `/tickets/?event_id=<id>` uç noktasına bağlanmıştır.
- SM/PO veya Tickets/Payments kararı gerektiren maddeler (salon `is_active` şeması, fiziksel silme, yayınlanmış etkinlik düzenleme, birleşik kalan kontenjan ve iptal sonrası iade) açıkça ayrıştırılmış ve yanlışlıkla tamamlandı olarak işaretlenmemiştir.

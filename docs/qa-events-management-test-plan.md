# Team Events — Manuel Test Senaryoları, Hata Raporu Şablonu ve BR İzlenebilirlik Planı

- **Tarih:** 2026-12-17
- **Dal:** `fix/events-final-br-acceptance-readiness`
- **Modül:** `team-events` (`app/events/`, `app/templates/events/`)
- **Rol Ayrımı:**
  - **Geliştirici sorumluluğu:** `app/events/` servis/rota geliştirmeleri ve unit/integration otomatik testleri.
  - **Testçi (QA) sorumluluğu:** Bağımsız manuel doğrulama (`EVT-TC-001`–`EVT-TC-038`), sınır değer/karar tablosu/durum geçişi kontrolü, hata kaydı oluşturma, Playwright E2E doğrulaması ve `BLOCKED` entegrasyon bağımlılıklarının takibi.
- **Durum Kuralı:** Testçi tarafından tarayıcıda bizzat çalıştırılmamış manuel senaryolar **`NOT RUN`**, Tickets/Payments bağımlılığı nedeniyle çalıştırılamayan senaryolar **`BLOCKED`** olarak işaretlenmiştir; çalıştırılmayan hiçbir senaryo `PASS` gösterilmemiştir.

---

## 1. Test Verileri (Manuel Test Hazırlık Seti)

| Veri Kodu | Tür | Değerler | Kullanıldığı Testler |
|---|---|---|---|
| `U-ADMIN` | Kullanıcı | `role='admin'` (oturum + DB'de güncel admin) | `EVT-TC-001`–`011`, `016` |
| `U-ORG-OK` | Kullanıcı | `role='organizer'`, `organizer_approved=1` | `EVT-TC-003`, `012`, `017`–`025` |
| `U-ORG-NO` | Kullanıcı | `role='organizer'`, `organizer_approved=0` | `EVT-TC-014`, `021` |
| `U-ORG-2` | Kullanıcı | İkinci onaylı organizatör (etkinlik sahibi değil) | `EVT-TC-013`, `023` |
| `U-PART` | Kullanıcı | `role='participant'` | `EVT-TC-003`, `015`, `026`–`032` |
| `V-LINKED` | Salon | `Ana Konferans Salonu`, Adres: `Beyazıt, İstanbul`, Kapasite: `100` (bağlı etkinlik kapasitesi `100`) | `EVT-TC-004`–`008`, `010` |
| `V-EMPTY` | Salon | `Boş Test Salonu`, Adres: `Vezneciler, İstanbul`, Kapasite: `50` (bağlı etkinlik yok) | `EVT-TC-009`, `011` |
| `E-DRAFT` | Etkinlik | `Taslak Seminer`, `Eğitim`, `V-LINKED`, `2027-05-10 10:00–12:00`, Kapasite `60`, Fiyat `100`, `draft` | `EVT-TC-012`–`020` |
| `E-PUB` | Etkinlik | `Yayındaki Konser`, `Konser`, `V-LINKED`, `2027-05-10 14:00–16:00`, Kapasite `100`, Fiyat `150`, `published` | `EVT-TC-016`, `019`, `022`, `026` |
| `E-CAN` | Etkinlik | `İptal Etkinlik`, `Konser`, `V-LINKED`, `2027-05-11 10:00–12:00`, Kapasite `50`, Fiyat `50`, `cancelled` | `EVT-TC-017`, `024`, `027` |

---

## 2. Manuel Test Senaryoları (`EVT-TC-001` – `EVT-TC-038`)

### 2.1 Salon Oluşturma ve Düzenleme (`BR-2.1`, `BR-2.3` — BVA & Negatif Test)

| Test ID | İş Kuralı | Amaç | Ön Koşullar | Adımlar | Test Verileri | Beklenen Sonuç | Gerçekleşen Sonuç | Test Durumu | Hata Kaydı |
|---|---|---|---|---|---|---|---|---|---|
| `EVT-TC-001` | `BR-2.1` | Admin yeni salon oluşturur | `U-ADMIN` girişli | `/events/venues/create` aç → alanları doldur → Kaydet | `Yeni Salon`, `Fatih`, `100` | `302` → `/events/venues`, başarı mesajı, yeni kart görünür | — | `NOT RUN` | — |
| `EVT-TC-002` | `BR-2.1` | Admin mevcut salonu düzenler | `U-ADMIN` girişli, `V-LINKED` mevcut | `/events/venues` → `Düzenle` → adresi ve kapasiteyi güncelle → Kaydet | `V-LINKED`, kapasite `101` | Form dolu gelir; kayıtta başarı mesajı, `events.venue_id` korunur | — | `NOT RUN` | — |
| `EVT-TC-003` | `BR-2.1` | Organizatör, katılımcı ve anonim salon düzenleyemez | `U-ORG-OK`, `U-PART`, anonim | `/events/venues` aç; doğrudan `/events/venues/1/edit` GET/POST dene | Geçerli salon verisi | Kartta `Düzenle` gizli; doğrudan erişimde `401`/`403`, DB değişmez | — | `NOT RUN` | — |
| `EVT-TC-004` | `BR-2.1` | Boş ad/adres ve duplike ad reddedilir | `U-ADMIN` girişli, `V-LINKED` & `V-EMPTY` mevcut | Boş ad, boş adres ve `V-EMPTY` adını girerek kaydet | `""`, `"   "`, `Boş Test Salonu` | Hata mesajı döner (`UNIQUE` için `"zaten mevcut"`), eski veri korunur | — | `NOT RUN` | — |
| `EVT-TC-005` | `BR-2.1` | Salon adı uzunluk BVA (`100` vs `101`) | `U-ADMIN` girişli | Önce 100, sonra 101 karakter adla güncelle | `"A"*100`, `"A"*101` | `100` kabul edilir; `101` reddedilir, önceki veri korunur | — | `NOT RUN` | — |
| `EVT-TC-006` | `BR-2.1` | Salon kapasitesi BVA (`-1`, `0`, `1`, `100`, `10000`) | `U-ADMIN` girişli, `V-EMPTY` mevcut | Her değeri sırayla dene | `-1`, `0`, `1`, `100`, `10000` | `-1` ve `0` reddedilir; `1`, `100`, `10000` kabul edilir | — | `NOT RUN` | — |
| `EVT-TC-007` | `BR-2.3` | Bağlı etkinlik kapasitesi `100` iken BVA (`99`, `100`, `101`) | `U-ADMIN` girişli, `V-LINKED` (`E-PUB` cap=`100`) | Kapasiteyi sırayla `99`, `100`, `101` yap | `99`, `100`, `101` | `99` reddedilir (kapasite `100` kalır); `100` ve `101` kabul edilir | — | `NOT RUN` | — |
| `EVT-TC-008` | `BR-2.1` | Salon güncellemesi `events.venue_id` ilişkisini korur | `U-ADMIN` girişli, `V-LINKED` & `E-PUB` | `V-LINKED` adını/adresini değiştir → `E-PUB` detayını aç | `Ana Salon v2`, `Yeni Adres` | `E-PUB` detayında yeni salon adı ve adresi görünür, FK bozulmaz | — | `NOT RUN` | — |

### 2.2 Güvenli Salon Silme (`BR-2.1` — Negatif & Veri Bütünlüğü)

| Test ID | İş Kuralı | Amaç | Ön Koşullar | Adımlar | Test Verileri | Beklenen Sonuç | Gerçekleşen Sonuç | Test Durumu | Hata Kaydı |
|---|---|---|---|---|---|---|---|---|---|
| `EVT-TC-009` | `BR-2.1` | Admin bağlı etkinliği olmayan salonu siler | `U-ADMIN` girişli, `V-EMPTY` mevcut | `/events/venues` → `V-EMPTY` `Sil` → onay penceresini onayla | `V-EMPTY` | Onay penceresi çıkar; `"Salon başarıyla silindi."`, kart listeden kalkar | — | `NOT RUN` | — |
| `EVT-TC-010` | `BR-2.1` | Bağlı etkinliği olan salon silinemez | `U-ADMIN` girişli, `V-LINKED` mevcut | `/events/venues` → `V-LINKED` `Sil` → onayla (ve JSON POST dene) | `V-LINKED` | HTML hata mesajı / JSON `409 Conflict`; salon ve bağlı etkinlikler korunur | — | `NOT RUN` | — |
| `EVT-TC-011` | `BR-2.1` | Admin olmayan kullanıcı ve GET isteği silme yapamaz | `U-ORG-OK`, `U-PART`, `U-ADMIN` | Yetkisiz rollerle POST ve admin ile `GET /events/venues/<id>/delete` dene | `V-EMPTY` | Yetkisizlerde `401`/`403`, GET isteğinde `405`; kayıt silinmez | — | `NOT RUN` | — |

### 2.3 Taslak Etkinlik Düzenleme (`BR-1.5`, `BR-2.2`–`BR-2.4` — Karar Tablosu & BVA)

| Test ID | İş Kuralı | Amaç | Ön Koşullar | Adımlar | Test Verileri | Beklenen Sonuç | Gerçekleşen Sonuç | Test Durumu | Hata Kaydı |
|---|---|---|---|---|---|---|---|---|---|
| `EVT-TC-012` | `BR-2.2` | Onaylı sahip kendi taslağını düzenler | `U-ORG-OK` girişli, `E-DRAFT` | `/events/<id>` → `Etkinliği Düzenle` → 7 alanı kontrol et → güncelle → Kaydet | Başlık, kategori, salon, tarih, kapasite `50`, fiyat `0` | 7 alan otomatik dolu gelir; kayıtta `/events/<id>` yönlendirmesi ve başarı mesajı | — | `NOT RUN` | — |
| `EVT-TC-013` | `BR-1.5` | Başka organizatör taslağı düzenleyemez | `U-ORG-2` girişli | `/events/<E-DRAFT>/edit` GET/POST dene | Herhangi veri | `403` engeli, eski taslak korunur | — | `NOT RUN` | — |
| `EVT-TC-014` | `BR-1.5` | Onaysız organizatör düzenleyemez | `U-ORG-NO` girişli | `/events/<id>/edit` GET/POST dene | Herhangi veri | `403` engeli, buton gizli | — | `NOT RUN` | — |
| `EVT-TC-015` | `BR-1.5` | Katılımcı ve admin düzenleyemez | `U-PART`, `U-ADMIN` girişli | Detayda buton kontrolü + `/events/<E-DRAFT>/edit` GET/POST | Herhangi veri | `Etkinliği Düzenle` gizli; doğrudan istek `403` | — | `NOT RUN` | — |
| `EVT-TC-016` | `BR-2.2` | Yayınlanmış etkinlik düzenlenemez | `U-ORG-OK` girişli, `E-PUB` | `E-PUB` detayını aç + `/events/<E-PUB>/edit` dene | Herhangi veri | Buton gizli; HTML `302`+hata / JSON `409`, kayıt değişmez | — | `NOT RUN` | — |
| `EVT-TC-017` | `BR-2.7` | İptal edilmiş etkinlik düzenlenemez | `U-ORG-OK` girişli, `E-CAN` | `E-CAN` detayını aç + `/events/<E-CAN>/edit` dene | Herhangi veri | Buton gizli; HTML `302`+hata / JSON `409`, kayıt değişmez | — | `NOT RUN` | — |
| `EVT-TC-018` | `BR-2.2`, `BR-2.3` | Fiyat BVA (`-1`, `0`, `1`), kapasite aşımı ve tarih (`start==end`, `start>end`) | `U-ORG-OK` girişli, `E-DRAFT` | Her geçersiz/geçerli sınırı formda gönder | Fiyat `-1`/`0`/`1`; kapasite `101`; eşit/ters tarih | `-1`, kapasite `101`, eşit/ters tarih reddedilir (eski veri korunur); `0` ve `1` kabul | — | `NOT RUN` | — |
| `EVT-TC-019` | `BR-2.4` | Aynı salonda çakışma engeli ve kendi ID hariç tutma | `U-ORG-OK`, `E-DRAFT` & `E-PUB` (`14:00–16:00`) | Önce `15:00–17:00` (`V-LINKED`), sonra `12:00–14:00` (`V-LINKED`) veya farklı salon dene | Çakışan vs. uç uca saat | `15:00–17:00` reddedilir (`409`/hata); `12:00–14:00` ve kendi saati kabul edilir | — | `NOT RUN` | — |

### 2.4 Yayınlama (`BR-2.5`) ve İptal (`BR-2.7`) — Durum Geçişi & Sınır Değer

| Test ID | İş Kuralı | Amaç | Ön Koşullar | Adımlar | Test Verileri | Beklenen Sonuç | Gerçekleşen Sonuç | Test Durumu | Hata Kaydı |
|---|---|---|---|---|---|---|---|---|---|
| `EVT-TC-020` | `BR-2.5` | Yayınlama 59 / 60 / 61 dk sınır değerleri | `U-ORG-OK` girişli | Başlangıcı `+59 dk`, `+60 dk`, `+61 dk` olan taslakları yayınla | `now+59m`, `now+60m`, `now+61m` | `59 dk` reddedilir (`draft` kalır); `60 dk` ve `61 dk` yayınlanır (`published`) | — | `NOT RUN` | — |
| `EVT-TC-021` | `BR-1.5` | Yetkisiz / onaysız kullanıcı yayınlayamaz | `U-ORG-NO`, `U-ORG-2`, `U-PART` | `POST /events/<E-DRAFT>/publish` | — | `403` / hata flash, etkinlik `draft` kalır | — | `NOT RUN` | — |
| `EVT-TC-022` | `BR-2.7` | Onaylı sahip yayınlanmış etkinliği onay penceresiyle iptal eder | `U-ORG-OK`, `E-PUB` + bağlı `paid` bilet | Detay → `Etkinliği İptal Et` → önce İptal, sonra Tamam seç | `E-PUB` | İptal seçiminde yayında kalır; Tamam'da `cancelled`, kırmızı `İptal Edildi` rozeti, bilet korunur | — | `NOT RUN` | — |
| `EVT-TC-023` | `BR-2.7` | Başka organizatör iptal edemez | `U-ORG-2` girişli | `POST /events/<E-PUB>/cancel` | — | `403`, etkinlik `published` kalır | — | `NOT RUN` | — |
| `EVT-TC-024` | `BR-2.7` | İptal edilmiş etkinlik tekrar iptal edilemez / yayınlanamaz | `U-ORG-OK`, `E-CAN` | `POST /cancel` ve `POST /publish` dene | `E-CAN` | Her ikisi `409` / hata flash ile reddedilir | — | `NOT RUN` | — |

### 2.5 Bilet Al ve Kalan Kontenjan Entegrasyonu (`BR-3.1`, `BR-3.2`, `BR-3.3`, `BR-3.5`, `BR-4.5`)

| Test ID | İş Kuralı | Amaç | Ön Koşullar | Adımlar | Test Verileri | Beklenen Sonuç | Gerçekleşen Sonuç | Test Durumu | Hata Kaydı |
|---|---|---|---|---|---|---|---|---|---|
| `EVT-TC-025` | `BR-3.3` | Satış açık (`>= 60 dk`) yayınlanmış etkinlikte Bilet Al bağlantısı | Anonim / `U-PART`, `E-PUB` | `/events/<E-PUB>` aç → `Bilet Al` linkini incele | `E-PUB` (`start >= now+60m`) | `href="/tickets/?event_id=<id>"` görünür; kesin olmayan `Kalan Kontenjan` gösterilmez; toplam kapasite görünür | — | `NOT RUN` | — |
| `EVT-TC-026` | `BR-3.3` | Başlangıca `< 60 dk` kala Bilet Al gizlenir | `U-PART`, `start = now+30m` yayınlanmış etkinlik | `/events/<id>` aç | `start = now+30m` | `Bilet Al` gizli; `"Bilet satışı etkinlik başlangıcından 1 saat önce kapanmıştır."` görünür | — | `NOT RUN` | — |
| `EVT-TC-027` | `BR-2.7` | Taslak ve iptal etkinlikte Bilet Al gizlenir | `U-ORG-OK`, `E-DRAFT`, `E-CAN` | `/events/<E-DRAFT>` ve `/events/<E-CAN>` aç | `E-DRAFT`, `E-CAN` | `Bilet Al` ve `/tickets/?event_id=` bağlantısı yok | — | `NOT RUN` | — |
| `EVT-TC-028` | `BR-3.1`, `BR-3.2` | Tickets sayfasında gerçek etkinliğin yüklenmesi ve bilet sınırı kontrolü | Tickets `index()` DB yüklemesi tamamlanmış olmalı | `Bilet Al` tıkla → `/tickets/?event_id=<id>` incele | `E-PUB` | Gerçek etkinlik başlığı/tarihi/salonu yüklenir ve PO ile kesinleşen bilet sınırı uygulanır | `app/tickets/routes.py:12` `event=None` döndürüyor (bkz. Discussion #204); `BR-3.1` 2 vs. 4 bilet sınırı dokümantasyon uyuşmazlığı açık | **`BLOCKED`** | Tickets bağımlılığı (Discussion #204) |
| `EVT-TC-029` | `BR-3.5` | Tickets üzerinden gerçek sunucu rezervasyonu ve Payments'a geçiş | Tickets `POST /tickets/purchase` UI bağlantısı + koltuksuz Payments akışı | Bilet adedi seç → rezerve et → ödemeye geç | 1–2 bilet | SQLite'da gerçek `reserved` kaydı oluşur ve Payments ödeme sonrası `paid` olur | Tickets UI yalnız `localStorage` kullanıyor; Payments koltuksuz akış açık PR `#214` / Discussion `#205` aşamasında | **`BLOCKED`** | Tickets/Payments bağımlılığı (`#200`, `#201`, `#202`, `#214`) |
| `EVT-TC-030` | `BR-3.2` | Kalan kontenjan BVA (`10→0`, `10→9`, `10→10`, dolu engel, iptal sonrası açılma) | Tickets/Payments birleşik kontenjan servisi | Bilet al/iptal et → kalan kontenjanı doğrula | Kapasite `10` | `10 → 1 → 0` doğru hesaplanır; doluysa satış engellenir | `get_remaining_capacity` süresi dolmuş `reserved` / `used` bilet ve `reservations` tablosunu eksik sayıyor | **`BLOCKED`** | Tickets/Payments bağımlılığı (Discussion #204) |
| `EVT-TC-031` | `BR-3.5`, `BR-3.6` | Süresi dolmuş rezervasyon serbest kalır; `used` bilet kapasiteden düşmez | Tickets birleşik kontenjan düzeltmesi | 15 dk geçmiş `reserved` ve QR okutulmuş `used` biletle kontenjanı kontrol et | `reserved` (>15 dk), `used` | Süresi dolan serbest kalır; `used` dolu sayılmaya devam eder | `get_remaining_capacity` bu iki durumu hatalı işliyor | **`BLOCKED`** | Tickets bağımlılığı (Discussion #204) |
| `EVT-TC-032` | `BR-4.5` | Etkinlik iptali sonrası bilet durumu güncelleme ve tam iade | Tickets/Payments iptal-iade entegrasyonu | `E-PUB` iptal et → bilet/ödeme iade durumunu kontrol et | `paid` biletli etkinlik | Events `cancelled` yapar; Payments tam iade uygular | İade/bilet güncelleme entegrasyonu Tickets/Payments tarafında tamamlanmadı (Discussion #205) | **`BLOCKED`** | Tickets/Payments bağımlılığı (`#138`, `#205`) |

### 2.6 Güvenli Etkinlik Silme (`BR-2.7` — Durum Geçişi, Negatif & Veri Bütünlüğü)

| Test ID | İş Kuralı | Amaç | Ön Koşullar | Adımlar | Test Verileri | Beklenen Sonuç | Gerçekleşen Sonuç | Test Durumu | Hata Kaydı |
|---|---|---|---|---|---|---|---|---|---|
| `EVT-TC-033` | `BR-2.7` | Onaylı sahip biletsiz taslak etkinliği onay penceresiyle siler | `U-ORG-OK` girişli, `E-DRAFT` (biletsiz) | `/events/<E-DRAFT>` → `Etkinliği Sil` → önce İptal, sonra Tamam seç | `E-DRAFT` | İptal'de kayıt korunur; Tamam'da `302` → `/events/`, `"Etkinlik başarıyla silindi."` flash, kayıt DB'den kalkar | — | `NOT RUN` | — |
| `EVT-TC-034` | `BR-2.7` | Onaylı sahip biletsiz ve rezervasyonsuz yayınlanmış etkinliği silebilir | `U-ORG-OK` girişli, biletsiz `published` etkinlik | `/events/<id>` → `Etkinliği Sil` → Tamam seç | Biletsiz `published` | Etkinlik silinir, salon ve diğer etkinlikler korunur | — | `NOT RUN` | — |
| `EVT-TC-035` | `BR-2.7` | Biletli veya rezervasyonlu/ödemeli etkinlik silinemez; iptal edilebilir | `U-ORG-OK`, `E-PUB` + bağlı `paid` bilet veya `reservations`/`payments` kaydı | Detayı aç (`Etkinliği Sil` gizli olduğunu gör) + doğrudan `POST /events/<id>/delete` dene + `POST /cancel` dene | Biletli/ödemeli `E-PUB` | Silme `409 Conflict` ile reddedilir, bilet/rezervasyon/ödeme korunur; `Etkinliği İptal Et` ile iptal edilebilir | — | `NOT RUN` | — |
| `EVT-TC-036` | `BR-2.7` | İptal edilmiş (`cancelled`) etkinlik silinemez | `U-ORG-OK`, `E-CAN` | Detayı aç + doğrudan `POST /events/<E-CAN>/delete` dene | `E-CAN` | `Etkinliği Sil` gizli; `POST` `409 Conflict` ile reddedilir, geçmiş kayıt korunur | — | `NOT RUN` | — |
| `EVT-TC-037` | `BR-1.5`, `BR-2.7` | Başka organizatör, onaysız organizatör, katılımcı, admin ve anonim silemez | `U-ORG-2`, `U-ORG-NO`, `U-PART`, `U-ADMIN`, anonim | `POST /events/<E-DRAFT>/delete` dene | `E-DRAFT` | Anonim `401`, diğer yetkisiz roller `403` / hata flash; etkinlik silinmez | — | `NOT RUN` | — |
| `EVT-TC-038` | `BR-2.7` | `GET /events/<id>/delete` engellenir ve DB hatasında rollback yapılır | `U-ORG-OK`, `E-DRAFT` | Tarayıcıdan doğrudan `GET /events/<E-DRAFT>/delete` aç | `E-DRAFT` | HTTP `405 Method Not Allowed`, etkinlik veritabanında korunur | — | `NOT RUN` | — |

---

## 3. Standart Hata Raporu Şablonu (Bölüm 8.10)

> Testçi manuel doğrulama sırasında yeni bir hata bulduğunda aşağıdaki şablonu doldurarak Taiga'ya kayıt açar. (Bu belgede sahte/tespit edilmemiş hata kaydı oluşturulmamıştır.)

```markdown
- **Hata ID:** EVT-BUG-XXX
- **Hata Başlığı:** [Kısa ve net özet]
- **Etkilenen Modül:** team-events (`app/events/...` veya şablon adı)
- **Ön Koşullar:** [Kullanıcı rolü, oturum, mevcut salon/etkinlik durumu]
- **Tekrar Oluşturma Adımları:**
  1. ...
  2. ...
- **Beklenen Sonuç:** [İlgili BR-x.y kuralına göre beklenen davranış]
- **Gerçekleşen Sonuç:** [Gözlenen hatalı davranış / HTTP kodu / mesaj]
- **Önem Derecesi:** Kritik / Yüksek / Orta / Düşük
- **Öncelik:** P0 / P1 / P2
- **Ekran Görüntüsü veya Log:** [Ekran görüntüsü / konsol / sunucu logu]
- **İlgili Commit / PR:** [SHA / PR #no]
- **Taiga Hata Bağlantısı:** [Taiga Bug URL / TG-xxx]
```

---

## 4. Gereksinim – Test İzlenebilirlik Matrisi (Bölüm 8.11)

| Gereksinim | Test ID'leri | Test Teknikleri | Otomatik Test Dosyaları | Manuel Test | Otomatik Durum | Açık Bağımlılık |
|---|---|---|---|---|---|---|
| **BR-1.5** (Onaylı organizatör yetkisi) | `EVT-TC-013`, `014`, `015`, `021` | Decision Table, Negative | `test_events_draft_edit.py`, `test_publish_event.py`, `test_event_cancel_route.py`, `test_events_qa_regression.py`, `test_events_lifecycle_and_search.py` | `NOT RUN` (yeni edit) | PASS | — |
| **BR-2.1** (Admin salon oluşturma/düzenleme/silme) | `EVT-TC-001`–`011` | BVA, Equivalence, Negative | `tests/unit/test_events_venue_edit.py`, `tests/integration/test_events_venue_edit.py`, `tests/integration/test_events_venues_ui.py`, `tests/integration/test_venues.py`, `tests/e2e/test_events_lifecycle_and_search.py` | `NOT RUN` | PASS | `venues.is_active` şema önerisi (SM) |
| **BR-2.2** (Etkinlik alanları, ücretsiz/ücretli, taslak düzenleme) | `EVT-TC-012`, `016`, `018` | BVA, Equivalence, State Transition | `tests/unit/test_events_draft_edit.py`, `tests/integration/test_events_draft_edit.py`, `tests/unit/test_event_drafts.py`, `tests/integration/test_events_qa_regression.py` | `NOT RUN` | PASS | Yayınlanmış düzenleme (PO kararı) |
| **BR-2.3** (Salon kapasitesi sınırı — taslak, yayın, salon düzenleme) | `EVT-TC-007`, `018` | BVA, Negative | `tests/unit/test_events_venue_edit.py`, `tests/unit/test_events_draft_edit.py`, `tests/integration/test_publishing_validations.py`, `tests/e2e/test_events.py` | `NOT RUN` | PASS | — |
| **BR-2.4** (Aynı salonda zaman çakışması — kendi ID hariç) | `EVT-TC-019` | BVA, Decision Table | `tests/unit/test_events_draft_edit.py`, `tests/integration/test_events_draft_edit.py`, `tests/integration/test_publish_event.py`, `tests/e2e/test_events_lifecycle_and_search.py` | `NOT RUN` | PASS | — |
| **BR-2.5** (En az 60 dk önceden yayınlama) | `EVT-TC-020` | BVA (59/60/61 dk, sabit saat) | `tests/unit/test_events_publish_lead_time.py`, `tests/e2e/test_events_lifecycle_and_search.py` | `NOT RUN` | PASS | — |
| **BR-2.6** (Türkçe uyumlu arama & filtreleme) | Mevcut regresyon | Equivalence, Regression, E2E | `tests/unit/test_events_search.py`, `tests/integration/test_events_search.py`, `tests/e2e/test_events_lifecycle_and_search.py` | — | PASS | — |
| **BR-2.7** (Etkinlik güvenli silme, iptal, bilet/ödeme koruma) | `EVT-TC-017`, `022`, `023`, `024`, `027`, `033`–`038` | State Transition, Negative, Regression, E2E | `tests/unit/test_event_deletion.py`, `tests/integration/test_event_delete_route.py`, `tests/unit/test_event_cancellation.py`, `tests/integration/test_event_cancel_route.py`, `tests/e2e/test_events_lifecycle_and_search.py` | `NOT RUN` (yeni silme) | PASS | İade `BR-4.5` (`BLOCKED — Tickets/Payments`) |
| **BR-3.3** (1 saat kala satış kapanışı — Events tarafı) | `EVT-TC-025`, `026` | BVA (59/60/61 dk, sabit saat), Integration | `tests/integration/test_events_ticket_purchase_integration.py` | `NOT RUN` | PASS (Events) | Tickets `index()` sunucu yüklemesi |
| **BR-3.1, BR-3.2, BR-3.5, BR-4.5** (Tam satın alma, kontenjan, iade) | `EVT-TC-028`–`032` | Integration, E2E | `tests/integration/test_events_tickets_payments_contract.py` (salt okunur sözleşme) | **`BLOCKED`** | **BLOCKED** | Team Tickets & Team Payments |

---

## 5. BLOCKED Kalan Entegrasyon Testleri Özeti

Aşağıdaki 5 manuel/uçtan uca senaryo Events tarafındaki eksiklikten değil, **Team Tickets ve Team Payments bağımlılıklarından** dolayı `BLOCKED` durumundadır:

1. **`EVT-TC-028` (`BR-3.1` / `BR-3.2`):** `app/tickets/routes.py:12` `index()` fonksiyonu `event_id` okumayıp `event=None` döndürüyor (Discussion #204). *(Not: `docs/business-rules.md` `BR-3.1` 2 bilet yazarken Tickets eğitmen dokümanına dayalı 4 bilet sınırı uygulamaktadır; PO/müşteri netleştirmesi beklenmektedir.)*
2. **`EVT-TC-029` (`BR-3.5`):** Tickets arayüzündeki `#buy-ticket-btn` gerçek `POST /tickets/purchase` rezervasyonunu tetiklemiyor; Payments koltuksuz ödeme akışı açık PR `#214` / Discussion `#205` aşamasında.
3. **`EVT-TC-030` & `EVT-TC-031` (`BR-3.2`, `BR-3.5`, `BR-3.6`):** `app/tickets/services.py` içindeki `get_remaining_capacity()` süresi dolmuş `reserved` kayıtları filtrelemiyor, `'used'` biletleri aktif saymıyor ve Payments `reservations` tablosunu içermiyor (Discussion #204).
4. **`EVT-TC-032` (`BR-4.5`):** Etkinlik iptali sonrası bilet durumlarının güncellenmesi ve otomatik tam iade süreci Tickets/Payments sorumluluğundadır (Discussion #205, açık PR `#138`, `#200`, `#201`, `#202`).

---

## 6. 18 Aralık 2026 Final Kabul Testi — BR-2.1–BR-2.7 Kanıt Testi Tablosu ve Test Özeti

- **Ölçüm Tarihi:** 2026-12-17 | **Python:** `3.15.0` | **Baz `main`:** `3e9be16` | **Dal:** `fix/events-final-br-acceptance-readiness`
- **Ruff (`ruff check .`):** **0 hata (PASS)**
- **Unit + Integration (`tests/unit tests/integration`):** **1320 passed, 8 skipped, 0 failed** *(8 skip: 7 `flet` mobil + 1 eski şema testi)*
- **Playwright E2E (`tests/e2e`):** **60 passed, 0 failed** *(Events E2E: 13/13 PASS)*
- **Events Kod Kapsaması (`--cov=app.events`):** **%88.15** (`__init__.py` %100, `cancellation.py` %89, `migrations.py` %73, `routes.py` %92, `services.py` %87)

| BR | İş Kuralı | Doğrulanan Kanıt Test Dosyaları ve Örnek Fonksiyonlar | Teknik | Events Durumu |
|---|---|---|---|---|
| **BR-2.1** | Salonları yalnızca admin tanımlar/düzenler/siler (ad, adres, kapasite, `UNIQUE`) | `tests/integration/test_events_venues_ui.py::test_admin_create_venue_ui_success_redirects_and_renders_in_list`, `tests/integration/test_events_venue_edit.py::test_admin_can_delete_unlinked_venue_and_blocked_for_linked_venue`, `tests/unit/test_events_venue_edit.py::test_update_venue_name_over_100_chars_rejected`, `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_admin_creates_venue_and_unauthorized_gets_html_error` | BVA, Negative, E2E | **COMPLETED** *(otomatik PASS; final müşteri kabulü bekleniyor)* |
| **BR-2.2** | Etkinlik zorunlu alanları, `0 TL = Ücretsiz`, taslak düzenleme | `tests/unit/test_event_drafts.py::test_approved_organizer_saves_draft_and_reads_it_back`, `tests/unit/test_events_draft_edit.py::test_owner_can_update_own_draft_including_free_price`, `tests/integration/test_events_draft_edit.py::test_owner_can_open_prefilled_edit_form_and_save_changes`, `tests/e2e/test_events.py::test_zero_price_is_shown_as_free` | Equivalence, BVA, State, E2E | **COMPLETED** |
| **BR-2.3** | Etkinlik kapasitesi salon kapasitesini aşamaz (`99`, `100` kabul; `101` ret) | `tests/unit/test_publish_event.py::test_publish_event_success_for_approved_organizer`, `tests/integration/test_publishing_validations.py::test_capacity_over_venue_limit_prevents_publishing`, `tests/e2e/test_events.py::test_e2e_02_capacity_over_hall_limit_shows_error` | BVA (99/100/101), Negative, E2E | **COMPLETED** |
| **BR-2.4** | Aynı salonda zaman çakışması engeli (`12:00==12:00` izinli, 1 dk örtüşme ret, farklı salon izinli) | `tests/integration/test_publish_event.py::test_publish_time_conflict_returns_conflict_409`, `tests/integration/test_publishing_validations.py::test_adjacent_time_slots_can_be_published`, `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_organizer_create_publish_overlap_and_lead_time` | BVA, Decision Table, E2E | **COMPLETED** |
| **BR-2.5** | Etkinlik en az 60 dk önceden yayınlanır (`59 dk` ret, `60/61 dk` kabul, sabit saat) | `tests/unit/test_events_publish_lead_time.py::test_publish_boundary_values`, `tests/unit/test_events_publish_lead_time.py::test_exact_second_before_boundary_is_rejected`, `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_organizer_create_publish_overlap_and_lead_time` | BVA (59/60/61 dk), Fixed Clock, E2E | **COMPLETED** |
| **BR-2.6** | Başlık, kategori, tarih araması, Türkçe `I/ı`-`İ/i` uyumu, boş sonuç ve gizlilik | `tests/unit/test_events_search.py::test_title_contains_search_and_turkish_case_insensitive`, `tests/integration/test_events_search.py::test_guest_search_combines_filters`, `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_search_and_filter_events_with_turkish_characters` | Equivalence, Regression, E2E | **COMPLETED** |
| **BR-2.7** | Biletsiz etkinlik silinebilir; biletli/rezervasyonlu silinemez, yalnızca iptal edilir | **Silme:** `tests/unit/test_event_deletion.py::test_delete_unlinked_draft_event_succeeds_and_keeps_other_records`, `tests/unit/test_event_deletion.py::test_delete_event_with_ticket_record_is_blocked`, `tests/integration/test_event_delete_route.py::test_ticketed_and_reserved_events_cannot_be_deleted_but_can_be_cancelled`, `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_br27_delete_unlinked_event_and_block_ticketed_event` · **İptal:** `tests/unit/test_event_cancellation.py::test_cancel_preserves_paid_ticket`, `tests/integration/test_event_cancel_route.py::test_cancel_success_and_ticket_preserved`, `tests/e2e/test_events_lifecycle_and_search.py::test_e2e_organizer_cancel_published_event_with_confirm_dialog` | State Transition, Negative, Rollback, E2E | **COMPLETED (Events)** *(İade `BR-4.5`: `BLOCKED — Tickets/Payments`)* |

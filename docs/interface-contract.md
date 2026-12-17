# Modüller Arası Arayüz Sözleşmesi (Interface Contract)

Bu belge, modüllerin birbirinden beklediği veri alanlarını, servis arayüzlerini ve hata
durumlarını tanımlar. **Her ekip yalnızca kendi bölümünü düzenler**; başka ekibin bölümü
değişecekse o ekibin onayı PR'da belirtilir.

Kurallar: tablo/sütun adları İngilizce `snake_case`, tablo adları çoğul. Tüm modüller tek
SQLite veritabanını (`get_db()`) kullanır. İş kuralı kodları için `docs/business-rules.md`.

| Bölüm | Sahip | Durum |
|---|---|---|
| 1. Accounts | team-accounts | Bu PR'da yalnızca Events'in kullandığı kısım özetlendi; ekip tamamlayacak |
| 2. Events | team-events | Bu belge (TG-44) |
| 3. Tickets | team-tickets | Ekip dolduracak |
| 4. Payments | team-payments | Güncel `app/payments/` sözleşmesi eklendi (TG-321) |

---

## 1. Accounts

Sahibi team-accounts. Bu bölüm mevcut `app/accounts/services.py`, `routes.py`,
`security.py`, `cli.py` ve Accounts şablonlarının sözleşmesini tanımlar.
Events entegrasyonu `app/events/services.py` ve `routes.py` üzerinden doğrulanmıştır.
Tarihsel ekip doğrulaması için 2.6, madde 1 geçerlidir; aşağıdaki bilgiler mevcut kod
davranışını açıklar.

### 1.1 Roller, oturum ve yetkilendirme — BR-1.1, BR-1.4

Roller `participant`, `organizer` ve `admin` değerleridir. Kayıt servisinin varsayılan
rolü `participant` olur. Başarılı `POST /accounts/login`, önce `session.clear()` çağırır
ve Flask oturumuna şu alanları yazar:

| Anahtar | Tür | Açıklama |
|---|---|---|
| `user_id` | int | `users.id` |
| `user_email` | str | Kayıtlı e-posta |
| `user_role` | str | Kayıtlı rol |
| `user_name` | str | Birleştirilmiş ad/soyad; boşsa e-posta |

`remember_me`, `True`, `"true"`, `"on"`, `"1"` veya `1` ise `session.permanent = True`
yapılır. Accounts kodu sabit bir oturum süresi tanımlamaz. `GET /accounts/logout`
yalnızca onay ekranıdır; `POST /accounts/logout` oturumu temizler ve 200 JSON döndürür.

```python
from app.accounts.security import login_required, role_required
```

| Decorator | Oturumda `user_id` yok | Oturum rolü izinli değil | Başarılı |
|---|---|---|---|
| `@login_required` | 401 `{"error": "Oturum açılmamış."}` | Rol sınırlaması yok | `g.user_id`, `g.user_email`, `g.user_role` doldurulur |
| `@role_required("admin")` | Aynı 401 | 403 `{"error": "Bu işlem için yetkiniz bulunmamaktadır."}` | Aynı `g.*` alanları doldurulur |

`role_required(*allowed_roles)` oturumdaki rolü karşılaştırır; decorator kendi başına
veritabanındaki güncel rolü sorgulamaz. Accounts `/accounts/admin/status`, `/accounts/admin/organizers`,
onaylama ve onay kaldırma route'ları ayrıca `_current_admin_access_error()` kullanır.
Kayıt silinmişse oturum temizlenir ve 401, güncel rol admin değilse 403 döner.
Onaylama/kaldırma servisleri UPDATE koşulunda da güncel admin rolünü denetler.
Arayüzde bağlantı veya buton gizlemek sunucu yetkilendirmesinin yerine geçmez.

Admin onaylama/kaldırma formları `organizer_approval_csrf_token()` ile üretilen,
oturumda `organizer_approval_csrf` anahtarında tutulan tokenı `csrf_token` form alanında
gönderir. `valid_organizer_approval_csrf(token)` sabit zamanlı karşılaştırma yapar.
Eksik, yanlış veya başka oturuma ait token 403 ile reddedilir. Bu mekanizma yalnızca
bu iki admin POST işleminde kullanılır; bütün Accounts formlarına uygulanmış değildir.

Girişte eksik alan 400'dür. Hatalı kimlik bilgisinde ilk dört deneme 401 ve
`remaining_attempts` döndürür; beşinci başarısız deneme 15 dakikalık kilitleme başlatır
ve 429 döndürür. Kilitliyken 429 yanıtında `remaining_seconds` bulunur. Başarılı giriş
sayacı sıfırlar. Sayaçlar normalize edilmiş e-postaya göre süreç belleğinde tutulur;
kalıcı veya süreçler arasında ortak bir kilit deposu yoktur.

### 1.2 Servis arayüzleri — BR-1.2, BR-1.3, BR-1.5, BR-1.7

Servisler `app.accounts.services` içindedir. `get_db()` kullanan çağrılar Flask uygulama
bağlamı gerektirir. Aşağıdaki imzalarda tür anotasyonları yerine parametreler ve gerçek
varsayılan değerler gösterilmiştir.

```python
register_user(email, password, role="participant", first_name="", last_name="",
              terms_accepted=True, is_student=False, student_number=None)
```

`register_user()` e-postayı kırpıp küçük harfe çevirir; biçimini ve tekilliğini denetler.
Parola 8–20 karakter ve en az bir harf ve bir rakam içermelidir (`isalpha()` / `isdigit()`).
`hash_password(password)` scrypt kullanır; `verify_password(password, password_hash)`
özeti doğrulayan boolean döndürür. Yeni kullanıcı kaydı commit edilir; dönüş alanları
`id`, `first_name`, `last_name`, `email`, `role`, `is_student`, `student_number` olur.
Doğrulama hatası `ValueError`, mükerrer e-posta bunun alt sınıfı `DuplicateEmailError`
üretir. İç servis admin rolünü kabul eder; herkese açık HTTP kaydı bunu 403 ile engeller.
Kayıt isteğinden `organizer_approved` alınmaz; yeni hesapların onayı şemadaki 0 değeridir.

HTTP kaydında ad/soyad gönderilmezse boş metin kabul edilir; gönderilen boş değerler
400'dür. `terms_accepted` açıkça reddedilirse 400 olur; alan gönderilmezse mevcut route
`True` varsayar. Bu, açık bir sözleşme onayının her istekte zorunlu tutulduğu anlamına
gelmez. Servis de açık `False`/`0` değerini reddeder.

| Servis imzası | Dönüş ve hata davranışı | İşlem sorumluluğu |
|---|---|---|
| `authenticate_user(email, password)` | Kayıt servisindeki aynı yedi alanı döndürür; eksik girdi veya yanlış kimlik bilgisi `ValueError` üretir. Başarısız kimlik doğrulamada mesaj `Geçersiz e-posta veya şifre.` olur | Oturum kurmaz; login route'u oturum kurar. Açık `commit()` çağrısı yok |
| `get_user_by_id(user_id, *, include_organizer_approval=False)` | Kullanıcı sözlüğü veya bulunamadığında `None`; varsayılan alan kümesi 1.3'teki on alandır. Seçenek `True` ise ayrıca `organizer_approved == 1` karşılaştırmasının boolean sonucu eklenir | Açık `commit()` çağrısı yok; uyumluluk geçişi çalışabilir |
| `is_approved_organizer(user_id, db=None)` | Boolean; ayrıntılar 1.6'da | Salt okunur, commit/rollback yapmaz |
| `list_pending_organizers()` | Rolü organizer, onayı 0 olanların `id`, `first_name`, `last_name`, `email` alanları; `id` sıralı liste, sonuç yoksa `[]` | Commit çağırmaz |
| `list_approved_organizers()` | Aynı alanlar; yalnızca onayı 1 olan organizer hesaplar | Commit çağırmaz |
| `approve_organizer(user_id, admin_id)` | Organizer onayını 0 → 1 yapar; bir satır değiştiyse `True`, değişmediyse `False`. Geçersiz/güncel rolü admin olmayan aktörde `PermissionError`; geçersiz, bulunamayan veya organizer olmayan hedefte `LookupError` | Commit/rollback yapmaz; admin route'u tamamlar |
| `revoke_organizer(user_id, admin_id)` | Aynı aktör/hedef denetimleriyle yalnızca 1 → 0 yapar. Değişen satır varsa `True`; zaten onaysız hedefte `False` | Commit/rollback yapmaz; admin route'u tamamlar |
| `update_user_profile(user_id, first_name, last_name)` | Güncel kullanıcı sözlüğü; boş ad/soyad, geçersiz kimlik veya bulunamayan kullanıcıda `ValueError` | Ad/soyadı günceller ve commit eder; rol/e-posta değiştirmez |

Onaylama/kaldırma servislerinde kimlikler boolean olmayan, `0 < id < 2**63` koşulunu
sağlayan tamsayılar olmalıdır. Bu servislerde yalnızca hedef kullanıcının
`organizer_approved` alanı değiştirilir; diğer kullanıcı alanları ve etkinlikler yazılmaz.
Veritabanı hataları servis çağıranına iletilir; admin route'ları 1.5'teki rollback ve
HTTP eşlemesini uygular.

`is_email_registered(email)` kırpılmış e-postayı büyük/küçük harf duyarsız denetler.
`validate_email_format(email)` ve `validate_password_strength(password)` doğrulamada
başarılıysa `None` döndürür, başarısızsa `ValueError` fırlatır.
`ensure_user_columns(db)` eksik kullanıcı sütunlarını bağımsız kontrol edip ekleyen
uyumluluk yardımcısıdır; hata halinde kendi SAVEPOINT'ini geri alır ve hatayı iletir.
Mevcut kayıtları/onay değerlerini ve çağıranın açık işlemini korur. Bu yardımcı
`get_user_by_id()`, `authenticate_user()` ve `is_email_registered()` içinde de
çağrılabildiğinden bu üç çağrı, salt okunur bağlantı garantisi sunmaz.

Parola ve kullanıcı tercihleri için mevcut servisler:

| Servis imzası | Dönüş ve hata davranışı | Kalıcı yazma |
|---|---|---|
| `change_password(user_id, current_password, new_password)` | Başarıda `True`; eksik/geçersiz girdi, bulunamayan kullanıcı, yanlış mevcut parola veya yeni parola kuralında `ValueError` | Yeni scrypt özetiyle günceller ve commit eder |
| `create_password_reset_token(email)` | Bilinen e-postada ham token; boş/bulunamayan e-postada `None` | Tokenın SHA-256 özeti ve 15 dakikalık süreyi kaydeder, commit eder |
| `reset_password_with_token(raw_token, new_password)` | Başarıda `True`; bulunamayan, kullanılmış, süresi dolmuş token veya geçersiz yeni parolada `ValueError` | Parolayı scrypt ile değiştirir, tokenı kullanılmış işaretler ve commit eder |
| `update_notification_preferences(user_id, notify_email)` | Geçersiz kimlikte `ValueError`, aksi halde `True`; güncellenen satır sayısını denetlemez | `notify_email` alanını günceller ve commit eder |
| `update_avatar_url(user_id, avatar_url)` | Geçersiz kimlikte `ValueError`, aksi halde `True`; satır sayısını denetlemez | Kırpılmış URL'yi veya boş girdide `NULL` değerini yazar, commit eder |

Tercih/avatar servisinin `True` dönüşü, kullanıcı kaydının bulunduğu garantisi değildir.
`update_avatar_url()` için Accounts route'larında bir HTTP endpoint'i yoktur.
Yukarıdaki doğrudan commit eden servislerde genel bir veritabanı hatasını otomatik
rollback'e çeviren ortak hata bloğu yoktur; SQL hataları çağırana iletilir.

### 1.3 `GET /accounts/me` JSON sözleşmesi

Başarı 200'dür ve JSON gövdesi üst düzeyde `user` nesnesi içerir. Kullanıcı veritabanından okunur.
Oturum yoksa 401; kullanıcı kaydı bulunamazsa oturum temizlenir ve
401 `{"error": "Kullanıcı bulunamadı."}` döner.

| `user` alanı | JSON türü | Anlamı |
|---|---|---|
| `id` | number (tamsayı) | Kullanıcı kimliği |
| `first_name` | string | Ad; boş olabilir |
| `last_name` | string | Soyad; boş olabilir |
| `email` | string | Kayıtlı e-posta |
| `role` | string | `participant`, `organizer` veya `admin` |
| `is_student` | boolean | Öğrenci kayıt beyanı |
| `student_number` | string veya null | Kayıt sırasında verilen öğrenci numarası |
| `notify_email` | boolean | E-posta bildirim tercihi |
| `avatar_url` | string veya null | Kayıtlı avatar URL'si |
| `created_at` | string | Kayıt zamanının metin gösterimi |

Bu endpoint yalnızca bu on alanı döndürür; `password_hash` ve `organizer_approved`
yanıtta bulunmaz. Kayıt/giriş yanıtındaki `user`, 1.2'deki yedi alanı içerir; bütün
Accounts yanıtlarının aynı kullanıcı alan kümesine sahip olduğu varsayılmamalıdır.
Profil/dashboard HTML'i onay alanını `get_user_by_id(..., include_organizer_approval=True)`
ile ayrıca ister; bu seçenek `/accounts/me` JSON'unu genişletmez.

### 1.4 Güvenli admin oluşturma CLI'sı — BR-1.1–BR-1.3

```text
flask --app app create-admin
flask --app app create-admin --email admin@example.com
```

`--email` isteğe bağlıdır; verilmezse e-posta terminalden sorulur. Parola terminalde
gizlenir ve tekrar girilmesi istenir; parola için bir CLI seçeneği yoktur. Komut,
`register_user(..., role="admin")` ile mevcut e-posta tekilliği ve 8–20 karakter,
en az bir harf ve bir rakam kurallarını kullanır. Parola scrypt ile saklanır; sabit yönetici
hesabı/parolası oluşturulmaz. Başarı çıkış kodu 0; yakalanan servis `ValueError` hatası
anlaşılır `click.ClickException` mesajıyla başarısız çıkış üretir.

Komut uygulama fabrikasında kaydedilir; şemayı otomatik başlatmaz ve veritabanını
sıfırlamaz. Önceden başlatılmış uygulama veritabanı gerekir. Herkese açık
`POST /accounts/register`, `role="admin"` girişimini 403 ile reddeder.

### 1.5 HTTP route'ları ve durum kodları

POST veri alanları JSON veya formdan okunur; admin onaylama/kaldırma CSRF tokenını
özellikle formdan alır. Accounts'ın yakaladığı hata yanıtları genellikle
`{"error": "<mesaj>"}` biçimindedir; framework'ün 404/405 yanıtları için aynı JSON
biçimi garanti edilmez.

Login alanları `email`, `password`, isteğe bağlı `remember_me`; profil düzenleme alanları
`first_name`, `last_name`; parola değiştirme alanları `current_password`, `new_password`
olur. Forgot-password `email`, reset-password `new_password` alır. Preferences
`notify_email` değerini `True`, `"true"`, `"on"`, `"1"`, `1` için açık olarak değerlendirir;
alan gönderilmezse `True` varsayar.

| Route / yöntem | Başarı | Hata / koşul |
|---|---|---|
| `GET /accounts/` | 200; `Accept` seçimine göre HTML veya modül JSON'u, varsayılan JSON | Kimlik doğrulama gerekmez |
| `GET /accounts/register`, `/accounts/login`, `/accounts/logout`, `/accounts/forgot-password`, `/accounts/reset-password/<token>` | 200 HTML | Reset tokenı GET sırasında doğrulanmaz; logout GET oturumu kapatmaz |
| `POST /accounts/register` | 201 JSON (`message`, `user`) | Geçersiz/eksik girdi 400; admin rolü 403; mükerrer e-posta 409 |
| `POST /accounts/login` | 200 JSON (`message`, `user`) ve oturum | Eksik girdi 400; yanlış kimlik 401; kilitli/beşinci başarısız deneme 429 |
| `POST /accounts/logout` | 200 `{"message": "Oturum başarıyla kapatıldı."}` | Oturum şartı yok; mevcut oturum temizlenir |
| `GET /accounts/me` | 200, 1.3 biçimi | Oturum veya kullanıcı yoksa 401 |
| `GET /accounts/dashboard`, `/accounts/profile`, `/accounts/settings` | 200; HTML veya JSON (`Accept` seçimi, varsayılan HTML) | Oturum veya kullanıcı yoksa 401 |
| `POST /accounts/profile/edit` | 200 JSON (`message`, `user`) | Oturum yoksa 401; ad/soyad veya servis doğrulama hatası 400 |
| `GET /accounts/change-password` | 200 HTML | Oturum yoksa 401 |
| `POST /accounts/change-password` | 200 başarı mesajı | Oturum yoksa 401; eksik alan, yanlış mevcut parola veya yeni parola kuralı 400 |
| `POST /accounts/forgot-password` | 200 demo mesajı; bilinen hesapta ayrıca `reset_token` ve `reset_url` | Eksik/boş e-posta 400; bulunamayan hesap da 200 |
| `POST /accounts/reset-password/<token>` | 200 başarı mesajı | Eksik/geçersiz parola veya geçersiz/kullanılmış/süresi dolmuş token 400 |
| `POST /accounts/preferences` | 200 başarı mesajı | Oturum yoksa 401; servis `ValueError` hatası 400 |
| `GET /accounts/admin/status`, `/accounts/admin/organizers` | 200; sırasıyla JSON ve HTML | Oturum/kayıt yoksa 401; oturum veya güncel kayıt rolü admin değilse 403 |
| `POST /accounts/admin/organizers/<int:user_id>/approve`, `/accounts/admin/organizers/<int:user_id>/revoke` | Değişiklik veya güvenli tekrarda 303 → `/accounts/admin/organizers`, flash mesajı | Oturum/kayıt yoksa 401; admin yetkisi veya CSRF hatası 403; geçersiz/bulunamayan/organizer olmayan hedef 404; yakalanan SQLite hatası 503 |
| Aynı onaylama/kaldırma adreslerine GET | İşlem yapılmaz | 405 |
| `GET /accounts/guest`, `/accounts/terms`, `/accounts/privacy`, `/accounts/kvkk` | 200; guest HTML/JSON, diğerleri HTML | Kimlik doğrulama gerekmez |

Admin POST route'ları servis `PermissionError`, `LookupError` veya SQLite hatasında
rollback yapar; başarıda commit eder. Zaten hedef durumda olan organizatöre tekrar
istek durum değişikliği yaratmaz ve yine 303 döner.

Giriş/kayıt POST'larının sunucu yanıtı 200/201 JSON'dur. Login şablonundaki JavaScript
başarıda dashboard'a, register şablonundaki JavaScript login sayfasına gider; bunlar
sunucunun HTTP 302/303 yanıtı değildir. Admin işlemlerindeki 303 ve 1.6'daki Events
302 yanıtı ise gerçek HTTP yönlendirmeleridir.

Parola sıfırlama route'u e-posta gönderildiğini söyleyen mesajın yanında
`simulated_notice` döndürür; mevcut uygulamada gerçek e-posta servisi yoktur.
Bilinen hesapta demo tokenı/URL'si JSON'da sunulur; gerçek teslimat garantisi verilmez.

### 1.6 Accounts / Events onay sözleşmesi — BR-1.5

`is_approved_organizer(user_id, db=None)` yalnızca kayıtlı rol `organizer` ve
`organizer_approved == 1` ise `True` döndürür. Boolean, tamsayı olmayan, pozitif
64 bit SQLite kimlik aralığı dışındaki veya bulunamayan kimlikte; farklı rolde,
onaysız hesapta ya da onay sütunu olmayan eski şemada `False` döner.
Verilen `get_db()` ile uyumlu SQLite bağlantısını kullanır; bağlantı yoksa `get_db()`
çağırır. Salt okunurdur; commit, rollback veya şema geçişi yapmaz. Veritabanı hataları
gizlenmez ve çağırana iletilir.

Events'in `is_approved_organizer(user_id, db=None)` adaptörü normal akışta bu Accounts
servisine delege eder. Taslak oluşturma/yayımlama aynı veritabanı bağlantısını verir
ve işlem sırasında güncel onayı sorgular. Adaptörde Accounts fonksiyonu bulunamazsa
`users` tablosundan rol/onay okuyan eski uyumluluk yolu da vardır; Events'in hiçbir
koşulda `users` tablosuna erişmediği iddia edilmez.

Yeni organizatörlerin onayı `BOOLEAN NOT NULL DEFAULT 0` ile başlar; geçiş mevcut
onay değerlerini korur. Admin onaylaması 0 → 1, kaldırması 1 → 0 yapar. Yeni
`rejected` alanı veya ayrı bir reddedilme durumu yoktur.

Events route'larında oturum yoksa 401, oturum rolü organizer değilse 403 döner.
Oturum rolü organizer olup onayı bulunmayan/kaldırılan hesap için:

- `GET/POST /events/create`: 403; taslak kaydı oluşturulmaz.
- `POST /events/<id>/publish`, JSON yanıtı istendiğinde: 403 ve yetki hata mesajı.
- Aynı yayımlama isteği HTML formundan geldiğinde: PO'nun kabul ettiği mevcut davranış
  302 → `/events/` ve error flash mesajıdır; taslak yayımlanmaz. Mesaj:
  `Etkinliği yayınlamak için yönetici onaylı etkinlik sahibi organizatör olmalısınız.`

Onay kaldırma mevcut yayımlanmış etkinlikleri silmez, geri çekmez veya güncellemez.
Organizatörün yeniden onaylanması onay denetimini tekrar geçmesini sağlar; Events'in
sahiplik ve diğer yayınlama kuralları ayrıca uygulanır.

### 1.7 Profil, öğrenci beyanı ve navigasyon — BR-1.6–BR-1.9

Profil/dashboard ve `/accounts/me`, oturumdaki kullanıcı kimliğinin güncel kaydını
okur. Profil düzenleme yalnızca ad ve soyadı günceller; e-posta, rol, öğrenci beyanı,
öğrenci numarası ve organizatör onayı bu route ile değiştirilemez. Profil/dashboard
HTML'i yalnızca güncel kayıt rolü organizer ise `Onaylandı` / `Onay Bekliyor`
göstergesini sunar. Onay değişikliği aynı oturumun sonraki sayfa isteğine yansır.

`is_student` ve isteğe bağlı `student_number` kayıt sırasında alınır. Öğrenci numarası
için belge/kurum doğrulaması veya öğrenci olunca numara zorunluluğu yoktur; profilde
`Kayıt beyanı` olarak gösterilir. Accounts içinde doğrulanmış öğrenci indirimi hakkı,
indirim oranı, uygunluk sonucu veya indirim hesaplayan bir servis bulunmaz. Bu alanlar
BR-1.6/BR-1.9 için sunulan mevcut beyan verisidir; tek başına doğrulanmış indirim hakkı
olarak yorumlanmamalıdır.

Mevcut geri dönüş/iptal bağlantıları `url_for` ile belirli hedeflere gider:

| Form / ekran | Hedef |
|---|---|
| Login, register | Accounts ana sayfası |
| Forgot-password, reset-password | Login |
| Change-password | Dashboard |
| Settings içindeki parola/bildirim iptali | Accounts ana sayfası |

Bu bağlantılar tarayıcı geçmişinden genel bir önceki sayfa seçmez. Accounts ana sayfası
misafire giriş/kayıt/şifre sıfırlama, oturumlu kullanıcıya profil/ayarlar/parola değiştirme
bağlantılarını sunar; admin için organizatör onayları bağlantısı da vardır.

---

## 2. Events

### 2.1 Salon verisi (`venues`) — BR-2.1

Tablo: `venues` (`app/core/schema.sql`, TG-40). Sahibi team-events.

| Alan | Tür | Kısıt | Açıklama |
|---|---|---|---|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT | Salon kimliği |
| `name` | TEXT | NOT NULL, UNIQUE | Salon adı (benzersiz; en fazla 100 karakter, serviste kontrol edilir) |
| `address` | TEXT | NOT NULL | Salon adresi |
| `capacity` | INTEGER | NOT NULL, `> 0` | Salon kapasitesi |

Salon JSON gösterimi (servis/uç nokta yanıtlarında kullanılan biçim):

```json
{"id": 1, "name": "Salon A", "address": "Beyazıt, İstanbul", "capacity": 100}
```

### 2.2 Salon oluşturma — `POST /events/venues` (TG-41)

Yetki: yalnızca `admin` (`@role_required("admin")`).

İstek (JSON veya form): `name`, `address`, `capacity`.

Servis: `app.events.services.create_venue(db, name, address, capacity)`
dönüş: `(ok: bool, venue: dict | None, errors: list[str])`.

| Durum | HTTP | Yanıt gövdesi |
|---|---|---|
| Başarılı | 201 | Salon nesnesi (`id`, `name`, `address`, `capacity`) |
| Alan eksik / kapasite geçersiz (`< 1`, sayı değil) / ad çok uzun | 400 | `{"error": "<ilk hata>", "errors": [...]}` |
| Aynı isimde salon var | 409 | `{"error": "Bu isimde bir salon zaten mevcut.", "errors": [...]}` |
| Oturum yok | 401 | Accounts decorator yanıtı (bkz. 1) |
| Rol `admin` değil (`organizer`, `participant`) | 403 | Accounts decorator yanıtı (bkz. 1) |

Hata durumlarında veritabanına kayıt yazılmaz.

### 2.3 Salon listeleme — TAMAMLANDI (PB-02)

Salon listeleme Events modülünde uygulanmıştır.

- **HTTP endpoint:** `GET /events/venues` (sondaki `/` ile de erişilebilir).
- **Servis:** `app.events.services.get_all_venues()`; Flask uygulama bağlamında `get_db()` kullanır, `venues` tablosundan `id`, `name`, `address`, `capacity` alanlarını `ORDER BY name` ile getirir.
- **Arayüz:** `app/templates/events/venues.html`; tüm salonları listeler. Salon ekleme butonu yalnızca oturum rolü `admin` olan ve veritabanında da `admin` olarak kayıtlı kullanıcıya gösterilir.
- **Salon oluşturma API'si:** `POST /events/venues` (yalnızca `admin`); JSON veya form verisi alır, başarılıysa HTTP 201 döndürür.
- **Salon oluşturma arayüzü:** `GET/POST /events/venues/create` (yalnızca `admin`); başarılı form kaydından sonra salon listesine yönlendirir.

`get_all_venues()` bir salon listesi döndürür; önceki taslakta geçen `list_venues(db)` ve `get_venue(db, venue_id)` isimli servisler mevcut uygulamanın sunulan sözleşmesi değildir. Diğer modüller için yeni servis arayüzleri gerektiğinde ayrıca tanımlanır.

### 2.4 Etkinlik verisi (`events`) — BR-2.2, BR-2.3, BR-2.7

> **Durum:** `events` tablosu `app/core/schema.sql` içinde tanımlıdır (TG-117, PR #147).
> `status` kısıtı `draft`, `published` ve `cancelled` değerlerini destekler; mevcut veritabanları
> `app.events.migrations.migrate_events_cancelled_status` ile güvenli biçimde yükseltilir.

| Alan | Tür | Kısıt | Durum | Açıklama |
|---|---|---|---|---|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT | Kesinleşti | Etkinlik kimliği |
| `title` | TEXT | NOT NULL | Kesinleşti | Başlık |
| `category` | TEXT | NOT NULL | Kesinleşti | Kategori |
| `venue_id` | INTEGER | NOT NULL, FOREIGN KEY → `venues(id)` | Kesinleşti | Salon (BR-2.2) |
| `start_time` | TEXT | NOT NULL | Kesinleşti | Başlangıç, ISO 8601 (`2026-12-01T10:00`, `UTC+03:00` yerel saat) |
| `end_time` | TEXT | NOT NULL | Kesinleşti | Bitiş, ISO 8601 |
| `capacity` | INTEGER | NOT NULL, `> 0` | Kesinleşti | Etkinlik kapasitesi; salon kapasitesini aşamaz (BR-2.3) |
| `price` | REAL | NOT NULL, `>= 0` | Kesinleşti | Bilet fiyatı; `0` = ücretsiz (BR-4.6) |
| `status` | TEXT | NOT NULL, DEFAULT `'draft'` | Kesinleşti | `draft` (taslak), `published` (yayında), `cancelled` (iptal, BR-2.7/BR-4.5) |
| `organizer_id` | INTEGER | NOT NULL, FOREIGN KEY → `users(id)` | Kesinleşti | Etkinliği oluşturan organizatör; değer `session["user_id"]` (`g.user_id`) |

Doğrulama kuralları: zorunlu alanlar, `capacity >= 1`, `capacity <= venues.capacity`
(BR-2.3), `price >= 0`, `end_time > start_time`.

- Yeni kayıt varsayılan olarak `draft` olur; yalnızca `published` etkinlikler anonim/katılımcı
  listelerinde görünür ve Tickets'te satışa açılır. Tickets/Payments `draft` ve `cancelled`
  etkinlikler için bilet satmamalıdır.
- Etkinliği yalnızca yönetici onaylı (`organizer_approved = 1`) `organizer` rolü oluşturur,
  düzenler, yayınlar ve iptal eder; `organizer_id` istek gövdesinden değil oturumdan alınır.
  `admin` rolü denetim amaçlı tüm etkinlikleri görür ancak organizatör yerine işlem yapmaz.

### 2.5 Events'in diğer modüllere sağladığı veriler

| Tüketen | Gereken | Events'in sağladığı |
|---|---|---|
| Tickets | Etkinliğin kapasitesi, başlangıç zamanı (satış kapanışı, BR-3.3/3.7) | `events.id`, `events.capacity`, `events.start_time` |
| Tickets | Etkinliğin satışa açık olup olmadığı | `events.status` (published kontrolü, bkz. 2.4) |
| Payments | Etkinlik fiyatı, başlangıç zamanı (erken kayıt/iade, BR-4.1/4.4), ücretsiz mi | `events.price`, `events.start_time` |
| Payments / raporlar | Etkinliği oluşturan organizatör (BR-4.7) | `events.organizer_id` ( bkz. 2.4) |

`tickets.event_id` → `events.id` ilişkisidir. Tickets/Payments `events` tablosuna
**yalnızca okuma** yapar; yazma yalnızca Events servislerindendir.

### 2.6 Açık kararlar ve ekip doğrulama durumu

Aşağıdaki tablo, hangi sözleşme maddesinin hangi ekiple doğrulanması gerektiğini ve
durumunu gösterir. **Onaylanmayan maddeler açık karar olarak kalır;** onay alındıkça
ilgili ekip durumu günceller. Durum sütunundaki "Koddan teyit" ifadesi, ilgili ekibin
kodunun incelenmesiyle bulunan bilgiyi belirtir; ekibin yazılı onayı anlamına **gelmez**.
"Onaylandı" ise ilgili ekibin yazılı onay verdiği maddeleri gösterir.

| # | Madde | Ekip | Durum |
|---|---|---|---|
| 1 | Oturum anahtarları (`user_id`, `user_email`, `user_role`), kullanıcı rolleri, `@role_required("admin")` ve 401/403 davranışı | Accounts | **Onaylandı** — Accounts ekibi Discussion #15'te doğruladı (`app/accounts/security.py`). |
| 2 | `events.organizer_id` → `users.id` ilişkisi ve `is_approved_organizer` sözleşmesi (`BR-1.5`) | Accounts | **Onaylandı** — `TG-178` / PR #146 ile uygulandı. |
| 3 | `events` tablosu (`draft`, `published`, `cancelled`) ve `tickets.event_id` → `events.id` INTEGER ilişkisi | Events / Tickets | **Kesinleşti** — `app/core/schema.sql` ve `TG-307` ile doğrulandı. |
| 4 | Salon adı `UNIQUE` kısıtı ve salon listeleme/oluşturma (`BR-2.1`) | Events / SM | **Onaylandı** — `TG-305` (PR #159). |
| 5 | Salon devre dışı bırakma (`venues.is_active` şema önerisi) | Scrum Masters | **Açık karar** — `app/core/schema.sql` değişikliği için SM onayı bekleniyor; sahte buton eklenmedi (bkz. ADR 0004). |
| 6 | Biletsiz ve rezervasyonsuz etkinliğin güvenli fiziksel silinmesi (`BR-2.7`) | Events / SM | **Uygulandı** — `POST /events/<id>/delete` ve `services.delete_event` eklendi; biletli/rezervasyonlu/ödemeli ve `cancelled` etkinlikler `409` ile korunur (bkz. 2.16 ve ADR 0004). |
| 7 | Yayınlanmış etkinlikte kritik alanların (`venue_id`, saat, fiyat, kapasite) düzenlenmesi | PO | **Açık karar** — Bilet/ödeme etkisi nedeniyle PO kararı olmadan kapalıdır (bkz. ADR 0004). |
| 8 | Kalan kontenjanın `tickets` (süresi dolmuş `reserved` + `used` biletler dahil) ve `reservations` arasında tek yetkili kaynaktan hesaplanması | Tickets / Payments | **Açık karar** — Mevcut `get_remaining_capacity` doğrulanmadığı için Events detayında kesin kalan kontenjan gösterilmez; yalnızca toplam `events.capacity` gösterilir (bkz. ADR 0004). |
| 9 | Tickets `index()` sunucu yüklemesi, koltuksuz gerçek rezervasyon, `BR-3.1` (2 bilet) ve etkinlik iptali sonrası otomatik iade (`BR-4.5`) | Tickets / Payments | **Açık karar** — Events `/tickets/?event_id=<id>` ve `get_event_booking_summary` sağlar; satın alma/iade akışı Tickets/Payments sorumluluğundadır. |

### 2.7 Ortak hata yanıtı biçimi (Events uçları)

JSON hata yanıtları `{"error": "<mesaj>"}` biçimindedir (Accounts ile uyumlu); birden
fazla doğrulama hatası varsa ek olarak `"errors": ["..."]` listesi döner.

---

### 2.8 Taslak etkinlik oluşturma — `GET/POST /events/create` ve `GET /events/<id>` (TG-118, TG-119, TG-121)

Sahibi team-events. Form: `app/templates/events/create.html` (TG-119). Servis:
`app.events.services` (TG-118). PB-08; BR-1.5, BR-2.2, BR-2.3.

**Yetki (BR-1.5):** `@role_required("organizer")` oturum rolünü denetler (yoksa 401, rol uymuyorsa
403). Ardından `services.is_approved_organizer(g.user_id, db)` çağrılır; onaylı değilse 403
`{"error": "Etkinlik oluşturmak için yönetici onaylı organizatör olmalısınız."}`.
`admin` ve `participant` etkinlik oluşturamaz. `organizer_id` formdan değil oturumdan
(`g.user_id`) alınır; formdaki `organizer_id` alanı yok sayılır.

**Accounts onay sözleşmesi (TG-178 / BR-1.5):**

`app.accounts.services.is_approved_organizer(user_id, db=None) -> bool`,
veritabanındaki rol `organizer` ve `users.organizer_approved = 1` ise `True` döner.
Geçersiz/bulunamayan kimlik, farklı rol, onaysız hesap veya onay sütunu olmayan eski
şema için `False` döner. Veritabanı hataları çağırana iletilir. Events mevcut adaptörü
üzerinden bu servise delege eder; oluşturma ve yayınlama kontrollerinde aynı bağlantıyı verir.

Servis salt okunurdur. Verilen bağlantıyı kullanır, aksi durumda `get_db()` çağırır;
çağıranın işlemini commit etmez. Yeni hesaplar ve sütunu yeni eklenen mevcut hesaplar
`BOOLEAN NOT NULL DEFAULT 0` ile onaysız başlar. Kayıt isteğindeki onay alanı kabul edilmez.
Mevcut onay değerleri geçişte korunur. `init-db` veya Accounts uyumluluk geçişi eksik
sütunları kayıtları koruyarak ekler. Geçiş hataları çağırana iletilir.

**Form alanları (`POST /events/create`, `application/x-www-form-urlencoded`):**

| Alan | Tür | Açıklama |
|---|---|---|
| `title` | str | Başlık (zorunlu) |
| `category` | str | Kategori (zorunlu) |
| `venue_id` | int (metin) | `venues.id`; formdaki salon listesi `venues` tablosundan gelir |
| `start_time`, `end_time` | ISO 8601 (`2026-12-01T10:00`) | `end_time > start_time` olmalı |
| `capacity` | int | `>= 1` ve seçilen salonun `venues.capacity` değerini aşamaz (BR-2.3) |
| `price` | sayı | `>= 0`; `0` = ücretsiz |

**Servis:** `create_draft_event(db, organizer_id, title, category, venue, start_time, end_time,
capacity, price, *, venue_id=None)` → `(ok, event | None, errors)`. `venue_id` verilirse salon
`venues.id` ile, verilmezse `venue` (salon adı) ile bulunur. Kayıt her zaman `status='draft'`
olur; onaysız kullanıcıda `EventPermissionError` fırlatılır; veritabanı hatasında `rollback`
yapılır.

| Durum | Sonuç |
|---|---|
| Başarılı | Kayıt `draft` olarak yazılır; 302 → `/events/`, flash (success): `Taslak etkinlik kaydedildi. (Etkinlik No: <id>)` |
| Doğrulama hatası (eksik alan, sayısal olmayan değer, tarih, kapasite, bilinmeyen salon) | Kayıt yazılmaz; 302 → `/events/create`, her hata için flash (error) |
| Oturum yok | 401 `{"error": "Oturum açılmamış."}` |
| Rol `organizer` değil veya onaylı değil | 403 `{"error": "..."}` ve kayıt yazılmaz |

**`GET /events/<id>` — Etkinlik detayı (TG-190 / TG-193):**

Bu uç noktada `@login_required` bulunmaz. `app.events.services.get_event_detail(db, event_id, user_id, user_role)` servisindeki görünürlük kuralları uygulanır:

- `published` etkinlikler anonim kullanıcılar dahil herkese açıktır.
- `draft` ve `cancelled` etkinlikleri yalnızca sahibi olan organizatör veya `admin` görebilir.
- Yetkisiz erişimde etkinliğin varlığı açıklanmaz; HTTP 404 döndürülür.
- Etkinlik bulunamadığında HTTP 404 döndürülür.

Yanıt türü isteğin `Accept` başlığına göre belirlenir: HTML tercih edilirse etkinlik detay veya 404 şablonu, JSON tercih edilirse etkinlik nesnesi veya `{"error": "Etkinlik bulunamadı."}` yanıtı döndürülür. `Accept` başlığı belirtilmediğinde mevcut uygulama JSON yanıtını tercih eder.

### 2.9 Etkinlik yayınlama — `POST /events/<id>/publish` (BR-1.5, BR-2.3, BR-2.4, BR-2.5)

- **Servis:** `app.events.services.publish_event(db, event_id, organizer_id)` → `(ok, event | None, errors)`.
- **Yetki:** Yalnızca yönetici onaylı etkinlik sahibi organizatör (aksi durumda `EventPermissionError` → JSON `403` / HTML `302` + flash).
- **İş kuralları:** Yalnızca `draft` etkinlik yayınlanabilir (`409`); kapasite `1..venues.capacity` aralığında olmalıdır (`400`); başlangıç zamanına en az **60 dakika** kalmalıdır (`BR-2.5`, `UTC+03:00`, `400`); aynı salonda çakışan yayınlanmış etkinlik olmamalıdır (`BR-2.4`, `409`).

### 2.10 Etkinlik iptali ve aktif kayıt özeti — `POST /events/<id>/cancel` (BR-2.7)

- **Servisler:** `app.events.cancellation.cancel_event(db, event_id, organizer_id)` ve salt okunur `app.events.services.get_event_booking_summary(db, event_id)`.
- **Yetki ve kurallar:** Yalnızca yönetici onaylı etkinlik sahibi organizatör, yalnızca `published` etkinliği `cancelled` yapabilir (`draft` veya tekrar iptalde `409`; eski şemada `503`).
- **Sınır:** Events `tickets`, `reservations` ve `payments` tablolarını **silmez ve değiştirmez**; bilet durum güncelleme ve tam iade (`BR-4.5`) Tickets/Payments sorumluluğundadır.

### 2.11 Etkinlik arama ve filtreleme — `GET /events/?q=&category=&date=` (BR-2.6)

- **Servis:** `app.events.services.search_events(db, *, q="", category="", date="", user_id=None, user_role=None)`.
- Türkçe büyük/küçük harf (`I/ı`, `İ/i`) uyumlu başlık ve kategori araması, `YYYY-MM-DD` tarih filtresi ve rol bazlı görünürlük uygular.

### 2.12 Salon düzenleme — `GET/POST /events/venues/<id>/edit` (BR-2.1, BR-2.3)

- **Amaç:** Mevcut salonun adı, adresi ve kapasitesini güncel DB admin yetkisiyle güncellemek.
- **HTTP yöntemleri:** `GET` (mevcut değerlerle dolu `app/templates/events/edit_venue.html`), `POST` (form veya JSON güncelleme).
- **Yetki:** `@_events_html_role_required("admin")` + veritabanında güncel `users.role = 'admin'` doğrulaması (`_is_current_admin`).
- **Servis:** `app.events.services.get_venue(db, venue_id)` ve `update_venue(db, venue_id, name, address, capacity)` → `(ok, venue | None, errors)`.
- **İstek alanları:** `name` (zorunlu, max 100 karakter, `id != venue_id` tekil), `address` (zorunlu), `capacity` (pozitif tam sayı, `>= MAX(bağlı events.capacity)`).
- **Başarı yanıtı:** HTML → `302` → `/events/venues` + `"Salon bilgileri başarıyla güncellendi."` flash; JSON → `200 {"message", "venue"}`.
- **Hata durumları:** `401` (oturum yok), `403` (admin değil / bayat admin oturumu), `404` (salon yok), `409` (duplike salon adı), `400` (boş/geçersiz alan veya bağlı etkinlik kapasitesinin altına inme).
- **Veri bütünlüğü:** Mevcut `events.venue_id` ilişkileri korunur; hata durumunda `rollback` yapılır.

### 2.13 Güvenli salon silme — `POST /events/venues/<id>/delete` (BR-2.1)

- **Amaç:** Hiçbir etkinliğe bağlı olmayan salonu güvenli şekilde silmek; bağlı salonları korumak.
- **HTTP yöntemi:** Yalnızca `POST` (`GET` → `405 Method Not Allowed`).
- **Yetki:** `@role_required("admin")` + güncel DB `admin` doğrulaması (`_is_current_admin`).
- **Servis:** `app.events.services.delete_venue(db, venue_id)` → `(ok, errors)`.
- **İstek alanları:** Yalnızca URL parametresi `venue_id`; arayüzde silme öncesi tarayıcı onay penceresi gösterilir.
- **Başarı yanıtı:** HTML → `302` → `/events/venues` + `"Salon başarıyla silindi."` flash; JSON → `200 {"message"}`.
- **Hata durumları:** `401` (oturum yok), `403` (güncel admin değil), `404` (salon yok), `409` (salona bağlı en az 1 etkinlik var), `400` (geçersiz ID).
- **Veri bütünlüğü:** Bağlı etkinliği bulunan salon asla silinmez; etkinlik, bilet, rezervasyon ve ödeme kayıtları korunur; hata durumunda `rollback` uygulanır. Salon devre dışı bırakma (`venues.is_active`) ortak şema onayı beklemektedir.

### 2.14 Taslak etkinlik düzenleme — `GET/POST /events/<id>/edit` (BR-1.5, BR-2.2, BR-2.3, BR-2.4)

- **Amaç:** Onaylı etkinlik sahibinin yalnızca kendi `draft` etkinliğinin 7 alanını güncellemesi.
- **HTTP yöntemleri:** `GET` (mevcut 7 alanla dolu `app/templates/events/edit.html`), `POST` (form veya JSON güncelleme).
- **Yetki:** `@_events_html_role_required("organizer")` + `is_approved_organizer` + `event["organizer_id"] == g.user_id`. Başka organizatör, onaysız organizatör, katılımcı ve `admin` reddedilir (`403`).
- **Servis:** `app.events.services.update_draft_event(db, event_id, organizer_id, title, category, start_time, end_time, capacity, price, *, venue_id=None)`.
- **İstek alanları:** `title`, `category`, `venue_id`, `start_time`, `end_time`, `capacity`, `price` (`>= 0`, `0` = ücretsiz).
- **Başarı yanıtı:** HTML → `302` → `/events/<id>` + `"Etkinlik bilgileri başarıyla güncellendi."` flash; JSON → `200 {"message", "event"}`.
- **Hata durumları:** `401` (oturum yok), `403` (yetkisiz / sahip değil), `404` (etkinlik yok), `409` (`published` veya `cancelled` etkinlik ya da aynı salonda yayınlanmış başka etkinlikle saat çakışması), `400` (eksik alan, kapasite aşımı, ters/eşit tarih, negatif fiyat).
- **Veri bütünlüğü:** Çakışma kontrolünde düzenlenen etkinliğin kendi kimliği (`id != event_id`) hariç tutulur; hatalı işlemde `rollback` yapılır.

### 2.15 Events → Tickets `Bilet Al` yönlendirmesi ve kalan kontenjan sınırı (BR-3.2, BR-3.3)

- **Bağlantı:** Yayınlanmış etkinlik detayında `url_for("tickets.index", event_id=event.id)` → **`/tickets/?event_id=<id>`** üretilir (`/tickets/select/<id>` `404` döndüğü için kaldırılmıştır). Tickets uç noktası kayıtlı değilse kırık bağlantı gösterilmez.
- **Kurallar:** `draft` ve `cancelled` etkinliklerde bağlantı gösterilmez; `published` etkinliklerde başlangıca 60 dakikadan az kaldıysa (`BR-3.3`, `get_event_ticket_purchase_state`) satış kapalı uyarısı gösterilir ve bağlantı gizlenir.
- **Kalan kontenjan ve entegrasyon durumu (`BLOCKED — Tickets/Payments`):** Events detayında yalnızca toplam `events.capacity` gösterilir; kesin olmayan `Kalan Kontenjan` sayısı gösterilmez. Tickets'ta `index()`'in gerçek etkinliği DB'den yüklemesi, koltuksuz gerçek sunucu rezervasyonu ve birleşik kalan kontenjan sözleşmesi `team-tickets` / `team-payments` bağımlılığıdır (bkz. Discussion #204 ve #205).

### 2.16 Güvenli etkinlik silme — `POST /events/<id>/delete` (BR-2.7)

- **Amaç:** Bilet, rezervasyon, ödeme veya kilitli/satılmış koltuk ilişkisi bulunmayan uygun etkinliği (`draft` veya biletsiz `published`) güvenli biçimde silmek; biletli veya iptal edilmiş kayıtları korumak.
- **HTTP yöntemi:** Yalnızca `POST` (`GET` → `405 Method Not Allowed`).
- **Yetki:** `@role_required("organizer")` + `is_approved_organizer` + `event["organizer_id"] == g.user_id`. Anonim `401`; katılımcı, `admin`, onaysız organizatör ve başka organizatör `403` (HTML'de `302` + hata flash) ile engellenir.
- **Servisler:** `app.events.services.delete_event(db, event_id, organizer_id)` → `(ok, errors)`, `get_event_deletion_blocker(db, event_id)` ve `can_safely_delete_event(db, event_id)`.
- **Silme engelleri (`409 Conflict`):** `tickets`, `reservations`, `reservation_seats` tablolarında `event_id` ilişkili herhangi bir kayıt, `seats` tablosunda `locked`/`sold` kayıt, `waitlist` kaydı veya `status == 'cancelled'` (geçmiş kayıt korunur).
- **Başarı yanıtı:** HTML → `302` → `/events/` + `"Etkinlik başarıyla silindi. (Etkinlik No: <id>)"` flash; JSON → `200 {"message"}`. Arayüzde silme öncesi tarayıcı onay penceresi gösterilir.
- **Hata ve veri bütünlüğü:** Olmayan etkinlikte `404`, veritabanı hatasında `503` ve `rollback` uygulanır; `tickets`, `reservations` ve `payments` kayıtları asla silinmez veya değiştirilmez. Biletli yayınlanmış etkinlikler için mevcut iptal akışı (`POST /events/<id>/cancel`) korunur.

---

## 3. Tickets

### 3.1 Bilet Veri Modeli

| Alan | Tip | Açıklama |
|------|-----|----------|
| id | INTEGER | Birincil anahtar |
| event_id | INTEGER | Etkinlik referansı |
| user_id | INTEGER | Kullanıcı referansı |
| status | TEXT | reserved / paid / used / cancelled |
| qr_code | TEXT UNIQUE | Giriş için benzersiz QR kod |
| created_at | TEXT | Oluşturulma zamanı |

### 3.2 Giriş Akışı (BR-3.6, 3.7)

- QR kod okutulduğunda `validate_and_use_ticket(qr_code)` çağrılır.
- Bilet `paid` ise `used` yapılır ve giriş kaydı oluşturulur.
- Daha önce `used` veya geçersiz biletler reddedilir.
- Aynı QR kodun tekrar kullanımı engellenir.

### 3.3 Bekleme Listesi Teklif Yönetimi (BR-3.4)

> Durum: PARTIAL — Temel teklif yönetimi servisleri ve API uç noktaları geliştirildi.
> Ortak kontenjan, ödeme entegrasyonu, güvenlik ve zaman aşımı
> politikası için ekip koordinasyonu devam etmektedir.
> Aşağıdaki API sözleşmesi ekip onayına sunulan taslaktır.

#### Bekleme Listesi Veri Modeli (`waitlist`)

| Alan | Tip | Açıklama |
|------|-----|----------|
| id | INTEGER | Birincil anahtar |
| user_id | INTEGER | Kullanıcı referansı |
| event_id | INTEGER | Etkinlik referansı |
| created_at | TEXT | Bekleme listesine katılma zamanı |

- Kullanıcı aynı etkinliğin bekleme listesine bir kez katılabilir.
- Sıralama `created_at ASC, id ASC` üzerinden yapılır.

#### Teklif Veri Modeli (`waitlist_offers`)

| Alan | Tip | Açıklama |
|------|-----|----------|
| id | INTEGER | Birincil anahtar |
| user_id | INTEGER | Teklif sahibi |
| event_id | INTEGER | Etkinlik referansı |
| status | TEXT | pending / accepted / declined / expired |
| created_at | TEXT | Teklif oluşturulma zamanı |
| expires_at | TEXT | Teklifin sona erme zamanı |
| responded_at | TEXT | Teklifin sonuçlanma zamanı |

#### API Uç Noktaları

| Uç Nokta | Yöntem | Açıklama |
|----------|--------|----------|
| `/tickets/offers` | GET | Oturum sahibinin aktif tekliflerini listeler. |
| `/tickets/offers/<int:offer_id>/accept` | POST | Teklifi kabul eder. |
| `/tickets/offers/<int:offer_id>/decline` | POST | Teklifi reddeder. |

#### Yetkilendirme

- Accounts modülünün `login_required` dekoratörü kullanılır.
- Kullanıcı kimliği `g.user_id` üzerinden alınır.
- İstemciden gönderilen kullanıcı kimliği kullanılmaz.
- Kullanıcı yalnızca kendisine ait teklifleri görüntüleyebilir
  ve sonuçlandırabilir.

#### Başarı Yanıtları

- Teklif listeleme: `200 {"offers": [...]}`.
- Teklif kabulü: `200 {"message": "...", "ticket_id": <id>}`.
- Teklif reddi: `200 {"message": "..."}`.

Teklif listeleme yanıtındaki her kayıt `id`, `event_id`,
`user_id`, `status`, `created_at` ve `expires_at` alanlarını içerir.

#### Hata Yanıtları

- `401`: Oturum açılmamış.
- `409`: Teklif bulunamadı, teklif aktif değil, teklifin
  süresi dolmuş veya iş kuralı ihlali oluşmuş.
- Hata biçimi: `{"error": "<mesaj>"}`.

#### İş Kuralları

- Aktif bilet iptal edildiğinde boşalan kontenjan için
  bekleme listesindeki ilk uygun kullanıcıya teklif oluşturulur.
- Teklif reddedildiğinde veya süresi dolduğunda sıradaki
  uygun kullanıcıya yeni teklif oluşturulur.
- Ücretsiz etkinliklerde teklif kabul edildiğinde bilet
  oluşturulur ve kullanıcı bekleme listesinden çıkarılır.
- Ücretli etkinliklerde ödeme yapılmadan bilet oluşturulmaz.
- Sonuçlandırılmış teklifler tekrar kullanılamaz.
- Teklif oluşturma, kabul, ret ve sıra devri işlemlerinde
  veri bütünlüğü transaction ile korunur.
- Tarih ve saat değerleri UTC olarak saklanır.

#### Kontenjan Koruması

- `get_remaining_capacity(event_id)` mevcut fiziksel
  kontenjan hesabını korur.
- `count_pending_waitlist_offers(event_id)` sonuçlandırılmamış
  tekliflerin sayısını döndürür.
- `get_available_capacity(event_id)` fiziksel kalan kontenjandan
  bekleyen teklif haklarını çıkarır.
- Normal bilet satın alma ve rezervasyon işlemleri satışa açık
  kontenjan üzerinden gerçekleştirilir.
- Teklif sahibi kendisine ayrılan fiziksel kontenjanı kullanır.
- Süresi dolmuş ancak henüz işlenmemiş teklifler de sıra devri
  tamamlanana kadar kontenjandan düşülür.
- Teklif zaman aşımı, teklif API istekleri ve normal bilet
  satın alma isteği sırasında kontrol edilir.
- Kontenjan koruması Tickets modülüyle sınırlıdır.
  Payments ile birleşik kontenjan hesabı açık entegrasyon kararıdır.

#### Açık Entegrasyon Kararları

| Konu | Sorumlu | Durum |
|------|---------|-------|
| Teklif geçerlilik süresi | PO | Geçici olarak 15 dakika uygulanmaktadır. |
| Ortak kontenjan ve teklif hakkının korunması | Tickets / Payments | Açık karar. |
| Ücretli etkinliklerde teklif kabulü | Tickets / Payments | Ödeme entegrasyonu bekleniyor. |
| Otomatik zaman aşımı | PO / SM | Şu anda teklif API istekleri sırasında işlenmektedir. |
| POST uç noktalarının CSRF koruması | Accounts / Tickets / SM | Açık karar. |
| API adresleri ve yanıt sözleşmesi | Tickets / Frontend / Tester | Ekip onayı bekleniyor. |

Ortak kontenjan ve ödeme entegrasyonu için Bölüm 2.6
ve Bölüm 4 kapsamındaki mevcut kararlar geçerlidir.


## 4. Payments

Sahibi `team-payments`. Bu bölüm mevcut `app/payments/routes.py`, `app/payments/services.py`,
`app/payments/gateway.py` ve `app/templates/payments/index.html` dosyalarının canlı sözleşmesini
tanımlar (bkz. `docs/decisions/0001-payment-seat-lock-and-idempotency.md`).

### 4.1 Sayfa Girişi ve Ödeme Ekranına Geçiş

| Uç Nokta | Yöntem | Beklenen Veri | Açıklama |
|---|---|---|---|
| `/payments/` | `GET` | `?seats=A1,A2` veya `localStorage["selectedSeats"]` (`["A1","A2"]`) | Ödeme sayfasını (`payments/index.html`) açar. Koltuk listesi boşsa `/tickets/` yönlendirme uyarısı gösterilir. |

> **Tickets ↔ Payments entegrasyon notu:** Mevcut `main` kodu koltuk listesi (`seats`) ve `LOCK_MINUTES = 10` dakika kilit süresiyle çalışır. `team-tickets` ile `reservation_id` / `seats` geçişi ve `BR-3.5` (15 dk) hizalaması Scrum of Scrums (Discussion #141) üzerinden koordine edilmektedir.

### 4.2 Koltuk Kilitleme ve Durum Uç Noktaları

#### `POST /api/seats/lock`
Seçilen koltukları atomik SQLite işlemiyle (`BEGIN IMMEDIATE`) geçici olarak kilitler (`LOCK_MINUTES = 10`; süresi dolan kilitler otomatik serbest bırakılır).

- **İstek (JSON):** `{"seats": ["A1", "A2"]}` (`seats` boş olmayan string listesi olmalıdır)
- **Yanıtlar:**
  - `200 OK`: `{"success": true, "seats": ["A1", "A2"], "expiresAt": "2026-12-10T18:40:00"}`
  - `400 Bad Request`: `{"success": false, "message": "seats listesi gerekli"}`
  - `409 Conflict`: `{"success": false, "message": "Koltuk(lar) zaten kilitli veya dolu", "seats": ["A1"]}` (bir koltuk bile dolu/kilitliyse hiçbiri kilitlenmez)

#### `GET /api/seats/status`
İlgili etkinliğe ait koltukların güncel durumunu (`available`, `locked`, `sold`) ve `locked_until` bilgisini döner. Sorgudan önce süresi dolan kilitler temizlenir.

- **İstek parametreleri:** `event_id` (int, varsayılan `1`), `seats` (isteğe bağlı; `?seats=A1,A2`, çoklu `?seats=A1&seats=A2` veya JSON gövdede `{"seats": [...], "event_id": 1}`).
- **Yanıt (`200 OK`):**
  ```json
  {
    "success": true,
    "event_id": 1,
    "seats": [
      {"seat_code": "A1", "status": "locked", "locked_until": "2026-12-10T18:40:00"}
    ]
  }
  ```

#### `POST /api/seats/unlock`
Yalnızca `locked` durumundaki koltukların kilidini manuel kaldırır (`sold` veya `available` koltuklara dokunmaz).

- **İstek (JSON):** `{"seats": ["A1", "A2"]}`
- **Yanıtlar:**
  - `200 OK`: `{"success": true, "message": "Koltuk kilidi kaldırıldı", "released": ["A1", "A2"]}`
  - `400 Bad Request`: `{"success": false, "message": "seats listesi gerekli"}`
  - `409 Conflict`: `{"success": false, "message": "Serbest bırakılacak kilitli koltuk bulunamadı", "released": []}`

### 4.3 Ödeme ve Biletlerim Uç Noktaları

#### `POST /api/payment/pay`
Kilitli koltuklar için `PaymentGateway` adaptörü üzerinden ödeme işlemini yürütür; başarılıysa tek işlem içinde `payments`, `reservations` ve `reservation_seats` kayıtlarını oluşturur ve koltukları `sold` yapar.

- **İstek (JSON):**
  | Alan | Tür | Zorunlu | Açıklama |
  |---|---|---|---|
  | `cardNumber` | str | Evet | 16 haneli kart numarası (boşluk/tire temizlenir; yalnızca son 4 hane saklanır — BR-4.3) |
  | `amount` | number | Evet | Ödeme tutarı |
  | `seats` | list[str] | Evet | Önceden kilitlenmiş koltuk kodları |
  | `eventId` / `event_id` | int | Hayır | Etkinlik ID (varsayılan `1`) |
  | `userId` / `user_id` | int | Hayır | Kullanıcı ID |
  | `idempotencyKey` / `idempotency_key` | str | Hayır | Mükerrer tahsilat/bilet önleme anahtarı |

- **Yanıtlar** *(kabul kriteri gereği başarılı ve iş-kuralı kaynaklı başarısız ödemeler `200 OK` döner; sonuç `success` alanındadır)*:
  - **Başarılı (`200 OK`):**
    ```json
    {
      "success": true,
      "ticketId": "T00001",
      "ticketCode": "T00001",
      "reservationId": 1,
      "eventId": 1,
      "seats": ["A1", "A2"],
      "createdAt": "2026-12-10T18:35:00"
    }
    ```
  - **Mükerrer `idempotencyKey` (`200 OK`):** Mevcut rezervasyon bilgisi `"idempotent": true` alanıyla döndürülür; ikinci çekim yapılmaz.
  - **Başarısız (`200 OK`):** `{"success": false, "message": "<hata açıklaması>"}` — olası durumlar: geçersiz kart formatı, yetersiz bakiye (`0000...`), `"Koltuk zaten satılmış"`, `"Koltuk kilitli değil"`, veya 5 dakikalık pencerede 5 hatalı deneme aşımı (rate limit).

#### `GET /api/tickets/my-tickets`
Oturumdaki kullanıcının (`session["user_id"]`, yoksa `?user_id=<int>`, varsayılan `1`) `reservations` ve `payments` tablolarındaki bilet kayıtlarını döner.

- **Yanıt (`200 OK`):**
  ```json
  {
    "success": true,
    "tickets": [
      {
        "reservation_id": 1,
        "ticket_code": "T00001",
        "status": "confirmed",
        "created_at": "2026-12-10T18:35:00",
        "amount": 300,
        "event_id": 1,
        "seats": ["A1", "A2"]
      }
    ]
  }
  ```

### 4.4 Genel Hata Yönetimi ve Sahiplik Tabloları

- **Veritabanı hatası (`sqlite3.Error`):** Ayrıntı kullanıcıya sızdırılmaz (sunucu loguna yazılır) ve `500 Internal Server Error` ile `{"success": false, "message": "Veritabanı hatası, lütfen tekrar deneyin."}` döner.
- **Tablolar (`app/core/schema.sql`):** `seats`, `payments`, `reservations`, `reservation_seats`.


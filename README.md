# EventHub

**Yazılım Doğrulama ve Sınama** dersi ortak projesi
Yazılım Mühendisliği Bölümü · Dr. Öğr. Üyesi Hakan DUMAN

EventHub, etkinlik, salon ve kontenjan yönetimi için web tabanlı bir platformdur:
Organizatörler etkinlik oluşturur, katılımcılar bilet alır, girişte QR kod okutulur.
Beş ekip, aynı ürünün farklı modülleri üzerinde Scrum ile birlikte çalışır: dört ekip
web uygulamasının modüllerini, Team Mobile ise Android istemcisini geliştirir.

- **Proje yönetimi (backlog, sprintler, hatalar):** Taiga — tree.taiga.io
- **Kod, kod incelemesi, CI:** Bu GitHub deposu
- **Ekipler ve güncel roller:** [ROLES.md](ROLES.md)

| Ekip (GitHub team) | Modül | Klasör | Başlangıç |
|---|---|---|---|
| `team-accounts` | Hesaplar | `app/accounts/` | Sprint 1 |
| `team-events` | Etkinlikler ve Salonlar | `app/events/` | Sprint 1 |
| `team-tickets` | Bilet ve Kontenjan | `app/tickets/` | Sprint 1 |
| `team-payments` | Ödeme, İade ve Raporlar | `app/payments/` | Sprint 1 |
| `team-mobile` | Mobil uygulama (Android, Flet) ve JSON API | `mobile_client/`, `app/api/` | Hafta 3 |
| Tüm ekipler (`scrum-masters` onaylar) | Ortak kod | `app/core/` | Dönem başı |

**İsimlendirme kuralı:** Kod, dosya, klasör, veritabanı, URL, dal ve commit adları
**İngilizce**; kullanıcı arayüzü ve belgelerin içeriği **Türkçe**dir
(terimler: [docs/glossary.md](docs/glossary.md)).

## Kurulum

**İlk kez kuruyorsanız:** Adım adım anlatım için
[docs/getting-started.md](docs/getting-started.md) dosyasını izleyin
(GitHub, Taiga, Python, Git, VS Code ve sık karşılaşılan sorunlar).

Kısa özet (Python 3.12+, Git ve VS Code kuruluysa):

```bash
# 1. Depoyu klonlayın
git clone https://github.com/iu-dev-hub/eventhub.git
cd eventhub

# 2. Sanal ortam oluşturun ve etkinleştirin
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Bağımlılıkları yükleyin
pip install -r requirements.txt
python -m playwright install chromium

# 4. Veritabanını oluşturun
flask --app app init-db

# 5. Uygulamayı çalıştırın: http://127.0.0.1:5000
python run.py
```

**Mobil uygulama (Team Mobile):** Flet ayrı kurulur ve ana `requirements.txt`'e eklenmez.

```bash
pip install -r mobile_client/requirements.txt
flet run mobile_client/main.py
```

Ayrıntılar (sunucuya bağlanma, APK derleme, klasör kuralları):
[mobile_client/README.md](mobile_client/README.md) ve [app/api/README.md](app/api/README.md).

## Testleri çalıştırma

```bash
pytest                                   # tüm testler
pytest tests/unit                        # birim testleri
pytest tests/integration                 # entegrasyon testleri
pytest tests/e2e --headed                # uçtan uca testler, tarayıcıyı görerek
pytest --cov --cov-report=html           # kapsama raporu (htmlcov/index.html)
ruff check .                             # statik analiz
```

PR açmadan önce bu komutları kendi bilgisayarınızda çalıştırın; CI aynılarını çalıştırır
(bkz. "CI kalite kapıları").

## Proje yapısı

```text
app/
  __init__.py      Uygulama fabrikası (modüller burada kaydedilir)
  core/            Ortak kod: veritabanı (db.py), şema (schema.sql), yardımcılar (dates.py)
  accounts/        Hesaplar modülü (team-accounts)
  events/          Etkinlikler ve Salonlar modülü (team-events)
  tickets/         Bilet ve Kontenjan modülü (team-tickets)
  payments/        Ödeme, İade ve Raporlar modülü (team-payments)
  api/             Mobil istemcinin JSON API'si ve örnek veriler (team-mobile)
  templates/       HTML şablonları (base.html ortak düzen; her modülün kendi klasörü)
  static/          CSS ve görseller
mobile_client/     Android istemcisi, Flet (team-mobile); Flask uygulamasının parçası değildir
tests/
  unit/            Birim testleri (pytest)
  integration/     Entegrasyon testleri (Flask test istemcisi)
  e2e/             Uçtan uca testler (Playwright)
docs/              Ürün belgeleri, ekip anlaşmaları, rol rehberleri, ekran görüntüleri
```

Her modül klasöründe aynı düzen kullanılır: `routes.py` (sayfalar ve uç noktalar),
`services.py` (iş kuralları). Modüller birbirinin kodunu yalnızca
[docs/interface-contract.md](docs/interface-contract.md)'de tanımlı fonksiyonlarla kullanır.

## CI kalite kapıları

CI her PR'da ve `main`'e her birleştirmede çalışır; kırmızıysa PR birleştirilemez.
Kapılar, teoride ilgili konu işlendikçe eklenir.

| Kalite kapısı | Teori bağlantısı | Planlanan | CI işi |
|---|---|---|---|
| Birim ve entegrasyon testleri (`pytest`) | Testin temelleri | Hafta 1 | Unit and integration tests |
| Statik analiz (`ruff`) | Statik test | Hafta 5 | Static analysis (ruff) |
| Uçtan uca testler (Playwright) | Kara kutu teknikleri | Hafta 7 | End-to-end tests (Playwright) |
| Kod kapsama eşiği %70 (`pytest-cov`) | Beyaz kutu testi | Hafta 9 | Unit and integration tests |

Kapsama eşiği `pyproject.toml` dosyasındadır (`fail_under = 70`); yerelde
`pytest tests/unit tests/integration --cov` ile aynı kontrolü yapabilirsiniz.

Bir kapı CI'a eklendiğinde bu tablo güncellenir ve Discussions'ta duyurulur.

## Ekiplerin yazdığı belgeler

| Belge | Sahip | İlk sürüm |
|---|---|---|
| `docs/definition-of-ready-and-done.md` (Hazır ve Bitti Tanımı) | `scrum-masters` | Sprint 1 |
| [docs/interface-contract.md](docs/interface-contract.md) (arayüz sözleşmesi) | Her ekip kendi bölümünü | Sprint 2 |
| `app/core/schema.sql` (veritabanı tabloları) | `scrum-masters` | Sprint 2 |
| [docs/decisions/](docs/decisions/0000-template.md) (mimari karar kayıtları) | `scrum-masters` | Gerektikçe |

## Belgeler

- [docs/getting-started.md](docs/getting-started.md): Başlangıç rehberi (Sprint 0)
- [docs/guides/](docs/guides/README.md): **Rol rehberleri**, yapay zekâ, PR ve iletişim rehberleri
- [CONTRIBUTING.md](CONTRIBUTING.md): Çalışma kuralları, Taiga, dal ve commit, yeni modül ekleme
- [ROLES.md](ROLES.md): Ekipler, rol dönemleri ve güncel rol dağılımı
- [docs/product-vision.md](docs/product-vision.md): Ürün vizyonu (müşteri)
- [docs/business-rules.md](docs/business-rules.md): İhtiyaç dokümanı (müşteri)
- [docs/interface-contract.md](docs/interface-contract.md): Modüller arası arayüz sözleşmesi
- [docs/bug-report-template.md](docs/bug-report-template.md): Taiga hata raporu şablonu
- [docs/glossary.md](docs/glossary.md): İngilizce–Türkçe terimler sözlüğü
- [docs/sprint4-accounts-review.md](docs/sprint4-accounts-review.md): Sprint 4 Accounts altyapı incelemesi
- [mobile_client/README.md](mobile_client/README.md): Mobil uygulama kurulumu ve kuralları

## Lisans

EventHub [MIT lisansı](LICENSE) ile açık kaynaktır. Depoya yaptığınız katkılar da bu
lisans altında yayımlanır (bkz. `CONTRIBUTING.md`).

---

*ISTQB® kavramları, ISTQB® CTFL Syllabus v4.0.1 temel alınarak kullanılmıştır.*

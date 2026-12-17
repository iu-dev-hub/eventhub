# mobile_client — EventHub Mobil Uygulaması (Flet)

**Sahip:** team-mobile (CODEOWNERS) · **Epic:** Mobil Uygulama

Bu klasör Flask uygulamasının parçası **değildir**. Uygulama sunucuyla `/api/...`
ve JSON destekli uç noktalar üzerinden haberleşir; sunucuda henüz hazır olmayan
veya erişilemeyen uç noktalar için otomatik olarak `app/api/*.json` fallback
katmanını kullanır.

## Kurulum ve çalıştırma

Projenin mevcut sanal ortamını kullanabilirsiniz:

```bash
pip install -r mobile_client/requirements.txt
python -m mobile_client.main
```

Alternatif olarak Flet CLI ile masaüstü penceresinde başlatabilirsiniz:

```bash
flet run mobile_client/main.py
```

> `flet` paketi ana `requirements.txt` dosyasına **eklenmez**. Eklenirse sınıftaki
> herkesin kurulumu ve CI uzar.

## Ortam değişkenleri (.env)

Örnek yapılandırma dosyası `mobile_client/.env.example` içinde yer alır:

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `EVENTHUB_API_URL` | `https://eventhub76.pythonanywhere.com` | Canlı backend sunucu adresi |
| `EVENTHUB_API_TIMEOUT` | `3.0` | HTTP istek zaman aşımı (saniye) |
| `EVENTHUB_USE_API` | `1` | `1`: canlı API + otomatik fallback, `0`: yalnızca yerel JSON |

## Paketleme ve sürüm derleme (Build)

Çalıştırılabilir tek dosya (`.pyz`) veya hedef platform (`windows`, `apk`) paketi
üretmek için `mobile_client/build_package.py` aracını kullanabilirsiniz:

```bash
# Taşınabilir çalıştırılabilir paket (build/eventhub-mobile.pyz)
python -m mobile_client.build_package --target zipapp

# Windows masaüstü paketi veya Android APK (flet-cli gerekir)
python -m mobile_client.build_package --target windows
python -m mobile_client.build_package --target apk
```

- Android APK derlemesi için JDK 17 ve Android SDK gerekir; Flutter SDK ilk derlemede otomatik iner.
- Derleme çıktıları (`build/`, `.apk`, `.aab`, `.pyz`) depoya **eklenmez**.

## Hedef klasör yapısı

```text
mobile_client/
  main.py              # Flet ekranları ve rota yöneticisi
  build_package.py     # Taşınabilir zipapp / Flet build aracı
  .env.example         # Örnek ortam değişkenleri
  DEMO.md              # Sunum canlı demo senaryosu
  core/                # Sabitler, rota tanımları ve tema
  models/              # Veri modelleri (Event, Ticket, Seat, User, Venue)
  services/            # API istemcisi ve iş kuralları (flet İÇE AKTARILMAZ)
  views/               # Flet arayüz ekranları
tests/unit/test_mobile_*.py   # Mobil birim ve E2E akış testleri (CI'da çalışır)
```

**Test edilebilirlik kuralı:** İstemcinin mantığı (`/api` çağrıları, JSON'u ekran
verisine çevirme, hata mesajları) `flet`'i hiç içe aktarmayan modüllerde yazılır.
Böylece testleri `flet` kurulmadan mevcut CI'da çalışır.

## Bağlantılar

- Canlı demo senaryosu: `mobile_client/DEMO.md`
- Spike hikâyesi ve karar kaydı: `docs/decisions/0001-mobile-client.md`
- API kuralları: `app/api/README.md`

# Hazır ve Bitti Tanımı (Definition of Ready & Definition of Done)

> **Sahiplik:** `@iu-dev-hub/scrum-masters` · **Referans:** GitHub Discussion #128, `CONTRIBUTING.md`, `docs/guides/scrum-master.md`  
> **Durum:** Taslak — tüm Scrum Master'ların (`@iu-dev-hub/scrum-masters`) ortak incelemesi ve onayı için açılmıştır.

Bu belge, EventHub projesindeki tüm ekiplerin (`team-accounts`, `team-events`, `team-tickets`, `team-payments`, `team-mobile`) sprint planlamasında ve sprint tesliminde uyması gereken ortak kalite ölçütlerini tanımlar.

---

## 1. Hazır Tanımı (Definition of Ready — DoR)

Bir kullanıcı hikâyesinin (User Story) **Sprint Planlama** sırasında sprinte alınabilmesi için aşağıdaki koşulların tamamı sağlanmalıdır:

1. **Net kullanıcı değeri:** Hikâye kullanıcı bakış açısıyla açıkça yazılmıştır (*"Bir [rol] olarak ... istiyorum; böylece ..."*).
2. **Test edilebilir kabul kriterleri:** Kabul kriterleri belirsizlik bırakmayacak şekilde (`Given / When / Then` veya doğrulanabilir madde listesi) yazılmış ve ilgili iş kuralları (`BR-x.y`) belirtilmiştir.
3. **Sınıflandırma ve izlenebilirlik:** Hikâyeye doğru ekip etiketi (`team-accounts`, `team-events`, `team-tickets`, `team-payments`, `team-mobile` veya `core`) eklenmiş ve ilgili Epic'e bağlanmıştır.
4. **Bağımlılık kontrolü:** Başka bir ekibin modülüne, ortak koda (`app/__init__.py`, `app/core/`, `app/static/`, `base.html`) veya arayüz sözleşmesine (`docs/interface-contract.md`) bağımlılık varsa hikâyede açıkça belirtilmiş ve Scrum of Scrums gündemine alınmıştır.
5. **Puanlama ve boyut:** Ekip hikâyeyi **Planning Poker** (1, 2, 3, 5, 8) ile puanlamış ve puan Taiga'ya girilmiştir. **8 puandan büyük** hikâyeler sprinte alınmadan önce daha küçük parçalara bölünür.
6. **Görev ayrıştırması:** Hikâyeyi tamamlamak için gereken geliştirme ve test alt görevleri (Task) sprint başında tanımlanabilir durumdadır.

---

## 2. Bitti Tanımı (Definition of Done — DoD)

Bir kullanıcı hikâyesinin **Sprint Review**'da **"Bitti (Done)"** sayılabilmesi için aşağıdaki koşulların tamamı sağlanmalıdır:

1. **Kod standartları ve modül sahipliği:**
   - Kod `CONTRIBUTING.md` adlandırma kurallarına (İngilizce kod/dosya adları, Türkçe kullanıcı arayüzü metinleri) uygundur.
   - `.github/CODEOWNERS` sınırlarına uyulmuştur; başka bir ekibin klasörüne veya ortak dosyaya dokunulduysa ilgili ekip/SM ile önceden mutabakat sağlanmıştır.
   - Gizli bilgi (şifre, API anahtarı, kişisel veri) veya geçici hata ayıklama kodu içermez.
2. **Otomatik testler ve kalite kapıları (CI yeşil):**
   - Yeni/değişen iş kuralları için birim ve entegrasyon testleri yazılmıştır (`test_<modül>_<konu>.py`).
   - GitHub Actions üzerindeki zorunlu kalite kapıları **yeşil** geçer:
     - `Unit and integration tests` (en az **%70** test kapsaması — `pyproject.toml`),
     - `Static analysis (ruff)` (`ruff check .` sıfır hata),
     - `End-to-end tests (Playwright)` (web kullanıcı akışları için; mobil istemci için keşif testi ve bulgu kayıtları).
3. **Pull Request ve kod incelemesi:**
   - Dal adı `<type>/TG-<no>-<kisa-aciklama>` ve commit mesajları Conventional Commits (`<type>(<scope>): ... (TG-<no>)`) standardına uygundur.
   - PR şablonundaki ilgili Taiga numarası (`TG-xxx`), test özeti, **"AI usage"** bölümü ve kontrol listesi eksiksiz doldurulmuştur.
   - Gerekli ekip arkadaşı ve `CODEOWNERS` inceleme onayı alınmış, PR `main` dalına birleştirilmiştir.
4. **Sözleşme ve dokümantasyon güncelliği:**
   - Modüller arası bir fonksiyon, şema (`schema.sql`) veya JSON uç noktası eklendiyse/değiştiyse `docs/interface-contract.md` güncellenmiştir.
   - Ekipler arası mimari bir karar alındıysa `docs/decisions/` altına ADR kaydı eklenmiştir.
5. **Testçi doğrulaması ve PO kabulü:**
   - Hikâyeye bağlı açık kritik/engelleyici hata kaydı (Bug) bulunmamaktadır.
   - Testçi (QA) tüm kabul kriterlerini doğrulamış, ardından **Product Owner** çalışan ürünü kontrol ederek hikâyeyi Taiga'da **Done (Bitti)** durumuna taşımıştır.

---

## 3. Uygulama ve Güncelleme

- **Scrum Master sorumluluğu:** Sprint Planlama'da DoR'a uymayan hikâyelerin sprinte alınmaması, Sprint Review'da ise DoD'u sağlamayan hikâyelerin "Bitti" sayılmaması Scrum Master'ların ortak sorumluluğudur.
- **Değişiklik süreci:** Bu belgedeki değişiklikler Scrum of Scrums'ta görüşülüp `@iu-dev-hub/scrum-masters` onayıyla PR üzerinden yapılır.

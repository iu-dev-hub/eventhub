# Roles (Rol Dağılımı)

Roller her rol döneminin sonunda değişir. Değişiklik bu dosyada bir PR ile yapılır;
aynı gün **GitHub rol takımları** ve **Taiga'daki proje rolleri** de güncellenir.
Ekipler (modül takımları) dönem boyunca değişmez; yalnızca ekip içindeki roller değişir.

| Rol dönemi | Haftalar | Başlangıç |
|---|---|---|
| 1 | Hafta 1–8 | Dönem başı |
| 2 | Hafta 9'dan itibaren | 20/11/2026 |

Bir sonraki rol değişimi yapıldığında bu tabloya yeni satır eklenir.

## Güncel dönem: 2. Rol Dönemi (Hafta 9'dan itibaren)

| Ekip | Product Owner | Scrum Master | Developers (Back / Front) | Testçi |
|---|---|---|---|---|
| Team Accounts (Hesaplar) | @polat1443 | @yusufsanverdi | @abdulselam-code | @fatmasumeyye |
| Team Events (Etkinlikler ve Salonlar) | Öğretim üyesi ¹ | @EmreEmir-17 | @Mikail82, @ahmetykt | @Emircn10 |
| Team Tickets (Bilet ve Kontenjan) | @beytullahkizilkaya | @Aleynaakduman | @uldgahmet, @20samet04 | @Bilalgunci |
| Team Payments (Ödeme, İade ve Raporlar) | @Merve4717 | @ayseshn8 | @yunusemreturan16, @hilalygt | @Misracan165 |
| Team Mobile | Öğretim üyesi ¹ | @berkyz | @Emre-ttnc, @Hikmet07 | @beyzaakogul |

¹ Ekipte eksik üye kaldığı için bu dönemde Product Owner rolünü öğretim üyesi
üstlenir (bkz. aşağıdaki "Eksik üye" kuralı).

- Developers sütunundaki öğrenciler Back ve Front işlerini ekip içinde paylaşır.
  Taiga'da hangi rolle (Back veya Front) kayıtlı oldukları ekibin kararıdır.
- Team Accounts'ta tek geliştirici vardır; ekip sprint kapsamını buna göre daraltır.

**Baş Product Owner / Müşteri:** Dr. Öğr. Üyesi Hakan DUMAN

**Eksik üye:** Yedek veya joker yoktur. Bir rol boş kaldığında (devamsızlık veya eksik
ekip) o rolü öğretim üyesi üstlenir: karar, onay, kod incelemesi ve kabul testi işlerini
yapar, ekip adına kod yazmaz. Geliştirici eksikse ekip sprint kapsamını daraltır.

## Ekipten ayrılanlar

Devamsızlık (inactivity) nedeniyle **Sprint 4'te** üç öğrenci projeden çıkarıldı:

| Ekip | Önceki rol | Öğrenci |
|---|---|---|
| Team Accounts | Testçi | @ozdemirazad12 |
| Team Events | Testçi | @syersiz2 |
| — | — | GitHub organizasyonuna hiç eklenmemiş bir öğrenci |

Ayrılan öğrencilerin açık işleri ekip içinde devredildi; boşalan roller 1. ve 2. rol
döneminde ekip içinde yeniden dağıtıldı.

## Rol sorumlulukları (özet)

| Rol (Taiga) | Sektör unvanı | Temel sorumluluk |
|---|---|---|
| Product Owner | Product Owner | Backlog'u yönetir, kabul kriterlerini yazar, işi kabul eder |
| Scrum Master | Scrum Master / Agile Coach | Scrum'ın etkinliği, engeller, metrikler, Scrum of Scrums |
| Back | Backend Developer | İş kuralları, veri, sunucu doğrulaması, birim ve entegrasyon testleri |
| Front | Frontend Developer | Arayüz, formlar, mesajlar, erişilebilirlik ve test edilebilirlik |
| Testçi | QA / Test Engineer | Test tasarımı, E2E otomasyon, regresyon, hata yönetimi, test raporu |

Scrum Rehberi'ne göre Back, Front ve Testçi birlikte **Developers** sorumluluğunu taşır.

## Taiga rolleri

Taiga projesindeki roller: `Product Owner`, `Scrum Master`, `Back`, `Front`,
`Testçi` ve yalnızca görüntüleme yetkili `Stakeholder` (konuklar için).
Öğretim üyesi proje yöneticisidir (admin).

## GitHub takımları

| Takım | Üyeler | Kullanım |
|---|---|---|
| `@iu-dev-hub/team-accounts` | Ekibin üyeleri (dönem boyunca sabit) | Hesaplar modülü sahipliği |
| `@iu-dev-hub/team-events` | Ekibin üyeleri | Etkinlikler ve Salonlar modülü sahipliği |
| `@iu-dev-hub/team-tickets` | Ekibin üyeleri | Bilet ve Kontenjan modülü sahipliği |
| `@iu-dev-hub/team-payments` | Ekibin üyeleri | Ödeme, İade ve Raporlar modülü sahipliği |
| `@iu-dev-hub/team-mobile` | Ekibin üyeleri (Hafta 3'te kuruldu) | `app/api/` ve `mobile_client/` sahipliği |
| `@iu-dev-hub/product-owners` | Güncel dönemin PO'ları | Ürün belgeleri onayı, PO duyuruları |
| `@iu-dev-hub/scrum-masters` | Güncel dönemin SM'leri | Ortak kod onayı, Scrum of Scrums |
| `@iu-dev-hub/developers` | Güncel dönemin Back ve Front'ları | Geliştirici duyuruları |
| `@iu-dev-hub/qa` | Güncel dönemin testçileri | E2E test onayı |

Rol takımları her rol değişiminde güncel tabloya göre yeniden doldurulur; modül
takımlarına dokunulmaz (CODEOWNERS onayları bunlara bağlıdır).

## Geçmiş dönemler

### 1. Rol Dönemi (Hafta 1–8)

| Ekip | Product Owner | Scrum Master | Back | Front | Testçi |
|---|---|---|---|---|---|
| Team Accounts (Hesaplar) | @abdulselam-code | @fatmasumeyye | @polat1443 | @yusufsanverdi | @ozdemirazad12 ² |
| Team Events (Etkinlikler ve Salonlar) | @Mikail82 | @ahmetykt | @EmreEmir-17 | @Emircn10 | @syersiz2 ² |
| Team Tickets (Bilet ve Kontenjan) | @uldgahmet | @Bilalgunci | @Aleynaakduman | @beytullahkizilkaya | @20samet04 |
| Team Payments (Ödeme, İade ve Raporlar) | @yunusemreturan16 | @hilalygt | @Misracan165 | @Merve4717 | @ayseshn8 |
| Team Mobile ³ | @Hikmet07 | @Emre-ttnc | @Emre-ttnc | @berkyz | @beyzaakogul |

² Sprint 4'te devamsızlık nedeniyle ayrıldı; rolü dönem sonuna kadar öğretim üyesi üstlendi.

³ Team Mobile Hafta 3'te kuruldu. Kuruluşta eksik üye olduğu için Back rolü
Scrum Master tarafından birlikte yürütüldü.

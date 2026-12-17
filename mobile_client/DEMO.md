# EventHub Mobil Uygulama — Canlı Demo Senaryosu (TG-336)

Bu belge, Sprint 4 ürün sunumu sırasında izlenecek uçtan uca canlı demo akışını
(mutlu yol ve hata yönetimi adımları) özetler.

## 0. Ön Hazırlık

1. Mobil sanal ortamı etkinleştirin ve bağımlılıkları kurun:
   ```bash
   pip install -r mobile_client/requirements.txt
   ```
2. İsteğe bağlı ortam değişkenlerini ayarlayın (örnek: `mobile_client/.env.example`):
   - Canlı sunucu ile: `EVENTHUB_API_URL=https://eventhub76.pythonanywhere.com`
   - Çevrimdışı demo / fallback modu için: `EVENTHUB_USE_API=0`
3. Uygulamayı başlatın:
   ```bash
   python -m mobile_client.main
   ```

---

## 1. Mutlu Yol (Happy Path)

1. **Kayıt & Giriş (`BR-1.1`, `BR-1.2`):**
   - "Kayıt Ol" ekranından yeni bir katılımcı hesabı oluşturun veya mevcut katılımcı hesabıyla giriş yapın.
   - Giriş sonrası alt gezinme çubuğunda **Etkinlikler**, **Biletlerim** ve **Profil** sekmeleri görünür.
2. **Etkinlik Listeleme & Filtreleme (`BR-5.1`, `BR-2.6`):**
   - Ana ekranda yalnızca yayındaki (`published`) etkinliklerin listelendiğini ve tarihe göre sıralandığını gösterin.
   - Kategori filtresi ve arama kutusu ile dinamik filtrelemeyi gösterin.
3. **Etkinlik Detayı & Koltuk Seçimi (`BR-3.1`, `BR-3.3`, `BR-3.5`):**
   - Bir etkinliğe tıklayıp detay sayfasını açın.
   - Salon bilgisi, fiyat ve erken kayıt (`BR-4.1`) / öğrenci indirimi (`BR-4.2`) özetini gösterin.
   - En fazla 2 koltuk (`BR-3.1`) seçip **Rezerve Et / Ödemeye Geç** butonuna basın (15 dk kilit — `BR-3.5`).
4. **Bilet Türü Seçimi & Ödeme (`BR-5.3`, `BR-5.4`, `BR-4.3`):**
   - Bilet kategorisini (Standart / VIP) ve adedi seçip anlık tutar hesaplamasını gösterin.
   - Geçerli bir 16 haneli test kartı (ör. `4111 1111 1111 1111`) ile ödemeyi onaylayın.
   - Ödeme başarı ekranında üretilen benzersiz QR kodları (`BR-3.6`) gösterin.
5. **Biletlerim, QR Detay & İptal (`BR-4.4`):**
   - **Biletlerim** sekmesinde satın alınan biletin **Aktif** sekmesinde göründüğünü doğrulayın.
   - Bilet kartına tıklayıp QR detay ekranını açın, ardından **Bileti İptal Et** onay penceresiyle iptal edip biletin **Geçmiş / İptal** sekmesine taşındığını gösterin.

---

## 2. Hata Yönetimi ve İş Kuralı Doğrulamaları

1. **Hatalı Giriş & Hesap Kilitleme (`BR-1.4`):**
   - Yanlış şifre girildiğinde kalan deneme uyarısının gösterildiğini; 5 hatalı denemede hesabın 15 dk kilitlendiğini gösterin.
2. **Onaysız Organizatör Kısıtı (`BR-1.5`):**
   - Onaylanmamış organizatör hesabı ile giriş yapıldığında onay beklendiğine dair Türkçe uyarıyı gösterin.
3. **Maksimum Bilet Sınırı (`BR-3.1`):**
   - Aynı etkinlik için 2'den fazla koltuk seçilmek istendiğinde Türkçe uyarı mesajını gösterin.
4. **Reddedilen Test Kartı (`BR-4.3`):**
   - Sonu `0000` ile biten kart numarası girildiğinde `"Bakiye yetersiz (test kartı reddedildi)."` uyarısını gösterin.
5. **Sunucu Erişilemez / Hibrit Fallback (`US #322`):**
   - Sunucuya erişilemediğinde (`EVENTHUB_API_URL` kapalı veya ağ yok) uygulamanın donmadan/çökmeden otomatik olarak `app/api/*.json` verilerine geçerek çalışmaya devam ettiğini gösterin.

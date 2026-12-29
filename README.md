# Alfa2 Metin2 - LULULU Bot

Ekrandaki metin taşlarını kendi kendine bulup kesen, kullanımı kolay Metin2 yardımcısı.

### 👉 [Buraya Tıkla ve İndir (LULULU_Setup.exe)](https://github.com/Kraiser61/Alfa2-Metin2-LULULU-Bot/releases/download/runtime-v1/LULULU_Setup.exe)

> İndirdikten sonra beğenmezsen **`LULULU_Kaldir.exe`** ile kolayca kaldırabilirsin.

---

## Başlamadan Önce

- **Bilgisayar ekranı açık kalmalı:** Ekran kapanırsa veya bilgisayar uyku moduna geçerse bot çalışmaz.
- **Oyun penceresi açık ve görünür olmalı:** Alfa2 penceresini simge durumuna küçültme ve üstüne başka pencere getirme.
- **Çalışırken bilgisayarda başka iş yapma:** Bot fare ve klavyeyi kendisi kullanacağı için aynı anda başka bir şeye tıklamak botu durdurur veya şaşırtır.
- **`NumLock` tuşu açık olmalı:** Kısayol tuşlarının çalışması için gerekir.
- **Alfa2'yi masaüstüne uygulama olarak ekle *(önerilir)*:** Alfa2 sitesini açıp tarayıcıdaki adres çubuğunun sağındaki **yükle** simgesinden masaüstüne kısayol olarak eklersen oyun ayrı ve temiz bir pencerede açılır. Bot bu pencerede daha düzenli ve verimli çalışır.

---

## 1. Nasıl Kurulur?

1. Yukarıdaki linkten **`LULULU_Setup.exe`** dosyasını indir ve aç.
   - Windows *"Bilgisayarınızı korudu"* uyarısı çıkarsa **`Ek bilgi → Yine de çalıştır`** seçeneğine tıkla.
2. **`Kurulumu Başlat`** butonuna bas ve bitmesini bekle.
   - Gerekli her şey otomatik indirilir, masaüstüne **`LULULU`** kısayolu gelir.
3. Sonraki günlerde sadece masaüstündeki **`LULULU`** kısayolunu açman yeterli.

---

## 2. Nasıl Kullanılır?

1. **Alfa2** oyununu aç.
2. **LULULU**'yu aç ve listeden oyun penceresini seç.
3. Sağ panelden bulunduğun **Haritayı** (`Genel` / `Sohan` / `Kızıl Orman`) ve **Menzili** (`20m` / `25m` / `30m`) seç.
4. Klavyeden **`Num 7`**'ye bas — bot çalışmaya başlar.

| Tuş | Ne Yapar? |
|---|---|
| **`Num 7`** | Botu başlatır / devam ettirir |
| **`Num 8`** | Botu tamamen durdurur |
| **`Num 9`** | Sadece izler *(tıklama yapmaz, denemek için)* |
| **`Num 4`** | Çalan alarm sesini susturur |

---

## 3. Bot Metin Keserken Ne Yapar?

- **En yakındaki metine gider:** Seçtiğin menzil içindeki en yakın metin taşına tıklayıp kırılana kadar keser.
- **Başkasının kestiğini atlar:** Canı zaten **`%95`'in altında** olan metinlere bulaşmaz, başka taş arar.
- **Hasar veremediğini bırakır:** Taşa ulaşıp **12 saniyede** canını **`%97`'nin altına** düşüremezse o taşı bırakır, yön değiştirip uzaklaşır.
- **Etrafı tarar:** Ekranda taş yoksa etrafına `360°` bakıp başka bölgeye yürür.
- **Duvardan kurtulur:** Yürürken duvara veya köşeye takılırsa otomatik yön değiştirip kurtulur.
- **Harita seçimi:**
  - **`Sohan`**: Sohan Dağı'nda kullan *(kar ve buz yaratıklarını taş sanmaması için)*.
  - **`Kızıl Orman`**: Kızıl Orman'da kullan.
  - **`Genel`**: Diğer tüm haritalarda kullan.

---

## 4. Bot Kontrollerine Nasıl Yaklaşır?

- **Oyunun içine müdahale etmez:** Oyun dosyalarını değiştirmez. Sadece ekrana bakıp senin yerine normal fare tıklaması ve tuş basışı yapar.
- **Bot kontrolü ASLA kendi çözmeye çalışmaz:** Doğrulama ekranı açıldığında:
  1. Anında tüm tıklama ve tuşları bırakıp durur.
  2. Alarm çalarak sana haber verir.
  3. Sen **`Num 4`** ile sesi susturup doğrulamayı **kendin elle çözersin**.
  4. Doğrulamayı kapatınca bot birkaç saniye içinde **kaldığı yerden otomatik devam eder** (`Num 8`'e basarsan beklemeyi iptal edip durur).

---

## 5. Ne Zaman Ne Yapmalısın?

| Durum | Yapman Gereken |
|---|---|
| Alarm çalıyor | **`Num 4`**'e bas (ses susar), doğrulamayı elle çöz. Bitince bot kendi devam eder. |
| Bilgisayarı kullanacaksın | **`Num 8`**'e basıp botu durdur. |
| Farklı haritaya geçtin | Sağ panelden harita profilini değiştir *(botu kapatman gerekmez)*. |
| Yeni güncelleme geldi | Uygulamadaki **`Güncelle`** butonuna bas ve onayla. |

---

## 6. Nasıl Güncellenir?

Tekrar kurulum dosyası indirmene gerek yok:

1. Uygulamanın sağ alt köşesindeki **`Güncelle`** butonuna bas.
2. **`Evet, Kontrol Et`** → yeni sürüm varsa **`Evet, Yükle`** de.
3. Kısa süre içinde güncellenip kendi kendine yeniden açılır. **Ayarların silinmez.**

---

## 7. Beğenmezsen Nasıl Kaldırılır?

Deneyip beğenmezsen veya artık kullanmak istemezsen uygulamayı tek tıkla, tertemiz kaldırabilirsin:

1. **LULULU** klasörünü aç *(masaüstündeki kısayola sağ tıklayıp **Dosya konumunu aç** diyebilirsin)*.
2. İçindeki **`LULULU_Kaldir.exe`** dosyasını aç ve **`Kaldır`** butonuna bas.
3. Uygulama ve kısayolu bilgisayarından güvenle kaldırılır.
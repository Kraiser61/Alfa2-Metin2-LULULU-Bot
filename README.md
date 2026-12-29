# Alfa2 Metin2 - LULULU Bot

![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20(64--bit)-1F8A5B?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.11%20(G%C3%B6m%C3%BCl%C3%BC)-2E67B2?style=flat-square)
![Acceleration](https://img.shields.io/badge/H%C4%B1zland%C4%B1rma-NVIDIA%20CUDA%20%2F%20CPU-383D4A?style=flat-square)
![Release](https://img.shields.io/badge/S%C3%BCr%C3%BCm-v4.0.1-1F8A5B?style=flat-square)

**Alfa2 Metin2 - LULULU Bot**, gerçek zamanlı görüntü işleme (YOLOv8 ONNX) ile çalışan, sade koyu temalı arayüze ve tek tıkla uygulama içi güncelleme sistemine sahip taşınabilir Metin asistanıdır.

---

## Öne Çıkan Özellikler

- **Gerçek Zamanlı Metin Algılama (GPU / CPU):** NVIDIA ekran kartı algılandığında CUDA hızlandırma otomatik devreye girer; NVIDIA kartı olmayan sistemlerde hafif CPU moduna geçer.
- **3 Harita Profili (Anında Canlı Geçiş):**
  - **Genel:** Sohan ve Kızıl Orman dışındaki tüm haritalar için dengeli profil (`genel.onnx`, ortak kaya/ağaç filtreleri).
  - **Sohan:** Sohan Dağı'na özel beyaz kaya, Yeti ve mavi/mor buz canavarı filtreleri.
  - **Kızıl Orman:** `genel.onnx` + `kizil_orman.onnx` çift model taraması (85–90 Lv. metinler).
- **Ayarlanabilir Menzil Sınırı:** Sağ panelden tek tıkla **20m / 25m / 30m** menzil limiti.
- **Akıllı Hedef ve Takılma Koruması:**
  - **12 sn / %97 HP kuralı:** Metine ulaşılıp 12 saniye içinde HP `%97` altına düşmezse hedef bırakılır, 120° dönülüp uzaklaşılır.
  - **Dolu Metin Atlama:** Başkasının kestiği (`<%95 HP`) hedefler otomatik atlanır.
  - **Duvar & Köşe Kurtulma:** Yürüyüş sırasında koordinat ve görsel kayma kontrolüyle duvara takılma anında algılanır; açık tarafa artan açılı dönüşlerle (`+120° → -120° → 180°`) köşeden çıkılır.
  - **Hasar Sonrası Donma Koruması:** Kesim ortasında karakter durursa boşta yeniden kilitlenme ve üst süre koruması devreye girer.
- **Bot-Kontrol Gözcüsü (Sadece Durdur ve Uyar):** Windows 11 yerleşik Türkçe OCR (sıfır disk yazımı, bellek-içi aktarım) ve görsel pencere tespiti ile doğrulama ekranı açıldığında otomasyonu anında durdurur, sesli uyarı verir ve ekran görüntüsü kaydeder.
- **Canlı Debugger Penceresi:** Ayrı açılır pencerede durum, FPS, koordinat, hedef HP/OCR adı ve olay akışı.
- **Uygulama İçi Modern Güncelleyici:** CMD penceresi açmadan, koyu tema içinde sürüm kontrolü, canlı indirme yüzdesi, SHA-256 doğrulama ve otomatik yeniden başlatma.

---

## Kurulum (Sadece İlk Sefer)

1. [**LULULU_Setup.exe** (108 KB)](https://github.com/Kraiser61/Alfa2-Metin2-LULULU-Bot/releases/download/runtime-v1/LULULU_Setup.exe) dosyasını indirip çalıştırın.  
   *(İlk açılışta Windows SmartScreen uyarısı çıkarsa **"Ek bilgi → Yine de çalıştır"** seçeneğine tıklayın.)*
2. Kurulum klasörünü seçip **Kurulumu Başlat** butonuna basın.
   - Gerekli tüm dosyalar ve en son sürüm GitHub üzerinden otomatik indirilir.
   - NVIDIA ekran kartı algılanırsa hızlandırma desteği otomatik kurulur.
   - Masaüstüne **LULULU** kısayolu oluşturulur.
3. Sonraki açılışlarda yalnızca masaüstündeki **LULULU** kısayoluna tıklamanız yeterlidir.
---

## Uygulama İçi Güncelleme

Kurulumu bir kez yaptıktan sonra yeni sürümler için tekrar kurulum yapmanız gerekmez:

1. Uygulama sağ alt köşesindeki **`Güncelle`** butonuna tıklayın.
2. Açılan koyu temalı pencerede **`Evet, Kontrol Et`** seçeneğine basın.
3. Yeni sürüm varsa sürüm notlarını görüp **`Evet, Yükle`** diyerek güncelleyin.
4. Paket indirilir (SHA-256 ile doğrulanır), uygulama kapanır, sadece kod dosyaları güncellenir ve uygulama otomatik olarak yeniden açılır.

> **Kişisel Verileriniz Korunur:** Güncelleme sırasında ayarlarınız (`config.json`), harita verileriniz (`maps/`), modelleriniz (`models/`) ve ekran görüntüleriniz (`captures/`) kesinlikle değiştirilmez. Önceki kod dosyalarının yedeği `logs/prev_version_backup` altında saklanır.

---

## Kısayollar ve Acil Durdurma

| Kısayol | İşlev |
|---|---|
| **`NumLock 7`** | Başlat / Devam Et *(NumLock açık olmalıdır)* |
| **`NumLock 8`** | Durdur ve Alarmı Sustur |
| **`NumLock 9`** | Sadece İzle Modu *(tıklama ve hareket yapmaz)* |
| **`NumLock 4`** | Sadece Çalan Alarmı Sustur |
| **Fareyi Sol Üst Köşeye `(0, 0)` Götürmek** | Anında Acil Durdurma (Failsafe) |

---

## Sistem Gereksinimleri

- **İşletim Sistemi:** Windows 10 veya Windows 11 (64-bit)
- **Bot-Kontrol OCR:** Windows Türkçe dil paketi önerilir
- **Donanım:** NVIDIA CUDA destekli ekran kartı (önerilen) veya standart çok çekirdekli CPU
- **İnternet:** İlk kurulum ve uygulama içi güncelleme kontrolü için

---

## Güvenlik ve Bot-Kontrol Politikası

Bu uygulama oyun içi bot-kontrol / CAPTCHA / doğrulama pencerelerini **asla otomatik çözmez, tıklamaz veya atlatmaz**. Doğrulama penceresi algılandığında tüm tuş ve fare girdilerini bırakır, otomasyonu duraklatır ve sesli alarm çalarak kontrolü kullanıcıya devreder.

---

## Sürüm Notları

### `v4.0.1`
- **Çevrimdışı Mağaza** (kendi pazar deposu) penceresi yanlış alarm vermeyecek şekilde düzeltildi (kapatma `[X]` butonu ayrımı).
- **Kızıl Orman / koyu arka plan** bot-kontrol algılaması güçlendirildi: `2×` merkez başlık OCR'ı, yumuşak kenar yedek eşiği ve güncel doğrulama başlıkları (`Oku yukarı çevir`, `Parçayı boşluğa kaydır`, `Farklı olan eşyaya tıkla`).
- **Num4 ile sessiz çözüm + otomatik devam:** Alarm çalarken `NumLock 4` sadece sesi susturur; doğrulamayı elle çözüp kapattıktan `3 sn` sonra bot otomatik olarak farma devam eder (iptal etmek için `NumLock 8`).

### `v4.0.0`
- **Genel** harita profili eklendi (`Genel | Sohan | Kızıl Orman`).
- Yürüyüş içi duvar/köşe takılma tespiti (koordinat öncelikli + görsel yedekli) ve sistematik kurtulma eklendi.
- Hasar sonrası donma koruması, tek-OCR hedef geçişi, dünya kara listesi kalıcılığı ve thread güvenliği iyileştirmeleri yapıldı.
- Performans optimizasyonları: boş karede ~17× daha hızlı HP kontrolü, sıfır-disk bellek-içi OCR aktarımı, yaklaşma aşamasında sıfır boşa GPU yükü, tek seferlik önizleme ölçekleme.
- CMD penceresi açmayan, canlı indirme yüzdeli modern koyu temalı uygulama içi güncelleyici eklendi.
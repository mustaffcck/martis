# MARTIS

Windows için Türkçe konuşan, Gemini destekli sesli yapay zekâ asistanı.
Siri gibi bilgisayarı sesle yönetir, ChatGPT gibi her konuda sohbet eder.

## Özellikler

- **Sesli konuşma:** Açıldığı andan itibaren dinler, Türkçe doğal bir sesle cevap verir.
- **Sözünü kesebilirsin:** Martis konuşurken araya girersen susar ve seni dinler.
- **Bilgisayar kontrolü:** Uygulama açma/kapatma, tarayıcıda sadece istenen sekmeyi kapatma,
  YouTube'da video açma, ses ve müzik kontrolü, klasör açma, ekran görüntüsü, hatırlatıcı, not.
- **Ekranı görür:** "Bu ne?", "Şu hatayı çöz", "Ekrandakini oku" gibi sorularda ekrana bakar.
- **İnternette arar:** Döviz, haber, maç skoru gibi güncel bilgileri bulur.
- **Hafıza:** Senin hakkında söylediklerini kalıcı olarak hatırlar.
- **Kişilik ayarı:** Kanka, resmi, esprili, kısa ve net, öğretmen ya da kendi yazdığın bir tarz.
- **Kendini geliştirir:** İstersen kendi kodunu düzenler (her değişiklik için onay ister, yedek alır).
- **Kayan baloncuk:** Her pencerenin üstünde duran, sürüklenebilen küçük bir Martis simgesi.
- **Hızlı:** Basit komutları yapay zekâya sormadan anında yapar; yoğun modelde otomatik olarak
  başka bir Gemini modeline geçer.

## Kurulum

1. [Python 3.10+](https://www.python.org/downloads/) kur. Kurulumda **"Add Python to PATH"** kutusunu işaretle.
2. Bu depoyu indir (Code → Download ZIP) ve bir klasöre çıkar.
3. `baslat.bat` dosyasına çift tıkla.
   - İlk açılışta gerekli paketler otomatik kurulur (birkaç dakika sürebilir).
   - Terminal her şeyi kontrol eder: internet, mikrofon, hoparlör, ses servisi, ekran, API anahtarı.
   - Her şey hazırsa Martis penceresi açılır.

### Gemini API anahtarı (ücretsiz)

İlk açılışta terminal anahtarı ister ve nasıl alınacağını adım adım anlatır:

1. <https://aistudio.google.com/apikey> adresine git, Google hesabınla giriş yap.
2. **Create API key** düğmesine bas.
3. Anahtarı kopyalayıp terminale yapıştır.

Anahtar sadece kendi bilgisayarında `gemini_key.txt` dosyasında saklanır ve GitHub'a yüklenmez.
Sonradan değiştirmek için Martis'e yeni anahtarı yazman yeterli.

## Kullanım

| Ne dersin | Ne yapar |
|---|---|
| "YouTube'u aç" / "YouTube'u kapat" | Siteyi açar / sadece o sekmeyi kapatır |
| "YouTube'da Tarkan aç" | İlk videoyu oynatır |
| "Spotify'ı aç", "Discord'u kapat" | Uygulamayı açar / kapatır |
| "Sesi kıs", "Sonraki şarkı" | Ses ve medya kontrolü |
| "Ekranda ne var?", "Bu hatayı çöz" | Ekrana bakıp cevaplar |
| "Bugün dolar kaç TL?" | İnternette arar |
| "Benimle kanka gibi konuş" | Kişiliğini değiştirir |
| "10 dakika sonra çayı hatırlat" | Sesli hatırlatıcı kurar |
| "Kendini kapat" | Martis'i kapatır |

- Pencerenin üstündeki **⚙** düğmesinden kişilik, hitap ve ses seçilir.
- **"Sürekli dinleme"** düğmesiyle "Martis" diye seslenme moduna geçilebilir.
- Pencereyi **X** ile kapatınca Martis arka planda baloncuk olarak çalışmaya devam eder.
  Tamamen kapatmak için baloncuğa sağ tıkla → **Martis'i kapat**.

## Dosyalar

| Dosya | Görevi |
|---|---|
| `baslat.bat` | Başlatıcı: kurulum, kontrol ve açılış |
| `kurulum.py` | Terminaldeki kurulum kontrolü ve API anahtarı |
| `asistan.py` | Beyin: ses tanıma, konuşma, Gemini, araçlar |
| `arayuz.py` | Pencere, 3D animasyon, baloncuk, ayarlar paneli |
| `requirements.txt` | Gerekli Python paketleri |

## Gereksinimler

- Windows 10 / 11
- İnternet bağlantısı (ses tanıma, konuşma sesi ve Gemini için)
- Mikrofon (yoksa yazarak da kullanılabilir)

## Lisans

[MIT](LICENSE)

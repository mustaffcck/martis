# -*- coding: utf-8 -*-
"""
MARTIS kurulum kontrolu (terminalde calisir).
Her seyi kontrol eder, eksik paketleri kurar, Gemini API anahtarini ister/dogrular.
Basariliysa 0, kritik hata varsa 1 ile cikar.
"""

import os
import sys
import time
import importlib
import subprocess

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.system("")  # Windows terminalinde renkleri ac
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
KLASOR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KLASOR)

Y, K, S, M, G, D = "\033[92m", "\033[91m", "\033[93m", "\033[95m", "\033[90m", "\033[0m"
ANAHTAR_SAYFASI = "https://aistudio.google.com/apikey"

PAKETLER = {  # import adi -> pip adi
    "google.genai": "google-genai", "speech_recognition": "SpeechRecognition", "pyaudio": "PyAudio",
    "edge_tts": "edge-tts", "pygame": "pygame", "pyttsx3": "pyttsx3", "PIL": "Pillow",
    "pyautogui": "pyautogui", "pyperclip": "pyperclip", "numpy": "numpy",
}

sonuclar = []


def baslik(metin):
    print(f"\n{M}{'━' * 58}\n  {metin}\n{'━' * 58}{D}")


def adim(ad, fonk, kritik=False):
    print(f"  {G}…{D} {ad:<34}", end="", flush=True)
    try:
        sonuc = fonk()
        tamam, detay = (sonuc if isinstance(sonuc, tuple) else (bool(sonuc), ""))
    except Exception as e:
        tamam, detay = False, str(e).splitlines()[0][:80]
    isaret = f"{Y}✔{D}" if tamam else (f"{K}✘{D}" if kritik else f"{S}!{D}")
    print(f"\r\033[K  {isaret} {ad:<34} {G}{detay}{D}")
    sonuclar.append((ad, tamam, kritik))
    return tamam


# ------------------------------------------------------------------ kontroller
def k_python():
    v = sys.version_info
    return v >= (3, 9), f"Python {v.major}.{v.minor}.{v.micro}"


def eksik_paketler():
    eksik = []
    for mod, pip_adi in PAKETLER.items():
        try:
            importlib.import_module(mod)
        except Exception:
            eksik.append(pip_adi)
    return eksik


def k_paketler():
    eksik = eksik_paketler()
    if not eksik:
        return True, f"{len(PAKETLER)} paket hazır"
    print(f"\n    {S}Eksik paketler kuruluyor: {', '.join(eksik)}{D}")
    subprocess.call([sys.executable, "-m", "pip", "install", "-q", *eksik])
    importlib.invalidate_caches()
    eksik = eksik_paketler()
    return (not eksik), ("kuruldu" if not eksik else "kurulamadı: " + ", ".join(eksik))


def k_internet():
    import urllib.request
    urllib.request.urlopen("https://www.google.com", timeout=6)
    return True, "bağlı"


def k_mikrofon():
    import pyaudio
    p = pyaudio.PyAudio()
    try:
        varsayilan = p.get_default_input_device_info()
        return True, varsayilan["name"][:40]
    except Exception:
        return False, "mikrofon bulunamadı (yazarak kullanabilirsin)"
    finally:
        p.terminate()


def k_hoparlor():
    import pygame
    pygame.mixer.init()
    pygame.mixer.quit()
    return True, "ses çıkışı hazır"


def k_ses_servisi():
    import asyncio
    import tempfile
    import edge_tts
    yol = os.path.join(tempfile.gettempdir(), "asistan_test.mp3")
    asyncio.run(edge_tts.Communicate("test", "tr-TR-EmelNeural").save(yol))
    ok = os.path.getsize(yol) > 0
    os.remove(yol)
    return ok, "Türkçe ses (Emel) hazır"


def k_ekran():
    from PIL import ImageGrab
    g = ImageGrab.grab(all_screens=True)
    return True, f"{g.size[0]}x{g.size[1]}"


# ------------------------------------------------------------------ API anahtari
def anahtar_talimati():
    print(f"""
  {S}Gemini API anahtarı gerekli (ücretsiz, kredi kartı gerekmez).{D}

  {M}Anahtarın yoksa adım adım:{D}
   {M}1{D}  Tarayıcıda şu sayfayı aç:  {Y}{ANAHTAR_SAYFASI}{D}
      (Sayfayı benim açmamı istersen sadece  a  yazıp Enter'a bas.)
   {M}2{D}  Google (Gmail) hesabınla giriş yap.
   {M}3{D}  İlk girişte çıkan kullanım şartlarını onayla.
   {M}4{D}  "Create API key" düğmesine bas. Proje sorarsa var olanı seç
      ya da yeni proje oluştur.
   {M}5{D}  "AIza..." ile başlayan anahtarın yanındaki kopyala simgesine bas.
   {M}6{D}  Buraya sağ tıklayarak (veya Ctrl+V) yapıştır ve Enter'a bas.
""")


def anahtar_iste():
    import asistan
    anahtar = asistan.api_anahtari()
    if anahtar:
        print(f"  {G}…{D} Kayıtlı API anahtarı kontrol ediliyor", end="", flush=True)
        hata = asistan.anahtari_dogrula(anahtar)
        if not hata:
            print(f"\r\033[K  {Y}✔{D} {'Gemini API anahtarı':<34} {G}geçerli ({gizle(anahtar)}){D}")
            sonuclar.append(("API", True, False))
            return True
        print(f"\r\033[K  {K}✘{D} {'Gemini API anahtarı':<34} {K}kayıtlı anahtar çalışmıyor{D}")
    else:
        print(f"  {S}!{D} {'Gemini API anahtarı':<34} {G}henüz girilmemiş{D}")

    anahtar_talimati()
    while True:
        try:
            girdi = input(f"  {M}API anahtarını yapıştır{D} (geçmek için boş bırak): ").strip()
        except (EOFError, KeyboardInterrupt):
            girdi = ""
        if girdi.lower() == "a":
            import webbrowser
            webbrowser.open(ANAHTAR_SAYFASI)
            print(f"  {G}Sayfa tarayıcıda açıldı. Anahtarı kopyalayınca buraya yapıştır.{D}")
            continue
        if not girdi:
            print(f"  {S}! Anahtarsız devam ediliyor: sadece temel komutlar çalışır.{D}")
            sonuclar.append(("API", False, False))
            return False
        girdi = girdi.strip('"\' ')
        print(f"  {G}… kontrol ediliyor{D}", end="", flush=True)
        hata = asistan.anahtari_dogrula(girdi)
        if hata:
            print(f"\r\033[K  {K}✘ {hata}{D}")
            continue
        asistan.anahtari_kaydet(girdi)
        print(f"\r\033[K  {Y}✔ Anahtar geçerli ve kaydedildi ({gizle(girdi)}). Bir daha sorulmayacak.{D}")
        sonuclar.append(("API", True, False))
        return True


def gizle(a):
    return a[:4] + "…" + a[-4:] if len(a) > 10 else "****"


# ------------------------------------------------------------------ ana
def main():
    baslik("MARTIS  •  Kurulum kontrolü")
    adim("Python", k_python, kritik=True)
    if not adim("Gerekli paketler", k_paketler, kritik=True):
        return 1
    internet = adim("İnternet bağlantısı", k_internet, kritik=True)
    adim("Mikrofon", k_mikrofon)
    adim("Hoparlör", k_hoparlor)
    if internet:
        adim("Ses servisi", k_ses_servisi)
    adim("Ekranı görme", k_ekran)
    if internet:
        anahtar_iste()

    kritik_hata = [a for a, ok, kr in sonuclar if kr and not ok]
    uyari = [a for a, ok, kr in sonuclar if not kr and not ok]
    print()
    if kritik_hata:
        print(f"  {K}✘ Kurulum tamamlanamadı: {', '.join(kritik_hata)}{D}")
        if "İnternet bağlantısı" in kritik_hata:
            print(f"    {G}Asistanın çalışması için internet gerekli.{D}")
        return 1
    if uyari:
        print(f"  {S}! Uyarılarla hazır ({len(uyari)} uyarı). Asistan açılıyor...{D}")
    else:
        print(f"  {Y}✔ Her şey hazır! Asistan penceresi açılıyor...{D}")
    time.sleep(1.2)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(1)

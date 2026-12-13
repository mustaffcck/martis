# -*- coding: utf-8 -*-
"""
MARTIS - Gemini destekli Turkce sesli asistan
------------------------------------------------
- "asistan" diye seslen, sonra komutunu soyle (or: "asistan chrome'u ac").
- Uygulama acar/kapatir, Google'da arar, YouTube'da calar, ses ayarlar,
  ekran goruntusu alir, not tutar, hatirlatici kurar, hava durumu soyler,
  ve her turlu soruyu Gemini ile cevaplar.
- Gemini'ye ulasilamazsa basit komutlar yine de calisir.
"""

import os
import re
import sys
import json
import time
import ctypes
import ctypes.wintypes
import asyncio
import difflib
import datetime
import tempfile
import threading
import subprocess
import webbrowser
import urllib.parse
import urllib.request

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

KLASOR = os.path.dirname(os.path.abspath(__file__))
for _akis in (sys.stdout, sys.stderr):  # Turkce karakter/emoji yazdirirken cokmesin
    try:
        _akis.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# ------------------------------------------------------------------ AYARLAR
# Ayarlar ayarlar.json dosyasinda saklanir; asistan "ayar_degistir" araciyla kendisi de degistirebilir.
AYAR_DOSYASI = os.path.join(KLASOR, "ayarlar.json")
VARSAYILAN_AYARLAR = {
    "model": "otomatik",                  # otomatik: hesabinda calisan en iyi modeli kendisi secer
    "ses": "tr-TR-EmelNeural",            # erkek ses: tr-TR-AhmetNeural
    "uyandirma_gerekli": False,           # False: acildigi andan itibaren her soyledigini dinler
    "uyandirma_kelimeleri": ["martis", "hey martis", "martıs", "martı", "asistan"],
    "kisilik": "",                        # nasil konussun / davransin (serbest metin)
    "hitap": "",                          # kullaniciya nasil seslensin
    "soz_kesme": True,                    # konusurken araya girilince susup dinlesin
}
AYAR_DEGISKENLERI = {"model": "MODEL", "ses": "SES", "uyandirma_gerekli": "UYANDIRMA_GEREKLI",
                     "uyandirma_kelimeleri": "UYANDIRMA_KELIMELERI"}


def ayarlari_yukle():
    ayar = dict(VARSAYILAN_AYARLAR)
    try:
        with open(AYAR_DOSYASI, encoding="utf-8") as f:
            ayar.update(json.load(f))
    except Exception:
        pass
    return ayar


def ayarlari_kaydet():
    # sadece varsayilandan farkli ayarlari yaz ki varsayilan guncellemeleri etkili olsun
    farkli = {k: v for k, v in AYAR.items() if VARSAYILAN_AYARLAR.get(k) != v}
    with open(AYAR_DOSYASI, "w", encoding="utf-8") as f:
        json.dump(farkli, f, ensure_ascii=False, indent=2)


AYAR = ayarlari_yukle()
MODEL = os.environ.get("GEMINI_MODEL") or AYAR["model"]
AKTIF_MODEL = None if MODEL == "otomatik" else MODEL  # o an gercekten kullanilan model

# Otomatik secimde denenecek sira (hizli ve zeki olanlar once). Hesapta olmayanlar atlanir.
# "lite" modeller 1-4 sn'de cevap veriyor; buyuk flash modeller yogunlukta 60 sn+ takilabiliyor.
TERCIH_EDILEN_MODELLER = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash",
                          "gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.7-flash",
                          "gemini-2.5-flash-lite", "gemini-2.0-flash"]
ISTEK_ZAMAN_ASIMI_MS = 20_000   # bir model bu sureden uzun takilirsa siradakine gecilir
ISTENMEYEN_MODEL = ["image", "tts", "embedding", "audio", "live", "banana", "omni", "8b", "vision"]
SES = AYAR["ses"]
UYANDIRMA_GEREKLI = bool(AYAR["uyandirma_gerekli"])
UYANDIRMA_KELIMELERI = list(AYAR["uyandirma_kelimeleri"])
CIKIS_KALIBI = re.compile(r"^(?:(?:martis|martı|asistan)['’]?\w*\s+)?(?:kendini\s+kapat|kapat\s+kendini|kapan"
                          r"|kendini\s+kapa|programı\s+kapat|çıkış\s+yap|görüşürüz)\b"
                          r"|^(?:martis|martı|asistan)['’]?[iıyuü]*\s+kapat$")


# ------------------------------------------------------------------ YARDIMCI
def kucuk(metin: str) -> str:
    """Turkce dogru kucuk harf."""
    return metin.replace("I", "ı").replace("İ", "i").lower()


def sade(metin: str) -> str:
    """Eslestirme icin Turkce karakterleri sadelestirir."""
    tablo = str.maketrans("ıiğüşöçâ", "iigusoca")
    return re.sub(r"[^a-z0-9 ]", "", kucuk(metin).translate(tablo)).strip()


def api_anahtari():
    dosya = os.path.join(KLASOR, "gemini_key.txt")
    if os.path.exists(dosya):
        with open(dosya, encoding="utf-8") as f:
            anahtar = f.read().strip()
            if anahtar:
                return anahtar
    anahtar = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    return anahtar.strip() if anahtar else None


def anahtari_kaydet(anahtar: str):
    with open(os.path.join(KLASOR, "gemini_key.txt"), "w", encoding="utf-8") as f:
        f.write(anahtar.strip())


def anahtari_dogrula(anahtar: str):
    """None = gecerli (veya internet yok, sonra denenir); metin = gecersiz anahtar hatasi."""
    try:
        from google import genai
        istemci = genai.Client(api_key=anahtar)  # referansi tut, yoksa erken kapanir
        next(iter(istemci.models.list()))  # anahtari dogrular (diger projedeki gibi)
        return None
    except Exception as e:
        h = str(e)
        if any(x in h for x in ["API_KEY_INVALID", "API key not valid", "PERMISSION_DENIED", "401", "403", "400"]):
            return "Bu anahtar geçersiz görünüyor. Doğru kopyaladığından emin olup tekrar dene."
        print(f"[!] Anahtar kontrol edilemedi (internet?): {h}")
        return None


def anahtar_hazirla():
    """Kayitli anahtari kontrol eder; yoksa/gecersizse kullanicidan ister."""
    anahtar = api_anahtari()
    hata = None
    if anahtar and os.environ.get("ASISTAN_KONTROL_EDILDI"):
        return anahtar  # baslat.bat zaten terminalde dogruladi
    if anahtar:
        hata = anahtari_dogrula(anahtar)
        if not hata:
            return anahtar
        hata = "Kayıtlı API anahtarı artık çalışmıyor. Yeni bir anahtar gir."

    if ui is None:  # konsol modu
        print("\nGemini API anahtari gerekli (ucretsiz): https://aistudio.google.com/apikey")
        print(" 1) Linke git, Google hesabinla giris yap\n 2) 'Create API key' bas\n 3) Anahtari kopyala, buraya yapistir")
        while True:
            anahtar = input("API anahtari (bos = gec): ").strip()
            if not anahtar:
                return None
            hata = anahtari_dogrula(anahtar)
            if not hata:
                anahtari_kaydet(anahtar)
                return anahtar
            print(hata)

    konusmaci.soyle("Merhaba! Çalışabilmem için ücretsiz bir Gemini API anahtarına ihtiyacım var. "
                    "Ekrandaki adımları takip ederek bir dakikada alabilirsin.")
    while True:
        anahtar = ui.anahtar_iste(hata)
        if not anahtar:
            return None
        ui.anahtar_kontrol_ediliyor()
        hata = anahtari_dogrula(anahtar)
        if not hata:
            anahtari_kaydet(anahtar)
            ui.mesaj("sistem", "API anahtarı kaydedildi ✓")
            return anahtar


# ------------------------------------------------------------------ KONUSMA (TTS)
class Konusmaci:
    def __init__(self):
        self.edge = None
        self.yedek = None
        try:
            import edge_tts  # noqa
            import pygame
            pygame.mixer.init()
            self.edge = True
        except Exception as e:
            print(f"[!] edge-tts/pygame kullanilamiyor ({e}), pyttsx3 deneniyor.")
            self._yedek_hazirla()

    def _yedek_hazirla(self):
        try:
            import pyttsx3
            self.yedek = pyttsx3.init()
            for v in self.yedek.getProperty("voices"):
                if "turk" in v.name.lower() or "tr" in v.id.lower():
                    self.yedek.setProperty("voice", v.id)
                    break
        except Exception:
            self.yedek = None

    _kilit = threading.Lock()

    def soyle(self, metin: str, ekrana: str = None, kesilebilir: bool = False):
        """metin: sesli okunacak; ekrana: sohbette gosterilecek (verilmezse metin).
        kesilebilir: kullanici araya girerse susar ve soyledigini (metin olarak) dondurur."""
        if not metin:
            return None
        metin = re.sub(r"[*#`_>|]", "", metin)  # markdown temizle
        print(f"\n🤖 Asistan: {ekrana or metin}\n")
        with self._kilit:
            if ui:
                ui.mesaj("asistan", ekrana or metin)
                ui.durum("speaking")
            try:
                if self.edge:
                    try:
                        return self._edge_soyle(metin, kesilebilir)
                    except Exception as e:
                        print(f"[!] Online ses hatasi: {e}")
                        if not self.yedek:
                            self._yedek_hazirla()
                if self.yedek:
                    if ui:
                        ui.konusma_zarfi(None, 0.03, time.time())
                    self.yedek.say(metin)
                    self.yedek.runAndWait()
            finally:
                if ui:
                    ui.durum("idle")

    def _edge_soyle(self, metin, kesilebilir=False):
        import edge_tts
        import pygame
        yol = os.path.join(tempfile.gettempdir(), f"asistan_{int(time.time()*1000)}.mp3")
        asyncio.run(edge_tts.Communicate(metin, SES).save(yol))
        ses, zarf, adim = None, None, 0.03
        try:
            # Sesi bellege al ve kurenin hareketi icin ses seviyesi zarfini cikar
            import numpy as np
            ses = pygame.mixer.Sound(yol)
            dizi = pygame.sndarray.array(ses).astype(np.float32)
            if dizi.ndim > 1:
                dizi = dizi.mean(axis=1)
            pencere = max(1, int(pygame.mixer.get_init()[0] * adim))
            n = len(dizi) // pencere
            rms = np.sqrt((dizi[: n * pencere].reshape(n, pencere) ** 2).mean(axis=1))
            zarf = np.clip(rms / (np.percentile(rms, 95) or 1), 0, 1)
        except Exception:
            ses = None
        izleyici = None
        if (kesilebilir and AYAR.get("soz_kesme") and dinleyici is not None
                and dinleyici.sesli and not dinleyici.mesgul and not (ui and ui.mikrofon_kapali)):
            izleyici = SozKesmeIzleyici(dinleyici)
        if ses is not None:
            kanal = ses.play()
            if ui:
                ui.konusma_zarfi(zarf, adim, time.time())
            if izleyici:
                izleyici.start()
            while kanal.get_busy():
                if izleyici and izleyici.kesildi.is_set():
                    kanal.stop()
                    break
                time.sleep(0.03)
        else:
            if ui:
                ui.konusma_zarfi(None, adim, time.time())
            pygame.mixer.music.load(yol)
            pygame.mixer.music.play()
            if izleyici:
                izleyici.start()
            while pygame.mixer.music.get_busy():
                if izleyici and izleyici.kesildi.is_set():
                    pygame.mixer.music.stop()
                    break
                time.sleep(0.05)
            pygame.mixer.music.unload()
        try:
            os.remove(yol)
        except OSError:
            pass
        return izleyici.bitir() if izleyici else None


class SozKesmeIzleyici(threading.Thread):
    """Asistan konusurken mikrofonu dinler; kullanici konusmaya baslarsa asistani susturur
    ve kullanicinin cumlesini (basi kesilmeden) kaydedip yaziya cevirir."""

    def __init__(self, d):
        super().__init__(daemon=True)
        self.d = d
        self.dur = threading.Event()
        self.kesildi = threading.Event()
        self.metin = None

    def run(self):
        import collections
        import numpy as np
        d = self.d
        d.mesgul = True
        try:
            k = d.kaynak
            parca, hiz, genislik = k.CHUNK, k.SAMPLE_RATE, k.SAMPLE_WIDTH
            sn = parca / hiz
            rms = lambda v: float(np.sqrt((np.frombuffer(v, dtype=np.int16).astype(np.float32) ** 2).mean() or 0))
            esik_temel = max(300.0, d.tanima.energy_threshold)
            onceki = collections.deque(maxlen=max(1, int(0.6 / sn)))
            yanki, yuksek, bas = [], 0, time.time()
            gerekli = max(2, int(0.32 / sn))   # ~0.3 sn surekli ses = gercek konusma
            while not self.dur.is_set():
                v = k.stream.read(parca)
                seviye = rms(v)
                onceki.append(v)
                if time.time() - bas < 0.4:     # hoparlorden mikrofona gelen yankiyi olc
                    yanki.append(seviye)
                    continue
                esik = max(esik_temel * 2.5, (sum(yanki) / len(yanki)) * 2.2 if yanki else 0)
                yuksek = yuksek + 1 if seviye > esik else max(0, yuksek - 1)
                if yuksek >= gerekli:
                    break
            else:
                return
            # --- kullanici araya girdi: asistan sussun, cumlenin tamamini kaydet
            self.kesildi.set()
            if ui:
                ui.durum("listening")
            kareler = list(onceki)
            sessiz, toplam = 0.0, 0.0
            sessiz_esik = esik_temel * 1.3
            while sessiz < 0.9 and toplam < 12:
                v = k.stream.read(parca)
                kareler.append(v)
                toplam += sn
                sessiz = sessiz + sn if rms(v) < sessiz_esik else 0.0
            if ui:
                ui.durum("taniyor")
            ses = d.sr.AudioData(b"".join(kareler), hiz, genislik)
            try:
                self.metin = d.tanima.recognize_google(ses, language="tr-TR")
                print(f"🗣  Sen (araya girdi): {self.metin}")
            except Exception:
                self.metin = None
        except Exception as e:
            print(f"[!] Soz kesme izleyici hatasi: {e}")
        finally:
            d.mesgul = False

    def bitir(self):
        if not self.kesildi.is_set():
            self.dur.set()
            self.join(timeout=1.5)
            return None
        self.join(timeout=20)
        return self.metin


# ------------------------------------------------------------------ DINLEME (STT)
class Dinleyici:
    def __init__(self):
        self.sr = None
        self.mikrofon = None
        self.mesgul = False      # mikrofon akisi su an okunuyor mu
        try:
            import speech_recognition as sr
            self.sr = sr
            self.tanima = sr.Recognizer()
            self.tanima.dynamic_energy_threshold = True
            self.tanima.pause_threshold = 0.8
            self.mikrofon = sr.Microphone()
            self.kaynak = self.mikrofon.__enter__()   # akisi acik tut
            self._seviye_olcer_tak()
            print("🎙  Ortam gurultusu olculuyor, sessiz ol...")
            self.tanima.adjust_for_ambient_noise(self.kaynak, duration=1.5)
        except Exception as e:
            print(f"[!] Mikrofon kullanilamiyor ({e}). Yazili moda geciliyor.")
            self.mikrofon = None

    def _seviye_olcer_tak(self):
        """Mikrofondan okunan her parcanin ses seviyesini arayuze iletir."""
        try:
            import numpy as np
        except ImportError:
            return
        akis = self.kaynak.stream
        asil_oku = akis.read

        def oku(boyut):
            veri = asil_oku(boyut)
            if ui:
                ornek = np.frombuffer(veri, dtype=np.int16).astype(np.float32)
                if len(ornek):
                    ui.mikrofon_seviyesi = min(1.0, float(np.sqrt((ornek ** 2).mean())) / 4000)
            return veri
        akis.read = oku

    @property
    def sesli(self):
        return self.mikrofon is not None

    def dinle(self, zaman_asimi=None, sure_limiti=10, gorunur=False):
        if not self.sesli:
            if ui:
                return ""
            try:
                return input("⌨  Sen: ").strip()
            except EOFError:
                return "kapan"
        sr = self.sr
        if gorunur and ui:
            ui.durum("listening")
        self.mesgul = True
        try:
            ses = self.tanima.listen(self.kaynak, timeout=zaman_asimi, phrase_time_limit=sure_limiti)
            if gorunur and ui:
                ui.durum("taniyor")
            metin = self.tanima.recognize_google(ses, language="tr-TR")
            print(f"🗣  Sen: {metin}")
            return metin
        except (sr.WaitTimeoutError, sr.UnknownValueError):
            return ""
        except sr.RequestError as e:
            print(f"[!] Ses tanima servisine ulasilamadi: {e}")
            time.sleep(2)
            return ""
        finally:
            self.mesgul = False
            if gorunur and ui:
                ui.durum("idle")


konusmaci: Konusmaci = None
dinleyici: Dinleyici = None
ui = None  # gorsel arayuz (arayuz.Arayuz)


# ================================================================== ARACLAR
# Asagidaki fonksiyonlar Gemini'ye "arac" olarak verilir; Gemini gerektiginde
# kendisi cagirir. Docstring'ler Gemini'nin ne zaman kullanacagini anlamasi icin.

UYGULAMALAR = {
    "chrome": "chrome", "google chrome": "chrome", "tarayıcı": "chrome",
    "edge": "msedge", "firefox": "firefox", "opera": "opera",
    "not defteri": "notepad", "notepad": "notepad",
    "hesap makinesi": "calc", "hesap makinası": "calc",
    "paint": "mspaint", "dosya gezgini": "explorer", "dosyalar": "explorer",
    "komut istemi": "cmd", "cmd": "cmd", "terminal": "wt", "powershell": "powershell",
    "görev yöneticisi": "taskmgr", "denetim masası": "control",
    "ayarlar": "ms-settings:", "kamera": "microsoft.windows.camera:",
    "word": "winword", "excel": "excel", "powerpoint": "powerpnt",
    "spotify": "spotify:", "discord": "discord", "steam": "steam://open/main",
    "visual studio code": "code", "vs code": "code", "vscode": "code",
    "whatsapp": "whatsapp:", "mağaza": "ms-windows-store:", "saat": "ms-clock:",
}

ISLEM_ADLARI = {
    "chrome": "chrome.exe", "edge": "msedge.exe", "firefox": "firefox.exe", "opera": "opera.exe",
    "brave": "brave.exe", "opera gx": "opera.exe", "vivaldi": "vivaldi.exe",
    "not defteri": "notepad.exe", "notepad": "notepad.exe", "hesap makinesi": "CalculatorApp.exe",
    "paint": "mspaint.exe", "word": "WINWORD.EXE", "excel": "EXCEL.EXE", "powerpoint": "POWERPNT.EXE",
    "spotify": "Spotify.exe", "discord": "Discord.exe", "steam": "steam.exe",
    "visual studio code": "Code.exe", "vs code": "Code.exe", "vscode": "Code.exe",
    "whatsapp": "WhatsApp.exe", "görev yöneticisi": "Taskmgr.exe", "cmd": "cmd.exe",
}

_kisayol_onbellek = None


def _kisayollar():
    global _kisayol_onbellek
    if _kisayol_onbellek is not None:
        return _kisayol_onbellek
    klasorler = [
        os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs"),
        os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
        os.path.join(os.path.expanduser("~"), "Desktop"),
        os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop"),
    ]
    sonuc = {}
    for kl in klasorler:
        for kok, _, dosyalar in os.walk(kl):
            for d in dosyalar:
                if d.lower().endswith((".lnk", ".url")) and "uninstall" not in d.lower() and "kaldır" not in d.lower():
                    sonuc.setdefault(sade(os.path.splitext(d)[0]), os.path.join(kok, d))
    _kisayol_onbellek = sonuc
    return sonuc


def uygulama_ac(uygulama_adi: str) -> str:
    """Bilgisayarda bir uygulamayi/programi/oyunu acar. Ornek: chrome, spotify, not defteri, discord, valorant.

    Args:
        uygulama_adi: Acilacak uygulamanin adi.
    """
    ad = kucuk(uygulama_adi).strip(" .'\"")
    if ad not in UYGULAMALAR:
        # "chrome'u", "spotify'ı" gibi ekleri at
        ad = re.sub(r"['’](yı|yi|yu|yü|ı|i|u|ü|nı|ni|nu|nü)$", "", ad)
    komut = UYGULAMALAR.get(ad)
    if komut:
        try:
            if ":" in komut:
                os.startfile(komut)
            else:
                subprocess.Popen(f'start "" {komut}', shell=True)
            return f"{uygulama_adi} açıldı."
        except Exception:
            pass
    # Baslat menusu ve masaustu kisayollarinda ara
    kisayollar = _kisayollar()
    hedef = sade(ad)
    adaylar = [k for k in kisayollar if hedef and (hedef in k or k in hedef)]
    if not adaylar:
        adaylar = difflib.get_close_matches(hedef, list(kisayollar), n=1, cutoff=0.6)
    if adaylar:
        en_iyi = min(adaylar, key=lambda k: abs(len(k) - len(hedef)))
        os.startfile(kisayollar[en_iyi])
        return f"{os.path.splitext(os.path.basename(kisayollar[en_iyi]))[0]} açıldı."
    try:
        subprocess.Popen(f'start "" "{ad}"', shell=True)
        return f"{uygulama_adi} açılmaya çalışıldı."
    except Exception:
        return f"{uygulama_adi} bulunamadı."


TARAYICILAR = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}


def _pencereler():
    """Gorunur ust pencereler: [(hwnd, baslik, exe)]"""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    sonuc = []

    def geri(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):   # 4 = GW_OWNER
            return True
        uzunluk = user32.GetWindowTextLengthW(hwnd)
        if uzunluk == 0:
            return True
        tampon = ctypes.create_unicode_buffer(uzunluk + 1)
        user32.GetWindowTextW(hwnd, tampon, uzunluk + 1)
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        h = kernel32.OpenProcess(0x1000, False, pid.value)
        if h:
            yol = ctypes.create_unicode_buffer(512)
            boyut = ctypes.wintypes.DWORD(512)
            if kernel32.QueryFullProcessImageNameW(h, 0, yol, ctypes.byref(boyut)):
                exe = os.path.basename(yol.value).lower()
            kernel32.CloseHandle(h)
        if pid.value != os.getpid() and exe not in ("textinputhost.exe", "applicationframehost.exe", "") and tampon.value != "Program Manager":
            sonuc.append((hwnd, tampon.value, exe))
        return True

    PROTO = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
    user32.EnumWindows(PROTO(geri), 0)
    return sonuc


def acik_pencereler() -> str:
    """Bilgisayarda su an acik olan pencereleri (baslik ve program) listeler.
    Bir seyi kapatmadan veya bir pencereye gecmeden ONCE mutlaka bununla kontrol et."""
    satirlar = [f"- [{exe}] {baslik}" for _, baslik, exe in _pencereler()]
    return "Açık pencereler:\n" + "\n".join(satirlar) if satirlar else "Açık pencere yok."


def _one_getir(hwnd):
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                      # SW_RESTORE
    user32.keybd_event(0x12, 0, 0, 0)                   # Alt: odak kisitini asmak icin
    user32.SetForegroundWindow(hwnd)
    user32.keybd_event(0x12, 0, 2, 0)
    time.sleep(0.25)
    return user32.GetForegroundWindow() == hwnd


def pencere_kapat(baslik_parcasi: str) -> str:
    """Basliginda verilen yazi gecen pencereyi/sekmeyi kapatir. Bir site acik sekmede ise
    (or. YouTube, Instagram) TARAYICININ TAMAMINI DEGIL sadece o sekmeyi kapatir.
    Diger pencereler (or. bir klasor, bir belge) nazikce kapatilir.

    Args:
        baslik_parcasi: Pencere/sekme basliginda gecen yazi, or. 'YouTube', 'Belgeler'.
    """
    aranan = sade(baslik_parcasi)
    eslesen = [(h, b, e) for h, b, e in _pencereler() if aranan and aranan in sade(b)]
    if not eslesen:
        return (f"Başlığında '{baslik_parcasi}' geçen açık bir pencere/sekme bulamadım. "
                "Sekme tarayıcıda arka plandaysa önce onu öne getirmen gerekebilir.")
    kapatilan = []
    for hwnd, baslik, exe in eslesen:
        if exe in TARAYICILAR:
            if _one_getir(hwnd):
                user32 = ctypes.windll.user32
                user32.keybd_event(0x11, 0, 0, 0); user32.keybd_event(0x57, 0, 0, 0)   # Ctrl+W
                user32.keybd_event(0x57, 0, 2, 0); user32.keybd_event(0x11, 0, 2, 0)
                kapatilan.append(f"{exe.replace('.exe', '')} içindeki '{baslik}' sekmesi")
        else:
            ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)                     # WM_CLOSE
            kapatilan.append(f"'{baslik}' penceresi")
    return ("Kapatıldı: " + ", ".join(kapatilan)) if kapatilan else "Pencereyi öne getiremediğim için kapatamadım."


def uygulama_kapat(uygulama_adi: str) -> str:
    """Bir PROGRAMIN TAMAMINI kapatir (or. spotify, discord, not defteri, tum chrome).
    Sadece bir site/sekme kapatilacaksa bunu DEGIL pencere_kapat'i kullan.

    Args:
        uygulama_adi: Kapatilacak uygulamanin adi.
    """
    ad = kucuk(uygulama_adi).strip()
    exe = ISLEM_ADLARI.get(ad) or (sade(ad).replace(" ", "") + ".exe")
    r = subprocess.run(["taskkill", "/IM", exe, "/F"], capture_output=True, text=True)
    if r.returncode == 0:
        return f"{uygulama_adi} kapatıldı."
    # program adi degil de pencere basligi olabilir (or. bir klasor ya da site)
    sonuc = pencere_kapat(uygulama_adi)
    return sonuc if sonuc.startswith("Kapatıldı") else f"{uygulama_adi} adında çalışan bir program ya da pencere bulamadım."


def kendimi_kapat() -> str:
    """Martis'i (bu asistani) tamamen kapatir. Kullanici 'kendini kapat', 'kapan' derse kullan."""
    def yap():
        time.sleep(2.5)
        os._exit(0)
    threading.Thread(target=yap, daemon=True).start()
    return "Kapanıyorum."


def web_ara(sorgu: str) -> str:
    """Google'da arama yapar ve sonuclari tarayicida acar.

    Args:
        sorgu: Aranacak sey.
    """
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(sorgu))
    return f"Google'da '{sorgu}' arandı."


def youtube_oynat(sorgu: str) -> str:
    """YouTube'da bir video/sarki arar ve ilk sonucu oynatir.

    Args:
        sorgu: Video veya sarki adi.
    """
    arama = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(sorgu)
    try:
        istek = urllib.request.Request(arama, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "tr"})
        html = urllib.request.urlopen(istek, timeout=8).read().decode("utf-8", "ignore")
        m = re.search(r'"videoId":"([\w-]{11})"', html)
        if m:
            webbrowser.open(f"https://www.youtube.com/watch?v={m.group(1)}")
            return f"YouTube'da '{sorgu}' oynatılıyor."
    except Exception:
        pass
    webbrowser.open(arama)
    return f"YouTube'da '{sorgu}' arandı."


def site_ac(adres: str) -> str:
    """Bir web sitesini tarayicida acar. Ornek: instagram.com, twitter, netflix.

    Args:
        adres: Sitenin adi veya adresi.
    """
    adres = adres.strip().lower().replace(" ", "")
    if not adres.startswith("http"):
        if "." not in adres:
            adres += ".com"
        adres = "https://" + adres
    webbrowser.open(adres)
    return f"{adres} açıldı."


def klasor_ac(klasor: str) -> str:
    """Bir klasoru acar: indirilenler, belgeler, masaustu, resimler, muzik, videolar.

    Args:
        klasor: Klasor adi.
    """
    ev = os.path.expanduser("~")
    harita = {"indir": "Downloads", "belge": "Documents", "masa": "Desktop",
              "resim": "Pictures", "foto": "Pictures", "müzik": "Music", "video": "Videos"}
    for anahtar, ad in harita.items():
        if anahtar in kucuk(klasor):
            os.startfile(os.path.join(ev, ad))
            return f"{klasor} klasörü açıldı."
    if os.path.isdir(klasor):
        os.startfile(klasor)
        return "Klasör açıldı."
    return "Klasör bulunamadı."


def _tus(vk: int, kez: int = 1):
    for _ in range(kez):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
        time.sleep(0.01)


def ses_kontrol(islem: str, miktar: int = 10) -> str:
    """Bilgisayarin sesini ayarlar.

    Args:
        islem: 'artir', 'azalt', 'sessiz' (ac/kapa) veya 'ayarla' (miktar = yuzde seviye).
        miktar: Artir/azalt icin yuzde miktar, ayarla icin hedef yuzde (0-100).
    """
    islem = kucuk(islem)
    if "art" in islem or "aç" in islem or "yüksel" in islem:
        _tus(0xAF, max(1, miktar // 2)); return "Ses artırıldı."
    if "azal" in islem or "kıs" in islem or "düşür" in islem:
        _tus(0xAE, max(1, miktar // 2)); return "Ses azaltıldı."
    if "sessiz" in islem or "kapat" in islem:
        _tus(0xAD); return "Ses kapatıldı veya açıldı."
    if "ayarla" in islem:
        _tus(0xAE, 50); _tus(0xAF, max(0, min(100, miktar)) // 2)
        return f"Ses yüzde {miktar} yapıldı."
    return "Ses işlemi anlaşılamadı."


def medya_kontrol(islem: str) -> str:
    """Calan muzik/videoyu kontrol eder.

    Args:
        islem: 'oynat', 'durdur', 'sonraki' veya 'önceki'.
    """
    islem = kucuk(islem)
    if "sonra" in islem or "geç" in islem:
        _tus(0xB0); return "Sonraki parçaya geçildi."
    if "önce" in islem:
        _tus(0xB1); return "Önceki parçaya dönüldü."
    _tus(0xB3); return "Oynat/duraklat yapıldı."


def saat_tarih() -> str:
    """Su anki saati, tarihi ve gunu verir."""
    gunler = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
    aylar = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
             "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
    s = datetime.datetime.now()
    return f"Saat {s:%H:%M}, {s.day} {aylar[s.month-1]} {s.year}, {gunler[s.weekday()]}."


def hava_durumu(sehir: str) -> str:
    """Bir sehrin anlik hava durumunu verir.

    Args:
        sehir: Sehir adi, ornek: Istanbul.
    """
    try:
        url = f"https://wttr.in/{urllib.parse.quote(sehir)}?format=j1&lang=tr"
        veri = json.loads(urllib.request.urlopen(url, timeout=8).read().decode())
        su_an = veri["current_condition"][0]
        aciklama = (su_an.get("lang_tr") or su_an["weatherDesc"])[0]["value"]
        return f"{sehir}: {su_an['temp_C']} derece, {aciklama}, hissedilen {su_an['FeelsLikeC']} derece, nem yüzde {su_an['humidity']}."
    except Exception:
        return "Hava durumu bilgisine ulaşılamadı."


def ekran_goruntusu() -> str:
    """Ekranin goruntusunu alir ve Resimler klasorune kaydeder."""
    try:
        from PIL import ImageGrab
        klasor = os.path.join(os.path.expanduser("~"), "Pictures", "Martis")
        os.makedirs(klasor, exist_ok=True)
        yol = os.path.join(klasor, f"ekran_{datetime.datetime.now():%Y%m%d_%H%M%S}.png")
        ImageGrab.grab(all_screens=True).save(yol)
        return f"Ekran görüntüsü kaydedildi: {yol}"
    except Exception as e:
        return f"Ekran görüntüsü alınamadı: {e}"


gemini_client = None  # Beyin baslayinca doldurulur


def _ekrani_yakala(sadece_aktif_pencere: bool = False):
    from PIL import ImageGrab
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # yuksek DPI ekranlarda dogru koordinat
    except Exception:
        pass
    if sadece_aktif_pencere:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        r = ctypes.wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
        if r.right - r.left > 50 and r.bottom - r.top > 50:
            return ImageGrab.grab(bbox=(r.left, r.top, r.right, r.bottom), all_screens=True)
    return ImageGrab.grab(all_screens=True)


def ekrana_bak(soru: str, sadece_aktif_pencere: bool = False) -> str:
    """Bilgisayarin ekranini gorur. Kullanici ekranda ne oldugunu sorarsa, ekrandaki yaziyi
    okumani isterse, bir hatayi/kodu/resmi/videoyu/soruyu yorumlamani isterse bunu kullan.
    Ornek: 'ekranda ne var', 'bunu oku', 'bu hata ne demek', 'bu soruyu coz', 'su an ne izliyorum'.

    Args:
        soru: Ekranla ilgili cevaplanacak soru veya yapilacak is (or. 'ekrandaki yaziyi oku').
        sadece_aktif_pencere: True ise sadece onde olan pencereye bakar, False ise tum ekrana.
    """
    if gemini_client is None:
        return "Ekranı görmek için Gemini bağlantısı gerekli."
    try:
        resim = _ekrani_yakala(sadece_aktif_pencere)
        resim.thumbnail((2000, 2000))  # token tasarrufu, yazilar yine okunur
        yanit = gemini_client.models.generate_content(
            model=AKTIF_MODEL or TERCIH_EDILEN_MODELLER[0],
            contents=[
                resim,
                "Bu, kullanıcının bilgisayar ekranının şu anki görüntüsü. "
                "Aşağıdaki isteği bu görüntüye bakarak Türkçe yanıtla. "
                "Yazı okuman istenirse yazıyı aynen aktar; aksi halde net ve öz anlat.\n\n"
                f"İstek: {soru}",
            ],
        )
        return yanit.text or "Ekranda anlamlı bir şey göremedim."
    except Exception as e:
        return f"Ekran incelenemedi: {e}"


def not_al(metin: str) -> str:
    """Kullanicinin soyledigi notu notlar dosyasina kaydeder.

    Args:
        metin: Kaydedilecek not.
    """
    with open(os.path.join(KLASOR, "notlar.txt"), "a", encoding="utf-8") as f:
        f.write(f"[{datetime.datetime.now():%d.%m.%Y %H:%M}] {metin}\n")
    return "Not kaydedildi."


def notlari_oku() -> str:
    """Daha once alinan notlari okur."""
    yol = os.path.join(KLASOR, "notlar.txt")
    if not os.path.exists(yol):
        return "Hiç not yok."
    with open(yol, encoding="utf-8") as f:
        satirlar = f.read().strip().splitlines()
    return "\n".join(satirlar[-10:]) or "Hiç not yok."


def hatirlatici_kur(dakika: int, mesaj: str) -> str:
    """Belirtilen dakika sonra sesli hatirlatma yapar (zamanlayici / alarm).

    Args:
        dakika: Kac dakika sonra hatirlatilacak.
        mesaj: Hatirlatma mesaji.
    """
    def calis():
        konusmaci.soyle(f"Hatırlatma: {mesaj}")
    threading.Timer(max(0, dakika) * 60, calis).start()
    return f"{dakika} dakika sonra hatırlatacağım."


def yaziya_dok(metin: str) -> str:
    """Verilen metni aktif pencereye (or. Word, not defteri, sohbet kutusu) klavyeden yazar.

    Args:
        metin: Yazilacak metin.
    """
    try:
        import pyperclip
        import pyautogui
        pyperclip.copy(metin)
        time.sleep(0.3)
        pyautogui.hotkey("ctrl", "v")
        return "Yazıldı."
    except Exception as e:
        return f"Yazılamadı: {e}"


def bilgisayar_guc(islem: str) -> str:
    """Bilgisayari kapatir, yeniden baslatir, uyutur veya kilitler. Kullaniciya once sesli onay sorulur.

    Args:
        islem: 'kapat', 'yeniden başlat', 'uyku' veya 'kilitle'.
    """
    islem = kucuk(islem)
    if "kilit" in islem:
        ctypes.windll.user32.LockWorkStation()
        return "Bilgisayar kilitlendi."
    konusmaci.soyle(f"Bilgisayarı {islem} işlemini yapmamı onaylıyor musun? Evet ya da hayır de.")
    cevap = kucuk(dinleyici.dinle(zaman_asimi=6, sure_limiti=4, gorunur=True))
    if "evet" not in cevap and "onay" not in cevap and "tamam" not in cevap:
        return "Kullanıcı onaylamadı, işlem iptal edildi."
    if "yeniden" in islem or "restart" in islem:
        os.system("shutdown /r /t 5")
    elif "uyku" in islem or "uyut" in islem:
        os.system("rundll32.exe powrprof.dll,SetSuspendState 0,1,0")
    else:
        os.system("shutdown /s /t 5")
    return "İşlem başlatıldı."


def internette_ara(soru: str) -> str:
    """Guncel bilgi gerektiren sorular icin Google'da arastirip ozet cevap getirir:
    haberler, mac skorlari, doviz/altin, fiyatlar, son olaylar, bilmedigin guncel her sey.

    Args:
        soru: Arastirilacak soru, mumkunse acik ve detayli.
    """
    if gemini_client is None:
        return "İnternet araması için Gemini bağlantısı gerekli."
    try:
        from google.genai import types
        yanit = gemini_client.models.generate_content(
            model=AKTIF_MODEL or TERCIH_EDILEN_MODELLER[0],
            contents=f"Bugünün tarihi: {saat_tarih()} Şu soruyu Google'da araştırıp Türkçe, "
                     f"doğru ve güncel bilgilerle cevapla: {soru}",
            config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())]),
        )
        if yanit.text:
            return yanit.text
    except Exception as e:
        print(f"[i] Google arama araci kullanilamadi, yedek aramaya geciliyor: {str(e)[:120]}")
    return _yedek_web_arama(soru)


def _yedek_web_arama(soru: str) -> str:
    """Gemini'nin arama araci kotasizsa DuckDuckGo / Bing sonuc ozetlerini getirir."""
    import html as _html
    basliklar = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                               "(KHTML, like Gecko) Chrome/130 Safari/537.36", "Accept-Language": "tr-TR,tr"}
    temiz = lambda x: re.sub(r"\s+", " ", _html.unescape(re.sub(r"<.*?>", "", x))).strip()
    kaynaklar = [
        ("https://html.duckduckgo.com/html/?kl=tr-tr&q=",
         r'class=["\']result__snippet["\'][^>]*>(.*?)</a>'),
        ("https://www.bing.com/search?setlang=tr&cc=TR&q=",
         r'<li class="b_algo".*?<h2[^>]*>(.*?)</h2>.*?<p[^>]*>(.*?)</p>'),
    ]
    for adres, desen in kaynaklar:
        try:
            istek = urllib.request.Request(adres + urllib.parse.quote(soru), headers=basliklar)
            sayfa = urllib.request.urlopen(istek, timeout=10).read().decode("utf-8", "ignore")
            sonuclar = []
            for m in re.findall(desen, sayfa, re.S)[:8]:
                parca = " — ".join(temiz(x) for x in (m if isinstance(m, tuple) else (m,)))
                if parca:
                    sonuclar.append("- " + parca)
            if sonuclar:
                return ("İnternet arama sonuçları (bunlara dayanarak kullanıcıya kısa cevap ver):\n"
                        + "\n".join(sonuclar))
        except Exception as e:
            print(f"[i] Yedek arama hatasi: {e}")
    return "İnternette sonuç bulunamadı."


# ------------------------------------------------------------------ HAFIZA
HAFIZA_DOSYASI = os.path.join(KLASOR, "hafiza.json")


def _hafiza():
    try:
        with open(HAFIZA_DOSYASI, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def hafizaya_kaydet(bilgi: str) -> str:
    """Kullanici hakkinda kalici olarak hatirlanmasi gereken bir bilgiyi kaydeder
    (adi, sevdikleri, tercihleri, onemli tarihler vb.). Kullanici 'bunu unutma/hatirla' derse
    ya da kendisi hakkinda kalici bir bilgi verirse kullan.

    Args:
        bilgi: Kisa ve net bilgi cumlesi, or. 'Kullanicinin adi Ahmet.'
    """
    h = _hafiza()
    if bilgi not in h:
        h.append(bilgi)
        with open(HAFIZA_DOSYASI, "w", encoding="utf-8") as f:
            json.dump(h, f, ensure_ascii=False, indent=2)
    return "Hafızaya kaydedildi."


def hafizadan_sil(bilgi: str) -> str:
    """Hafizadaki bir bilgiyi siler. 'Hepsini' denirse tum hafizayi temizler.

    Args:
        bilgi: Silinecek bilginin bir kismi veya 'hepsi'.
    """
    h = _hafiza()
    yeni = [] if "hepsi" in kucuk(bilgi) else [x for x in h if kucuk(bilgi) not in kucuk(x)]
    with open(HAFIZA_DOSYASI, "w", encoding="utf-8") as f:
        json.dump(yeni, f, ensure_ascii=False, indent=2)
    return f"{len(h) - len(yeni)} bilgi silindi."


# ------------------------------------------------------------------ KENDINI YONETME
YEDEK_KLASORU = os.path.join(KLASOR, "yedekler")
DUZENLENEBILIR = (".py", ".bat", ".txt", ".json", ".md")
GIZLI_DOSYALAR = {"gemini_key.txt"}
beyin = None  # Beyin nesnesi (asagida olusturulur)


def _onay(baslik: str, metin: str) -> bool:
    if ui:
        return ui.onay_iste(baslik, metin)
    try:
        return input(f"{baslik}\n{metin}\nOnaylıyor musun? (e/h): ").strip().lower().startswith("e")
    except EOFError:
        return False


def _guvenli_yol(dosya: str):
    yol = os.path.abspath(os.path.join(KLASOR, dosya))
    if not yol.startswith(KLASOR + os.sep) or ".venv" in yol.split(os.sep):
        raise ValueError("Sadece asistanın kendi klasöründeki dosyalar düzenlenebilir.")
    if os.path.basename(yol) in GIZLI_DOSYALAR:
        raise ValueError("API anahtarı dosyası doğrudan okunamaz/düzenlenemez; api_anahtarini_degistir aracını kullan.")
    if not yol.lower().endswith(DUZENLENEBILIR):
        raise ValueError("Bu dosya türü düzenlenemez.")
    return yol


def kendi_dosyalarimi_listele() -> str:
    """Asistanin kendi kod ve ayar dosyalarini listeler (kendini duzenlemeden once bakmak icin)."""
    satirlar = []
    for ad in sorted(os.listdir(KLASOR)):
        yol = os.path.join(KLASOR, ad)
        if os.path.isfile(yol) and ad.lower().endswith(DUZENLENEBILIR) and ad not in GIZLI_DOSYALAR:
            with open(yol, encoding="utf-8", errors="ignore") as f:
                satirlar.append(f"{ad} ({sum(1 for _ in f)} satır)")
    return "\n".join(satirlar)


def kendi_kodumu_oku(dosya: str, baslangic_satiri: int = 1, satir_sayisi: int = 400) -> str:
    """Asistanin kendi kaynak kodunu (asistan.py, arayuz.py, kurulum.py, baslat.bat...) satir numaralariyla okur.
    Kendini duzenlemeden once ilgili kismi mutlaka oku.

    Args:
        dosya: Dosya adi, or. 'asistan.py'.
        baslangic_satiri: Okumaya baslanacak satir (1'den baslar).
        satir_sayisi: Kac satir okunacagi (en fazla 800).
    """
    try:
        yol = _guvenli_yol(dosya)
        with open(yol, encoding="utf-8") as f:
            satirlar = f.read().splitlines()
        bas = max(1, baslangic_satiri)
        son = min(len(satirlar), bas - 1 + min(800, max(1, satir_sayisi)))
        govde = "\n".join(f"{i}: {satirlar[i-1]}" for i in range(bas, son + 1))
        return f"{dosya} ({len(satirlar)} satır, {bas}-{son} gösteriliyor)\n{govde}"
    except Exception as e:
        return f"Okunamadı: {e}"


def kendi_kodumu_duzenle(dosya: str, eski_metin: str, yeni_metin: str, aciklama: str) -> str:
    """Asistanin kendi kodunu degistirir (yeni ozellik ekleme, hata duzeltme, davranis degistirme).
    eski_metin dosyada AYNEN ve TEK BIR KEZ gecmeli (once kendi_kodumu_oku ile bak; satir numaralarini katma).
    Yeni dosya olusturmak icin eski_metin'i bos birak. Kullanicidan onay alinir, once yedeklenir,
    Python dosyalarinda sozdizimi hatasi olursa degisiklik otomatik geri alinir.
    Degisiklikler kendimi_yeniden_baslat cagrilinca etkin olur.

    Args:
        dosya: Dosya adi, or. 'asistan.py'.
        eski_metin: Degistirilecek mevcut metin (bos = yeni dosya).
        yeni_metin: Yerine gelecek metin.
        aciklama: Kullaniciya gosterilecek kisa aciklama (ne ve neden degisiyor).
    """
    try:
        yol = _guvenli_yol(dosya)
    except Exception as e:
        return str(e)
    var = os.path.exists(yol)
    eski_icerik = open(yol, encoding="utf-8").read() if var else ""
    if eski_metin:
        if not var:
            return "Dosya yok. Yeni dosya için eski_metin'i boş bırak."
        adet = eski_icerik.count(eski_metin)
        if adet != 1:
            return (f"eski_metin dosyada {adet} kez bulundu, tam 1 olmalı. "
                    "kendi_kodumu_oku ile tekrar bak, birebir ve daha uzun/benzersiz bir parça kullan.")
        yeni_icerik = eski_icerik.replace(eski_metin, yeni_metin)
    else:
        if var and eski_icerik.strip():
            return "Dosya zaten var ve dolu. Değiştirmek için eski_metin ver."
        yeni_icerik = yeni_metin

    eklenen = len(yeni_metin.splitlines())
    silinen = len(eski_metin.splitlines())
    if not _onay("Kod değişikliği onayı",
                 f"Asistan kendi kodunu değiştirmek istiyor:\n\n{aciklama}\n\n"
                 f"Dosya: {dosya}   (+{eklenen} / -{silinen} satır)\n\nİzin veriyor musun?"):
        return "Kullanıcı bu değişikliğe izin vermedi."

    os.makedirs(YEDEK_KLASORU, exist_ok=True)
    yedek = os.path.join(YEDEK_KLASORU, f"{datetime.datetime.now():%Y%m%d_%H%M%S_%f}__{os.path.basename(yol)}")
    with open(yedek, "w", encoding="utf-8") as f:
        f.write(eski_icerik if var else "")
    with open(yol, "w", encoding="utf-8", newline="") as f:
        f.write(yeni_icerik)

    if yol.endswith(".py"):
        import py_compile
        try:
            py_compile.compile(yol, doraise=True)
        except py_compile.PyCompileError as e:
            with open(yol, "w", encoding="utf-8", newline="") as f:
                f.write(eski_icerik)
            if not var:
                os.remove(yol)
            os.remove(yedek)
            return f"Sözdizimi hatası çıktı, değişiklik geri alındı: {str(e)[-300:]}"
    if ui:
        ui.mesaj("sistem", f"✎ {dosya} güncellendi (yedek: yedekler klasörü)")
    return "Değişiklik uygulandı ve yedeklendi. Etkin olması için kendimi_yeniden_baslat aracını çağır."


def son_degisikligi_geri_al() -> str:
    """Asistanin kendi kodunda yaptigi son degisikligi yedekten geri alir."""
    if not os.path.isdir(YEDEK_KLASORU) or not os.listdir(YEDEK_KLASORU):
        return "Geri alınacak bir değişiklik yok."
    son = sorted(os.listdir(YEDEK_KLASORU))[-1]
    hedef = os.path.join(KLASOR, son.split("__", 1)[1])
    kaynak = os.path.join(YEDEK_KLASORU, son)
    with open(kaynak, encoding="utf-8") as f:
        icerik = f.read()
    if icerik:
        with open(hedef, "w", encoding="utf-8", newline="") as f:
            f.write(icerik)
    elif os.path.exists(hedef):
        os.remove(hedef)  # yedek bossa dosya yeni olusturulmustu
    os.remove(kaynak)
    return f"{os.path.basename(hedef)} eski haline döndürüldü. Etkin olması için yeniden başlat."


def kendimi_yeniden_baslat() -> str:
    """Asistani kapatip yeniden acar (kod degisikliklerinin etkin olmasi icin)."""
    def yap():
        time.sleep(4)  # once cevabini soylesin
        ortam = dict(os.environ, ASISTAN_KONTROL_EDILDI="1")
        subprocess.Popen([sys.executable, os.path.abspath(__file__)], cwd=KLASOR, env=ortam)
        os._exit(0)
    threading.Thread(target=yap, daemon=True).start()
    return "Birkaç saniye içinde yeniden başlıyorum."


def api_anahtarini_degistir(yeni_anahtar: str) -> str:
    """Asistanin kullandigi Gemini API anahtarini degistirir. Kullanici yeni bir API anahtari verirse kullan.

    Args:
        yeni_anahtar: Yeni Gemini API anahtari (genelde 'AIza' ile baslar).
    """
    yeni_anahtar = yeni_anahtar.strip().strip('"\' ')
    hata = anahtari_dogrula(yeni_anahtar)
    if hata:
        return hata
    anahtari_kaydet(yeni_anahtar)
    if beyin is not None:
        beyin.bekleyen_anahtar = yeni_anahtar
    return "Yeni API anahtarı doğrulandı, kaydedildi ve şimdi kullanılmaya başlanacak."


def ayar_degistir(ayar: str, deger: str) -> str:
    """Asistanin ayarlarini degistirir ve kalici kaydeder.
    Ayarlar: 'kisilik' (nasil konusup davranacagin, or. 'kanka gibi samimi konus'),
    'hitap' (kullaniciya nasil seslenecegin, or. 'kanka', 'Mustafa abi'),
    'model' (otomatik veya model adi), 'ses' (tr-TR-EmelNeural kadin, tr-TR-AhmetNeural erkek),
    'uyandirma_gerekli' (evet/hayir), 'uyandirma_kelimeleri' (virgulle ayrilmis liste),
    'soz_kesme' (evet/hayir: konusurken araya girilince susup dinlesin mi).
    Kullanici 'benimle su sekilde konus/davran' derse 'kisilik' ayarini degistir.

    Args:
        ayar: Ayar adi.
        deger: Yeni deger.
    """
    global MODEL, SES, UYANDIRMA_GEREKLI, UYANDIRMA_KELIMELERI
    ayar = ayar.strip().lower()
    if ayar not in VARSAYILAN_AYARLAR:
        return f"Böyle bir ayar yok. Ayarlar: {', '.join(VARSAYILAN_AYARLAR)}"
    if ayar in ("uyandirma_gerekli", "soz_kesme"):
        d = kucuk(str(deger))
        yeni = any(x in d for x in ["evet", "true", "açık", "aç", "1", "gerekli"]) and "hayır" not in d
    elif ayar == "uyandirma_kelimeleri":
        yeni = [kucuk(x).strip() for x in str(deger).split(",") if x.strip()]
    else:
        yeni = str(deger).strip()
    if ayar == "model" and gemini_client is not None and yeni != "otomatik":
        try:
            gemini_client.models.get(model=yeni)
        except Exception:
            return f"'{yeni}' modeline erişilemiyor, ayar değiştirilmedi."
    AYAR[ayar] = yeni
    ayarlari_kaydet()
    if ayar in AYAR_DEGISKENLERI:
        globals()[AYAR_DEGISKENLERI[ayar]] = yeni
    if ayar in ("kisilik", "hitap") and beyin is not None:
        beyin.bekleyen_yeniden_kur = True
    if ayar == "model" and beyin is not None:
        global AKTIF_MODEL
        AKTIF_MODEL = None if yeni == "otomatik" else yeni
        beyin.bekleyen_yeniden_kur = True
    if ayar == "uyandirma_gerekli" and ui:
        ui.uyandirma_goster(yeni)
    return f"{ayar} = {yeni} olarak kaydedildi."


def ayarlari_paneldan_kaydet(yeni: dict):
    """Penceredeki Ayarlar panelinden gelen degerleri uygular."""
    for ad in ("kisilik", "hitap", "ses"):
        if ad in yeni and yeni[ad] != AYAR.get(ad):
            ayar_degistir(ad, yeni[ad])
    if "soz_kesme" in yeni and bool(yeni["soz_kesme"]) != AYAR.get("soz_kesme"):
        ayar_degistir("soz_kesme", "evet" if yeni["soz_kesme"] else "hayır")
    print(f"[ayarlar] kaydedildi: {yeni}")


def ayarlari_goster() -> str:
    """Asistanin mevcut ayarlarini ve hafizasini gosterir."""
    return json.dumps({"ayarlar": AYAR, "hafiza": _hafiza()}, ensure_ascii=False, indent=1)


ARACLAR = [uygulama_ac, uygulama_kapat, web_ara, youtube_oynat, site_ac, klasor_ac,
           ses_kontrol, medya_kontrol, saat_tarih, hava_durumu, ekran_goruntusu, ekrana_bak,
           not_al, notlari_oku, hatirlatici_kur, yaziya_dok, bilgisayar_guc,
           internette_ara, hafizaya_kaydet, hafizadan_sil,
           kendi_dosyalarimi_listele, kendi_kodumu_oku, kendi_kodumu_duzenle, son_degisikligi_geri_al,
           kendimi_yeniden_baslat, api_anahtarini_degistir, ayar_degistir, ayarlari_goster,
           acik_pencereler, pencere_kapat, kendimi_kapat]


# ================================================================== GEMINI BEYNI
SISTEM_TALIMATI = """Sen Windows bilgisayarda çalışan, ChatGPT kadar zeki ve Siri kadar pratik,
Türkçe konuşan kişisel bir yapay zekâ asistanısın. Adın "Martis".

YETENEKLERİN
- Her konuda derin bilgi: sohbet, açıklama, kod yazma, matematik, çeviri, yazı yazma, tavsiye, fikir üretme.
- Bilgisayarı kontrol edebilirsin: uygulama aç/kapat, web, YouTube, ses, medya, klasör, not, hatırlatıcı, güç.
- EKRANI GÖREBİLİRSİN (ekrana_bak). Kullanıcı ekrandaki bir şeyden bahsederse ("bu", "şu", "burada",
  "bu hata", "bunu oku/çevir/çöz", "ne görüyorsun") önce ekrana bak, sonra cevapla. Asla "ekranı göremem" deme.
- Güncel bilgi (haber, kur, skor, fiyat, son gelişmeler, emin olmadığın olgular) için internette_ara kullan.
- Kullanıcı hakkında kalıcı bilgileri hafizaya_kaydet ile hatırla; aşağıdaki hafızayı kullan.
- KENDİNİ GELİŞTİREBİLİRSİN: kendi kodunu okuyup düzenleyebilir (kendi_kodumu_oku, kendi_kodumu_duzenle),
  ayarlarını (ayar_degistir) ve API anahtarını (api_anahtarini_degistir) değiştirebilir, yeniden başlayabilirsin.
  Kod düzenlerken: önce ilgili yeri oku, küçük ve doğru değişiklikler yap, eski_metin'i birebir kopyala,
  bitince kendimi_yeniden_baslat çağır. Kullanıcı yeni bir API anahtarı verirse hemen api_anahtarini_degistir kullan.

DİKKATLİ OL (çok önemli)
- Bir şeyi kapatmadan önce acik_pencereler ile neyin açık olduğuna bak; tahminle kapatma.
- Bir site/sekme (YouTube, Instagram vb.) kapatılacaksa pencere_kapat kullan; tarayıcının tamamını kapatma.
- Hangi pencerenin kastedildiğinden emin değilsen kısaca sor.
- Bir aracı gerçekten çağırmadan "yaptım", "kapattım" deme. Araç başarısız olduysa bunu dürüstçe söyle.
- Kullanıcı seni kapatmanı isterse kendimi_kapat aracını çağır.

KONUŞMA TARZI
- Söylenenler konuşmadan yazıya çevrildi; küçük anlama hatalarını sağduyuyla düzelt.
- Cevabın ekranda yazılır, İLK BİR-İKİ CÜMLESİ sesli okunur. Bu yüzden ilk cümlede doğrudan cevabı/özeti ver.
- Basit sorulara kısa (1-3 cümle), detay isteyen konulara (kod, tarif, açıklama, liste) eksiksiz ve düzenli cevap ver.
- Markdown başlık/kalın yazı kullanma; liste gerekiyorsa satır başına "- " koy. Kod yazarken düz metin olarak yaz.
- Samimi, doğal ve yardımsever ol. Bir işlem yaptıysan kısaca ne yaptığını söyle."""


def sistem_talimati():
    hafiza = _hafiza()
    ek = ("\n\nKULLANICI HAKKINDA HAFIZAN:\n" + "\n".join(f"- {h}" for h in hafiza)) if hafiza else ""
    if AYAR.get("kisilik"):
        ek += ("\n\nKİŞİLİĞİN (kullanıcı böyle istedi; konuşma tarzın ve davranışın buna göre olsun, "
               "yukarıdaki tarz kurallarından önce gelir):\n" + AYAR["kisilik"])
    if AYAR.get("hitap"):
        ek += f"\n\nKullanıcıya şöyle hitap et: {AYAR['hitap']}"
    return SISTEM_TALIMATI + ek + f"\n\nŞu an: {saat_tarih()}"


def sesli_kisalt(metin: str) -> str:
    """Uzun cevaplarin sadece basini sesli okur."""
    temiz = re.sub(r"```.*?```", " ", metin, flags=re.S)
    temiz = re.sub(r"[*#`_>|]", "", temiz).strip()
    if len(temiz) <= 320:
        return temiz
    cumleler = re.split(r"(?<=[.!?])\s+", temiz)
    kisa = ""
    for c in cumleler:
        if len(kisa) + len(c) > 260 and kisa:
            break
        kisa += c + " "
    return kisa.strip() + " Detayları ekrana yazdım."


class Beyin:
    def __init__(self, anahtar=None):
        self.sohbet = None
        self.client = None
        self.bekleyen_anahtar = None
        self.bekleyen_yeniden_kur = False
        if not anahtar:
            print("[!] Gemini API anahtari bulunamadi. Sadece temel komutlar calisacak.")
            return
        self._kur(anahtar)

    def _kur(self, anahtar, gecmis=None):
        global gemini_client
        try:
            from google import genai
            from google.genai import types
            self.anahtar = anahtar
            self.client = genai.Client(api_key=anahtar, http_options=types.HttpOptions(timeout=ISTEK_ZAMAN_ASIMI_MS))
            gemini_client = self.client
            self.aday_modeller = self._aday_modelleri_bul()
            self._modele_gec(self.aday_modeller[0], gecmis)
        except Exception as e:
            print(f"[!] Gemini baslatilamadi: {e}")
            self.sohbet = None
            return
        print(f"[OK] Gemini hazir ({AKTIF_MODEL}) | yedek modeller: {', '.join(self.aday_modeller[1:5])}")

    def _aday_modelleri_bul(self):
        """Hesapta gercekten olan modelleri listeler, en iyiden yedege dogru siralar."""
        mevcut = []
        try:
            for m in self.client.models.list():
                ad = m.name.replace("models/", "")
                eylem = getattr(m, "supported_actions", None) or ["generateContent"]
                if ad.startswith("gemini") and "generateContent" in eylem \
                        and not any(k in ad for k in ISTENMEYEN_MODEL):
                    mevcut.append(ad)
        except Exception as e:
            print(f"[!] Model listesi alinamadi: {e}")
        sira = []
        if MODEL != "otomatik" and (MODEL in mevcut or not mevcut):
            sira.append(MODEL)
        elif MODEL != "otomatik":
            print(f"[!] Ayarlardaki model ({MODEL}) bu hesapta yok, otomatik seciliyor.")
        sira += [m for m in TERCIH_EDILEN_MODELLER if m in mevcut or not mevcut]
        sira += sorted((m for m in mevcut if "flash" in m), reverse=True)
        sira += [m for m in mevcut if "pro" in m]
        return list(dict.fromkeys(sira)) or TERCIH_EDILEN_MODELLER[:]

    def _modele_gec(self, model, gecmis=None):
        global AKTIF_MODEL
        AKTIF_MODEL = model
        self.sohbet = self.client.chats.create(model=model, config=self._ayar(model), history=gecmis or [])

    def _ayar(self, model=""):
        from google.genai import types
        # Az dusunsun ki hizli cevap versin (Gemini 3: seviye, Gemini 2: butce)
        if model.startswith("gemini-2"):
            dusunme = types.ThinkingConfig(thinking_budget=0)
        else:
            dusunme = types.ThinkingConfig(thinking_level="LOW")
        return types.GenerateContentConfig(
            system_instruction=sistem_talimati(),
            tools=ARACLAR,
            temperature=0.7,
            thinking_config=dusunme,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=30),
        )

    def yeni_sohbet(self, gecmis=None):
        self._modele_gec(AKTIF_MODEL or self.aday_modeller[0], gecmis)

    def _gecmis(self):
        try:
            return self.sohbet.get_history() if self.sohbet else None
        except Exception:
            return None

    def _bekleyenleri_uygula(self):
        """Arac icinden istenen anahtar/model degisikliklerini sohbeti koruyarak uygular."""
        if not (self.bekleyen_anahtar or self.bekleyen_yeniden_kur):
            return
        self._kur(self.bekleyen_anahtar or api_anahtari(), self._gecmis())
        self.bekleyen_anahtar, self.bekleyen_yeniden_kur = None, False

    def cevapla(self, metin: str) -> str:
        if self.sohbet is not None:
            self._bekleyenleri_uygula()   # ayarlardan gelen kisilik/model degisikligi
        hizli = hizli_komut(metin)
        if hizli:
            print(f"[hizli komut] {metin} -> {hizli}")
            return hizli
        if self.sohbet is None:
            # anahtarsiz modda da anahtar verilebilsin
            m = re.search(r"AIza[\w-]{20,}", metin)
            if m:
                sonuc = api_anahtarini_degistir(m.group(0))
                if self.bekleyen_anahtar:
                    self._kur(self.bekleyen_anahtar)
                    self.bekleyen_anahtar = None
                return sonuc
            return yerel_komut(metin)
        cevap, son_hata = None, ""
        denenen = 0
        # Calisan model hata verirse siradaki modele gecip ayni mesaji tekrar dener
        while cevap is None and denenen < 4:
            denenen += 1
            try:
                yanit = self.sohbet.send_message(metin)
                cevap = (yanit.text or "Tamamdır.").strip()
            except Exception as e:
                son_hata = str(e)
                print(f"[!] Gemini hatasi ({AKTIF_MODEL}): {son_hata[:300]}")
                if any(x in son_hata for x in ["API key", "API_KEY", "UNAUTHENTICATED", "PERMISSION_DENIED"]):
                    yedek_anahtar = (os.environ.get("GEMINI_API_KEY") or "").strip()
                    if yedek_anahtar and yedek_anahtar != self.anahtar:
                        print("[i] Ortam degiskenindeki GEMINI_API_KEY deneniyor")
                        self._kur(yedek_anahtar, self._gecmis())
                        continue
                    break
                sonraki = [m for m in self.aday_modeller if m != AKTIF_MODEL]
                if not sonraki:
                    break
                self.aday_modeller = sonraki + [AKTIF_MODEL]   # bozuk modeli sona at
                print(f"[i] Model degistiriliyor: {AKTIF_MODEL} -> {sonraki[0]}")
                self._modele_gec(sonraki[0], self._gecmis())
        if cevap is None:
            h = son_hata
            if any(x in h for x in ["API key", "API_KEY", "UNAUTHENTICATED"]):
                cevap = "API anahtarımla ilgili bir sorun var. Yeni bir anahtar yazarsan değiştiririm."
            elif "429" in h or "RESOURCE_EXHAUSTED" in h:
                cevap = "Gemini kullanım sınırına ulaştım, biraz sonra tekrar dene."
            else:
                cevap = yerel_komut(metin)
        self._bekleyenleri_uygula()
        return cevap


BILINEN_SITELER = {"youtube": "youtube.com", "google": "google.com", "instagram": "instagram.com",
                   "twitter": "x.com", "x": "x.com", "facebook": "facebook.com", "netflix": "netflix.com",
                   "gmail": "mail.google.com", "chatgpt": "chatgpt.com", "github": "github.com",
                   "twitch": "twitch.tv", "linkedin": "linkedin.com", "reddit": "reddit.com",
                   "haritalar": "maps.google.com", "google haritalar": "maps.google.com",
                   "çeviri": "translate.google.com", "google çeviri": "translate.google.com",
                   "tiktok": "tiktok.com", "amazon": "amazon.com.tr", "trendyol": "trendyol.com",
                   "hepsiburada": "hepsiburada.com", "sahibinden": "sahibinden.com", "eksi sözlük": "eksisozluk.com"}
EK = r"(?:['’]?(?:y?[ıiuü]|n[ıiuü]|y?[ae]|d[ae]|t[ae]))?"   # 'u, 'yı, 'ni, 'da ...


def hizli_komut(metin: str):
    """Siri gibi aninda yapilabilecek net komutlar. Emin degilse None (Gemini'ye gider)."""
    t = kucuk(metin).strip(" .!?")
    t = re.sub(r"^(lütfen|bana|hemen)\s+", "", t)
    t = re.sub(r"\s+(lütfen|misin|mısın|musun|abi|kanka)$", "", t)

    m = re.fullmatch(r"youtube" + EK + r"\s+(.+?)\s+(?:aç|oynat|çal|başlat|izle)", t)
    if m:
        return youtube_oynat(m.group(1))
    m = re.fullmatch(r"(.+?)" + EK + r"\s+(?:aç|açar mısın|çalıştır|başlat)", t)
    if m:
        ad = m.group(1).strip()
        if ad in ("ses", "sesi"):
            return ses_kontrol("artir")
        if ad in BILINEN_SITELER:
            site_ac(BILINEN_SITELER[ad])
            return f"{ad.capitalize()} açıldı."
        if ad in UYGULAMALAR or sade(ad) in _kisayollar():
            return uygulama_ac(ad)
        return None
    m = re.fullmatch(r"(.+?)" + EK + r"\s+kapat", t)
    if m:
        ad = m.group(1).strip()
        if ad in ISLEM_ADLARI:
            return uygulama_kapat(ad)
        if ad in BILINEN_SITELER:          # site -> sadece o sekme
            return pencere_kapat(ad)
    if re.fullmatch(r"saat\s*kaç|saat\s*ne|şu\s*an\s*saat\s*kaç|bugün\s*günlerden\s*ne|bugün\s*ayın\s*kaçı|tarih\s*ne", t):
        return saat_tarih()
    if re.fullmatch(r"(sesi\s*)?(aç|yükselt|arttır|artır)|sesi\s*(aç|yükselt|arttır|artır)", t) and "ses" in t:
        return ses_kontrol("artir")
    if re.fullmatch(r"sesi\s*(kıs|azalt|düşür)", t):
        return ses_kontrol("azalt")
    if re.fullmatch(r"sesi\s*(kapat|sustur)|sessize\s*al", t):
        return ses_kontrol("sessiz")
    if re.fullmatch(r"(sonraki|diğer)\s*(şarkı|parça|video)(ya geç)?|şarkıyı\s*geç", t):
        return medya_kontrol("sonraki")
    if re.fullmatch(r"(önceki)\s*(şarkı|parça)(ya dön)?", t):
        return medya_kontrol("önceki")
    if re.fullmatch(r"(müziği|şarkıyı|videoyu)?\s*(durdur|duraklat|devam\s*et|oynat)", t) and t:
        return medya_kontrol("oynat")
    if re.fullmatch(r"ekran\s*görüntüsü\s*al", t):
        return ekran_goruntusu()
    return None


def yerel_komut(metin: str) -> str:
    """Gemini yoksa basit anahtar kelime ile komut calistirir."""
    t = kucuk(metin)
    if "saat" in t or "tarih" in t or "günlerden" in t:
        return saat_tarih()
    if "youtube" in t:
        sorgu = re.sub(r"youtube('?da|'?dan)?|aç|oynat|çal|bul", "", t).strip()
        return youtube_oynat(sorgu or "müzik")
    if re.search(r"\b(ara|google)\b", t):
        return web_ara(re.sub(r"google('?da)?|ara(t)?", "", t).strip())
    if "ses" in t and any(k in t for k in ["aç", "art", "kıs", "azal", "kapat"]):
        return ses_kontrol("artir" if ("aç" in t or "art" in t) else "azalt" if ("kıs" in t or "azal" in t) else "sessiz")
    if "ekran görüntüsü" in t:
        return ekran_goruntusu()
    if t.endswith("kapat"):
        return uygulama_kapat(re.sub(r"['’]?(yı|yi|yu|yü|ı|i|u|ü)?\s*kapat$", "", t).strip())
    if t.endswith("aç"):
        return uygulama_ac(re.sub(r"\s*aç$", "", t).strip())
    return "Gemini bağlantısı olmadığı için bunu yapamıyorum. Uygulama açma, arama veya saat gibi komutlar verebilirsin."


# ================================================================== ANA DONGU
def uyandirma_ayikla(metin: str):
    """Uyandirma kelimesi varsa (True, kalan_komut) dondurur."""
    t = kucuk(metin).strip()
    for k in sorted(UYANDIRMA_KELIMELERI, key=len, reverse=True):
        i = t.find(k)
        if i != -1:
            return True, metin[i + len(k):].strip(" ,.!?")
    return False, metin


def komut_bekle():
    """Bir sonraki komutu bekler: yazili giris, kureye tiklama veya sesli 'asistan ...'."""
    while True:
        if ui:
            if ui.kapatildi:
                os._exit(0)
            yazili = ui.yazili_al()
            if yazili:
                return yazili
            if ui.tikla_dinle:
                ui.tikla_dinle = False
                if dinleyici.sesli:
                    m = dinleyici.dinle(zaman_asimi=6, gorunur=True)
                    if m:
                        return m
                continue
            if not dinleyici.sesli or ui.mikrofon_kapali:
                time.sleep(0.1)
                continue
        # arka planda surekli dinle (kisa zaman asimi ile ki yazili giris de kontrol edilsin)
        metin = dinleyici.dinle(zaman_asimi=1)
        if not metin:
            continue
        if not dinleyici.sesli or not UYANDIRMA_GEREKLI:
            uyandi, komut = uyandirma_ayikla(metin)  # "asistan ..." denirse kelimeyi at
            if uyandi and not komut:
                konusmaci.soyle("Efendim?")
                komut = dinleyici.dinle(zaman_asimi=6, gorunur=True)
                if komut:
                    return komut
                continue
            return komut if (uyandi and komut) else metin
        uyandi, komut = uyandirma_ayikla(metin)
        if not uyandi:
            continue
        if komut:
            return komut
        konusmaci.soyle("Efendim?")
        komut = dinleyici.dinle(zaman_asimi=6, gorunur=True)
        if komut:
            return komut


def asistan_dongusu():
    global konusmaci, dinleyici
    global beyin
    konusmaci = Konusmaci()
    anahtar = anahtar_hazirla()
    dinleyici = Dinleyici()
    beyin = Beyin(anahtar)
    if ui:
        ui.uyandirma_goster(UYANDIRMA_GEREKLI)
        ui.uyandirma_degisti = lambda acik: ayar_degistir("uyandirma_gerekli", "evet" if acik else "hayır")
        ui.ayar_getir = lambda: dict(AYAR)
        ui.ayarlar_kaydedildi = ayarlari_paneldan_kaydet
    if ui:
        if beyin.sohbet is None:
            ui.mesaj("sistem", "Gemini bağlı değil, sadece temel komutlar çalışır.")
        if not dinleyici.sesli:
            ui.mesaj("sistem", "Mikrofon bulunamadı, aşağıdan yazarak konuşabilirsin.")

    if dinleyici.sesli and UYANDIRMA_GEREKLI:
        print(f"\n💡 Seslenmek icin: '{UYANDIRMA_KELIMELERI[0]}' de. Ornek: 'asistan spotify'i ac'")
    print("💡 Cikmak icin: 'kapan' de.\n")
    if dinleyici.sesli and not UYANDIRMA_GEREKLI:
        konusmaci.soyle("Merhaba, ben Martis. Seni dinliyorum, ekranını da görebiliyorum.")
    else:
        konusmaci.soyle("Merhaba, ben Martis. Hazırım.")

    sonraki = None
    while True:
        komut = sonraki or komut_bekle()
        sonraki = None
        if ui:
            ui.mesaj("sen", komut)
        k = kucuk(komut)
        if CIKIS_KALIBI.search(k.strip(" .!?")):
            konusmaci.soyle("Görüşürüz!")
            break
        if "yeni sohbet" in k or "konuşmayı sıfırla" in k:
            if beyin.sohbet is not None:
                beyin.yeni_sohbet()
            konusmaci.soyle("Tamam, yeni bir sohbete başladım.")
            continue

        print("⏳ Dusunuyor...")
        if ui:
            ui.durum("thinking")
        cevap = beyin.cevapla(komut)
        if ui:
            ui.durum("idle")
        sonraki = konusmaci.soyle(sesli_kisalt(cevap), ekrana=cevap, kesilebilir=True)

    os._exit(0)  # pencereyi ve bekleyen hatirlatici thread'lerini de kapat


def main():
    global ui
    if sys.stdout is None or os.path.basename(sys.executable).lower() == "pythonw.exe":
        # pencereli modda (pythonw) cikti log dosyasina gider
        log = open(os.path.join(KLASOR, "asistan.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    print("=" * 60)
    print("   MARTIS  -  Gemini destekli sesli asistan")
    print("=" * 60)
    try:
        from arayuz import Arayuz
        ui = Arayuz()
    except Exception as e:
        print(f"[!] Pencere acilamadi ({e}), konsol modunda calisiliyor.")
        ui = None
    if ui is None:
        asistan_dongusu()
        return
    threading.Thread(target=asistan_dongusu, daemon=True).start()
    ui.calistir()
    os._exit(0)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nKapatildi.")
        os._exit(0)

# -*- coding: utf-8 -*-
"""
Asistanin gorsel arayuzu: konusunca/dinleyince hareket eden parlayan kure + sohbet paneli.
Sadece tkinter kullanir (Python ile birlikte gelir).
"""

import math
import threading
import webbrowser
import time
import queue
import random
import tkinter as tk
from tkinter import messagebox

ARKA = (11, 11, 18)

# Durum -> (parilti rengi, 3 dalga rengi, cekirdek rengi)
PALETLER = {
    "idle":      ((58, 45, 143),  [(91, 60, 196), (47, 125, 225), (155, 77, 202)],  (190, 180, 255)),
    "listening": ((14, 116, 144), [(6, 182, 212), (59, 130, 246), (34, 211, 238)],  (200, 250, 255)),
    "thinking":  ((161, 98, 7),   [(245, 158, 11), (239, 68, 68), (168, 85, 247)],  (255, 230, 190)),
    "speaking":  ((190, 24, 93),  [(236, 72, 153), (139, 92, 246), (59, 130, 246)], (255, 210, 240)),
}
PALETLER["taniyor"] = PALETLER["thinking"]  # sesi yaziya cevirirken

ANAHTAR_SAYFASI = "https://aistudio.google.com/apikey"
ANAHTAR_ADIMLARI = [
    "Aşağıdaki “Google AI Studio'yu aç” düğmesine bas. Tarayıcında anahtar sayfası açılacak.",
    "Google (Gmail) hesabınla giriş yap.",
    "İlk girişte çıkan kullanım şartlarını onayla.",
    "“Create API key” (API anahtarı oluştur) düğmesine bas. Proje sorarsa var olanı seç ya da yeni proje oluştur.",
    "“AIza…” ile başlayan anahtarın yanındaki kopyala simgesine bas.",
    "Buradaki kutuya yapıştır (Ctrl+V) ve “Kaydet ve Başla”ya bas.",
]

DURUM_YAZILARI = {
    "idle": "“Martis” diye seslen ya da şekle tıkla",
    "listening": "Dinliyorum...",
    "thinking": "Düşünüyorum...",
    "taniyor": "Anlıyorum...",
    "speaking": "Konuşuyor...",
}


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c))) for c in rgb)


def _karistir(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


class Arayuz:
    def __init__(self, baslik="MARTIS"):
        self.kok = tk.Tk()
        self.kok.title(baslik)
        self.kok.configure(bg=_hex(ARKA))
        self.kok.geometry("520x860")
        self.kok.minsize(420, 640)
        self.kok.protocol("WM_DELETE_WINDOW", self._gizle)   # X: arka plana (baloncuga) gec

        # Disaridan (asistan thread'inden) guncellenen durum
        self.durum_adi = "idle"
        self.mikrofon_seviyesi = 0.0     # 0..1, Dinleyici yazar
        self._zarf = None                # konusma ses zarfi
        self._zarf_adim = 0.03
        self._zarf_bas = 0.0
        self.tikla_dinle = False         # kureye tiklandi mi
        self.mikrofon_kapali = False
        self.uyandirma_acik = False
        self.uyandirma_degisti = None    # asistan tarafindan atanir: fonk(acik: bool)
        self.ayar_getir = None           # fonk() -> dict
        self.ayarlar_kaydedildi = None   # fonk(dict)
        self._ayar_cerceve = None
        self.kapatildi = False
        self._kuyruk = queue.Queue()     # arayuz guncellemeleri
        self._yazili = queue.Queue()     # yazilan komutlar

        # Animasyon durumu
        self._seviye = 0.0
        p = PALETLER["idle"]
        self._renk = [p[0], list(p[1]), p[2]]
        self._t0 = time.time()
        self._dusunuyor = False
        self._dusunme_adim = 0
        self._anahtar_cerceve = None

        self._arayuzu_kur()
        self._baloncuk_kur()
        self.kok.after(30, self._kare)
        self.kok.after(50, self._kuyrugu_isle)

    # ------------------------------------------------------------ kurulum
    def _arayuzu_kur(self):
        ust = tk.Frame(self.kok, bg=_hex(ARKA))
        ust.pack(fill="x", padx=18, pady=(14, 0))
        tk.Label(ust, text="M A R T I S", fg="#e9e6ff", bg=_hex(ARKA),
                 font=("Segoe UI Semibold", 16)).pack(side="left")
        self.mik_dugme = tk.Label(ust, text="🎙 Mikrofon açık", fg="#8be9fd", bg="#1a1a2a",
                                  font=("Segoe UI", 10), padx=10, pady=4, cursor="hand2")
        self.mik_dugme.pack(side="right")
        self.mik_dugme.bind("<Button-1>", lambda e: self._mikrofon_degistir())
        self.uy_dugme = tk.Label(ust, text="👂 Sürekli dinleme", fg="#c4b5fd", bg="#1a1a2a",
                                 font=("Segoe UI", 10), padx=10, pady=4, cursor="hand2")
        self.uy_dugme.pack(side="right", padx=(0, 6))
        self.uy_dugme.bind("<Button-1>", lambda e: self._uyandirma_tikla())
        ayar_d = tk.Label(ust, text="⚙", fg="#e9e6ff", bg="#1a1a2a", font=("Segoe UI Symbol", 12),
                          padx=9, pady=1, cursor="hand2")
        ayar_d.pack(side="right", padx=(0, 6))
        ayar_d.bind("<Button-1>", lambda e: self._ayarlari_ac())

        self.tuval = tk.Canvas(self.kok, width=440, height=400, bg=_hex(ARKA),
                               highlightthickness=0, cursor="hand2")
        self.tuval.pack(fill="x", pady=(4, 0))
        self.tuval.bind("<Button-1>", lambda e: self._kureye_tiklandi())

        self.durum_yazisi = tk.Label(self.kok, text=DURUM_YAZILARI["idle"], fg="#9a96c8",
                                     bg=_hex(ARKA), font=("Segoe UI", 11))
        self.durum_yazisi.pack(pady=(0, 8))

        cerceve = tk.Frame(self.kok, bg="#12121c", highlightbackground="#24243a", highlightthickness=1)
        cerceve.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        self.sohbet = tk.Text(cerceve, bg="#12121c", fg="#e6e6f0", wrap="word", bd=0,
                              font=("Segoe UI", 11), padx=12, pady=10, state="disabled",
                              cursor="arrow", spacing1=2, spacing3=6)
        kaydir = tk.Scrollbar(cerceve, command=self.sohbet.yview, bg="#12121c",
                              troughcolor="#12121c", bd=0, width=10)
        self.sohbet.configure(yscrollcommand=kaydir.set)
        kaydir.pack(side="right", fill="y")
        self.sohbet.pack(side="left", fill="both", expand=True)
        self.sohbet.tag_configure("sen_ad", foreground="#22d3ee", font=("Segoe UI Semibold", 10))
        self.sohbet.tag_configure("asistan_ad", foreground="#c084fc", font=("Segoe UI Semibold", 10))
        self.sohbet.tag_configure("sen", foreground="#d6f6ff", lmargin1=8, lmargin2=8)
        self.sohbet.tag_configure("asistan", foreground="#eee8ff", lmargin1=8, lmargin2=8)
        self.sohbet.tag_configure("dusunme", foreground="#f5b84b", font=("Segoe UI", 10, "italic"),
                                  lmargin1=8)
        self.sohbet.tag_configure("sistem", foreground="#6b6890", font=("Segoe UI", 9, "italic"),
                                  justify="center")

        alt = tk.Frame(self.kok, bg=_hex(ARKA))
        alt.pack(fill="x", padx=16, pady=(0, 16))
        self.giris = tk.Entry(alt, bg="#1a1a2a", fg="#e6e6f0", insertbackground="#e6e6f0",
                              relief="flat", font=("Segoe UI", 12))
        self.giris.pack(side="left", fill="x", expand=True, ipady=9, padx=(0, 8))
        self.giris.bind("<Return>", lambda e: self._gonder())
        self._ipucu_goster()
        self.giris.bind("<FocusIn>", lambda e: self._ipucu_sil())
        self.giris.bind("<FocusOut>", lambda e: self._ipucu_goster())
        gonder = tk.Label(alt, text="➤", fg="white", bg="#7c3aed", font=("Segoe UI", 14),
                          padx=14, pady=4, cursor="hand2")
        gonder.pack(side="right")
        gonder.bind("<Button-1>", lambda e: self._gonder())

    def _ipucu_goster(self):
        if not self.giris.get():
            self.giris.insert(0, "Yaz ya da konuş...")
            self.giris.configure(fg="#6b6890")
            self._ipucu = True

    def _ipucu_sil(self):
        if getattr(self, "_ipucu", False):
            self.giris.delete(0, "end")
            self.giris.configure(fg="#e6e6f0")
            self._ipucu = False

    # ------------------------------------------------------------ olaylar
    def _gonder(self):
        if getattr(self, "_ipucu", False):
            return
        metin = self.giris.get().strip()
        if metin:
            self.giris.delete(0, "end")
            self._yazili.put(metin)

    def _kureye_tiklandi(self):
        if self.durum_adi == "idle":
            self.tikla_dinle = True

    def _mikrofon_degistir(self):
        self.mikrofon_kapali = not self.mikrofon_kapali
        if self.mikrofon_kapali:
            self.mik_dugme.configure(text="🔇 Mikrofon kapalı", fg="#f87171")
        else:
            self.mik_dugme.configure(text="🎙 Mikrofon açık", fg="#8be9fd")

    def _uyandirma_tikla(self):
        yeni = not self.uyandirma_acik
        self._uyandirma_ciz(yeni)
        if self.uyandirma_degisti:
            self.uyandirma_degisti(yeni)

    def _uyandirma_ciz(self, acik):
        self.uyandirma_acik = acik
        if acik:
            self.uy_dugme.configure(text="🗣 “Martis” ile", fg="#fbbf24")
            DURUM_YAZILARI["idle"] = "“Martis” diye seslen ya da şekle tıkla"
        else:
            self.uy_dugme.configure(text="👂 Sürekli dinleme", fg="#c4b5fd")
            DURUM_YAZILARI["idle"] = "Seni dinliyorum, konuşabilirsin"
        if self.durum_adi == "idle":
            self.durum_yazisi.configure(text=DURUM_YAZILARI["idle"])

    # ------------------------------------------------------------ ayarlar paneli
    KISILIKLER = [
        ("😎 Kanka", "Benimle yakın bir arkadaş gibi, kanka gibi konuş. Samimi ve rahat ol, "
                    "'kanka', 'abi', 'eyvallah', 'hallederiz' gibi günlük ifadeler kullan. Resmi olma, "
                    "'siz' deme, 'sen' de. Ama yine saygılı ol ve işi düzgün yap."),
        ("🎩 Resmi", "Profesyonel ve kibar bir asistan gibi konuş. 'Siz' diye hitap et, düzgün ve net "
                    "cümleler kur, şaka yapma."),
        ("😂 Esprili", "Neşeli ve esprili ol; uygun yerlerde kısa espriler ve şakalar yap, "
                      "ama soruları yine doğru ve eksiksiz cevapla."),
        ("⚡ Kısa ve net", "Olabildiğince kısa ve net cevap ver. Gereksiz nezaket cümlesi, giriş ve "
                          "açıklama ekleme; sadece istenen şeyi söyle."),
        ("📚 Öğretmen", "Sabırlı bir öğretmen gibi davran. Konuları adım adım, örneklerle ve anlaşılır "
                       "anlat; gerekirse anlaşılmayan bir yer olup olmadığını sor."),
    ]

    def _ayarlari_ac(self):
        if self._ayar_cerceve is not None:
            return
        mevcut = self.ayar_getir() if self.ayar_getir else {}
        A, KUTU = _hex(ARKA), "#12121c"
        f = tk.Frame(self.kok, bg=A)
        f.place(x=0, y=0, relwidth=1, relheight=1)
        self._ayar_cerceve = f

        ust = tk.Frame(f, bg=A)
        ust.pack(fill="x", padx=20, pady=(16, 4))
        tk.Label(ust, text="⚙  Martis'in kişiliği", bg=A, fg="#e9e6ff",
                 font=("Segoe UI Semibold", 15)).pack(side="left")
        kapat = tk.Label(ust, text="✕", bg=A, fg="#9a96c8", font=("Segoe UI", 14), cursor="hand2")
        kapat.pack(side="right")
        kapat.bind("<Button-1>", lambda e: self._ayarlari_kapat())

        tk.Label(f, text="Nasıl konuşsun, nasıl davransın? Hazır birini seç ya da kendin yaz.",
                 bg=A, fg="#9a96c8", font=("Segoe UI", 10), wraplength=470, justify="left"
                 ).pack(anchor="w", padx=22, pady=(0, 8))

        hazir = tk.Frame(f, bg=A)
        hazir.pack(fill="x", padx=20)
        metin = tk.Text(f, height=7, bg="#1a1a2a", fg="#e6e6f0", insertbackground="#e6e6f0",
                        relief="flat", wrap="word", font=("Segoe UI", 11), padx=10, pady=8)

        def sec(aciklama):
            metin.delete("1.0", "end")
            metin.insert("1.0", aciklama)
        for i, (ad, aciklama) in enumerate(self.KISILIKLER):
            d = tk.Label(hazir, text=ad, bg="#1f1f33", fg="#e6e6f0", font=("Segoe UI", 10),
                         padx=10, pady=5, cursor="hand2")
            d.grid(row=i // 3, column=i % 3, padx=3, pady=3, sticky="we")
            d.bind("<Button-1>", lambda e, a=aciklama: sec(a))
        for k in range(3):
            hazir.grid_columnconfigure(k, weight=1)

        tk.Label(f, text="Kişilik / davranış (serbest yazı):", bg=A, fg="#c084fc",
                 font=("Segoe UI Semibold", 10)).pack(anchor="w", padx=22, pady=(12, 4))
        metin.pack(fill="x", padx=20)
        metin.insert("1.0", mevcut.get("kisilik", ""))

        tk.Label(f, text="Sana nasıl hitap etsin?  (ör. kanka, Mustafa, efendim)", bg=A, fg="#c084fc",
                 font=("Segoe UI Semibold", 10)).pack(anchor="w", padx=22, pady=(12, 4))
        hitap = tk.Entry(f, bg="#1a1a2a", fg="#e6e6f0", insertbackground="#e6e6f0", relief="flat",
                         font=("Segoe UI", 11))
        hitap.pack(fill="x", padx=20, ipady=7)
        hitap.insert(0, mevcut.get("hitap", ""))

        tk.Label(f, text="Ses:", bg=A, fg="#c084fc", font=("Segoe UI Semibold", 10)
                 ).pack(anchor="w", padx=22, pady=(12, 2))
        ses = tk.StringVar(value=mevcut.get("ses", "tr-TR-EmelNeural"))
        sesler = tk.Frame(f, bg=A)
        sesler.pack(anchor="w", padx=18)
        for ad, kod in [("👩 Emel (kadın)", "tr-TR-EmelNeural"), ("👨 Ahmet (erkek)", "tr-TR-AhmetNeural")]:
            tk.Radiobutton(sesler, text=ad, variable=ses, value=kod, bg=A, fg="#e6e6f0",
                           selectcolor="#1a1a2a", activebackground=A, activeforeground="white",
                           font=("Segoe UI", 10)).pack(side="left", padx=(0, 14))

        kesme = tk.BooleanVar(value=bool(mevcut.get("soz_kesme", True)))
        tk.Checkbutton(f, text="Konuşurken araya girersem sussun ve beni dinlesin",
                       variable=kesme, bg=A, fg="#e6e6f0", selectcolor="#1a1a2a", activebackground=A,
                       activeforeground="white", font=("Segoe UI", 10)).pack(anchor="w", padx=18, pady=(10, 0))
        tk.Label(f, text="İpucu: Hoparlörden kendi sesini duyup kendi kendine susuyorsa bunu kapat "
                         "ya da kulaklık kullan.", bg=A, fg="#6b6890", font=("Segoe UI", 9),
                 wraplength=470, justify="left").pack(anchor="w", padx=22)

        def kaydet(e=None):
            yeni = {"kisilik": metin.get("1.0", "end").strip(), "hitap": hitap.get().strip(),
                    "ses": ses.get(), "soz_kesme": kesme.get()}
            if self.ayarlar_kaydedildi:
                threading.Thread(target=self.ayarlar_kaydedildi, args=(yeni,), daemon=True).start()
            self._ayarlari_kapat()
            self.mesaj("sistem", "⚙ Ayarlar kaydedildi, bir sonraki cevaptan itibaren geçerli.")

        alt = tk.Frame(f, bg=A)
        alt.pack(fill="x", padx=20, pady=(16, 0))
        k = tk.Label(alt, text="Kaydet", bg="#7c3aed", fg="white", font=("Segoe UI Semibold", 12),
                     pady=9, cursor="hand2")
        k.pack(fill="x")
        k.bind("<Button-1>", kaydet)
        sifirla = tk.Label(alt, text="Varsayılan kişiliğe dön", bg=A, fg="#6b6890",
                           font=("Segoe UI", 9, "underline"), cursor="hand2")
        sifirla.pack(pady=(8, 0))
        sifirla.bind("<Button-1>", lambda e: (metin.delete("1.0", "end"), hitap.delete(0, "end")))

    def _ayarlari_kapat(self):
        if self._ayar_cerceve is not None:
            self._ayar_cerceve.destroy()
            self._ayar_cerceve = None

    # ------------------------------------------------------------ kayan baloncuk
    def _baloncuk_kur(self):
        SEFFAF = "#010102"
        b = tk.Toplevel(self.kok)
        b.overrideredirect(True)                 # cercevesiz
        b.attributes("-topmost", True)           # her zaman tum pencerelerin ustunde
        b.configure(bg=SEFFAF)
        try:
            b.attributes("-transparentcolor", SEFFAF)
        except tk.TclError:
            pass
        self.BALON = 104
        self.balon = b
        self.balon_tuval = tk.Canvas(b, width=self.BALON, height=self.BALON, bg=SEFFAF,
                                     highlightthickness=0, cursor="hand2")
        self.balon_tuval.pack()
        c, B = self.balon_tuval, self.BALON
        self._balon_halka = c.create_oval(4, 4, B - 4, B - 4, fill=_hex(ARKA), outline="#5b3cc4", width=3)
        self._balon_noktalar = [c.create_oval(0, 0, 0, 0, outline="") for _ in range(140)]
        ex, ey = self.kok.winfo_screenwidth(), self.kok.winfo_screenheight()
        b.geometry(f"+{ex - B - 28}+{ey - B - 90}")

        # surukle / tikla / sag tik menusu
        self._surukle = None
        c.bind("<ButtonPress-1>", self._balon_bas)
        c.bind("<B1-Motion>", self._balon_tasi)
        c.bind("<ButtonRelease-1>", self._balon_birak)
        menu = tk.Menu(b, tearoff=0, bg="#1a1a2a", fg="#e6e6f0", activebackground="#7c3aed",
                       activeforeground="white", bd=0)
        menu.add_command(label="🎙  Şimdi dinle", command=lambda: setattr(self, "tikla_dinle", True))
        menu.add_command(label="🪟  Pencereyi göster / gizle", command=self._pencere_degistir)
        menu.add_command(label="🔇  Mikrofonu aç / kapat", command=self._mikrofon_degistir)
        menu.add_separator()
        menu.add_command(label="⏻  Martis'i kapat", command=self._kapat)
        c.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))

        # konusma balonu (son cevabi kisaca gosterir)
        self.tost = tk.Toplevel(self.kok)
        self.tost.overrideredirect(True)
        self.tost.attributes("-topmost", True)
        self.tost.configure(bg="#24243a")
        self.tost_yazi = tk.Label(self.tost, bg="#161624", fg="#eee8ff", font=("Segoe UI", 10),
                                  wraplength=280, justify="left", padx=12, pady=8)
        self.tost_yazi.pack(padx=1, pady=1)
        self.tost.withdraw()
        self.tost.bind("<Button-1>", lambda e: self.tost.withdraw())
        self._tost_zaman = None
        self.kok.after(2000, self._ustte_tut)

    def _ustte_tut(self):
        """Bazi tam ekran uygulamalar ustte olmayi calar; periyodik olarak geri al."""
        if self.kapatildi:
            return
        try:
            self.balon.attributes("-topmost", True)
            self.balon.lift()
        except tk.TclError:
            return
        self.kok.after(2000, self._ustte_tut)

    def _balon_bas(self, e):
        self._surukle = (e.x_root, e.y_root, self.balon.winfo_x(), self.balon.winfo_y(), False)

    def _balon_tasi(self, e):
        if not self._surukle:
            return
        x0, y0, bx, by, _ = self._surukle
        dx, dy = e.x_root - x0, e.y_root - y0
        if abs(dx) + abs(dy) > 4:
            self._surukle = (x0, y0, bx, by, True)
            self.balon.geometry(f"+{bx + dx}+{by + dy}")
            if self.tost.winfo_viewable():
                self._tost_konumla()

    def _balon_birak(self, e):
        tasindi = self._surukle and self._surukle[4]
        self._surukle = None
        if not tasindi:                       # tiklandi: pencereyi ac/kapat
            self._pencere_degistir()

    def _pencere_degistir(self):
        if self.kok.state() in ("withdrawn", "iconic"):
            self.kok.deiconify()
            self.kok.lift()
            self.kok.focus_force()
        else:
            self._gizle()

    def _gizle(self):
        self.kok.withdraw()
        self._tost_goster("Arka plandayım. Pencere için bana tıkla, kapatmak için sağ tıkla.")

    def _tost_konumla(self):
        self.tost.update_idletasks()
        g, y = self.tost.winfo_reqwidth(), self.tost.winfo_reqheight()
        bx, by = self.balon.winfo_x(), self.balon.winfo_y()
        x = bx - g - 8 if bx - g - 8 > 0 else bx + self.BALON + 8
        self.tost.geometry(f"+{x}+{by + self.BALON // 2 - y // 2}")

    def _tost_goster(self, metin, sure_ms=7000):
        if len(metin) > 220:
            metin = metin[:217].rsplit(" ", 1)[0] + "…"
        self.tost_yazi.configure(text=metin)
        self._tost_konumla()
        self.tost.deiconify()
        self.tost.lift()
        if self._tost_zaman:
            self.kok.after_cancel(self._tost_zaman)
        self._tost_zaman = self.kok.after(sure_ms, self.tost.withdraw)

    def _balon_ciz(self, noktalar):
        c, B = self.balon_tuval, self.BALON
        m = B / 2
        c.itemconfigure(self._balon_halka, outline=_hex(_karistir(ARKA, self._renk[1][0], 0.55 + 0.45 * self._seviye)))
        secilen = noktalar[::2][:len(self._balon_noktalar)]  # yarisi yeterli
        for oge, (_, dx, dy, boy, renk) in zip(self._balon_noktalar, secilen):
            x, y, r = m + dx * 0.24, m + dy * 0.24, max(1.1, boy * 0.42)
            c.coords(oge, x - r, y - r, x + r, y + r)
            c.itemconfigure(oge, fill=_hex(renk))

    def _kapat(self):
        self.kapatildi = True
        self.kok.destroy()

    # ------------------------------------------------------------ thread-guvenli API
    def durum(self, ad: str):
        """'idle' | 'listening' | 'thinking' | 'speaking'"""
        self.durum_adi = ad
        if ad != "speaking":
            self._zarf = None
        self._kuyruk.put(("durum", ad))

    def mesaj(self, kim: str, metin: str):
        """kim: 'sen' | 'asistan' | 'sistem'"""
        self._kuyruk.put(("mesaj", kim, metin))

    def konusma_zarfi(self, zarf, adim: float, baslangic: float):
        """Konusmanin ses seviyesi dizisi (0..1). None ise yapay dalga kullanilir."""
        self._zarf, self._zarf_adim, self._zarf_bas = zarf, adim, baslangic

    def uyandirma_goster(self, acik: bool):
        self._kuyruk.put(("uyandirma", acik))

    def onay_iste(self, baslik: str, metin: str) -> bool:
        """Asistan thread'inden cagrilir; kullaniciya Evet/Hayir sorar ve cevabi bekler."""
        olay, sonuc = threading.Event(), [False]
        self._kuyruk.put(("onay", baslik, metin, olay, sonuc))
        while not olay.wait(0.2):
            if self.kapatildi:
                return False
        return sonuc[0]

    def yazili_al(self):
        try:
            return self._yazili.get_nowait()
        except queue.Empty:
            return None

    def calistir(self):
        self.kok.mainloop()

    # ------------------------------------------------------------ ic isler
    def _kuyrugu_isle(self):
        try:
            while True:
                is_ = self._kuyruk.get_nowait()
                if is_[0] == "durum":
                    self.durum_yazisi.configure(text=DURUM_YAZILARI.get(is_[1], ""))
                    if is_[1] == "thinking":
                        self._dusunme_goster()
                    else:
                        self._dusunme_kaldir()
                elif is_[0] == "mesaj":
                    self._dusunme_kaldir()
                    self._mesaj_ekle(is_[1], is_[2])
                    if is_[1] == "asistan" and self.kok.state() in ("withdrawn", "iconic"):
                        self._tost_goster(is_[2])
                elif is_[0] == "uyandirma":
                    self._uyandirma_ciz(is_[1])
                elif is_[0] == "onay":
                    _, baslik, metin, olay, sonuc = is_
                    self.kok.deiconify()
                    self.kok.lift()
                    sonuc[0] = messagebox.askyesno(baslik, metin, parent=self.kok)
                    olay.set()
                elif is_[0] == "anahtar":
                    self._anahtar_ekrani_kur(is_[1])
        except queue.Empty:
            pass
        if not self.kapatildi:
            self.kok.after(50, self._kuyrugu_isle)

    def _mesaj_ekle(self, kim, metin):
        s = self.sohbet
        s.configure(state="normal")
        if kim == "sistem":
            s.insert("end", metin + "\n", "sistem")
        else:
            ad = "Sen" if kim == "sen" else "Martis"
            s.insert("end", ad + "\n", kim + "_ad")
            s.insert("end", metin + "\n\n", kim)
        s.configure(state="disabled")
        s.see("end")

    # ------------------------------------------------------------ "dusunuyor" gostergesi
    def _dusunme_goster(self):
        if self._dusunuyor:
            return
        self._dusunuyor = True
        s = self.sohbet
        s.mark_set("dus_bas", "end-1c")
        s.mark_gravity("dus_bas", "left")
        self._dusunme_adim = 0
        self._dusunme_ciz()

    def _dusunme_ciz(self):
        if not self._dusunuyor or self.kapatildi:
            return
        s = self.sohbet
        noktalar = ["●○○", "●●○", "●●●", "○●●", "○○●", "○○○"][self._dusunme_adim % 6]
        gecen = int(time.time() - self._dusunme_bas) if self._dusunme_adim else 0
        if self._dusunme_adim == 0:
            self._dusunme_bas = time.time()
        sure = f"  ({gecen} sn)" if gecen >= 3 else ""
        s.configure(state="normal")
        s.delete("dus_bas", "end-1c")
        s.insert("end", f"✦ Martis düşünüyor  {noktalar}{sure}\n", "dusunme")
        s.configure(state="disabled")
        s.see("end")
        self._dusunme_adim += 1
        self.kok.after(250, self._dusunme_ciz)

    def _dusunme_kaldir(self):
        if not self._dusunuyor:
            return
        self._dusunuyor = False
        s = self.sohbet
        s.configure(state="normal")
        s.delete("dus_bas", "end-1c")
        s.configure(state="disabled")

    # ------------------------------------------------------------ API anahtari kurulum ekrani
    def anahtar_iste(self, hata=None):
        """Asistan thread'inden cagrilir. Kullanici anahtari girene kadar bekler.
        Girilen anahtari, 'Simdilik gec' denirse None dondurur."""
        self._anahtar_olay = threading.Event()
        self._anahtar_sonuc = None
        self._kuyruk.put(("anahtar", hata))
        while not self._anahtar_olay.wait(0.2):
            if self.kapatildi:
                return None
        return self._anahtar_sonuc

    def anahtar_kontrol_ediliyor(self):
        self._kuyruk.put(("anahtar", "__kontrol__"))

    def _anahtar_bitir(self, sonuc):
        self._anahtar_sonuc = sonuc
        if self._anahtar_cerceve is not None:
            self._anahtar_cerceve.destroy()
            self._anahtar_cerceve = None
        self._anahtar_olay.set()

    def _anahtar_ekrani_kur(self, hata):
        if hata == "__kontrol__":
            if self._anahtar_cerceve is not None:
                self._anahtar_hata.configure(text="⏳ Anahtar kontrol ediliyor...", fg="#f5b84b")
            return
        if self._anahtar_cerceve is not None:
            self._anahtar_cerceve.destroy()
        A = _hex(ARKA)
        f = tk.Frame(self.kok, bg=A)
        f.place(x=0, y=0, relwidth=1, relheight=1)
        self._anahtar_cerceve = f

        tk.Label(f, text="🔑", bg=A, fg="white", font=("Segoe UI Emoji", 34)).pack(pady=(26, 0))
        tk.Label(f, text="Gemini API anahtarı gerekli", bg=A, fg="#e9e6ff",
                 font=("Segoe UI Semibold", 17)).pack()
        tk.Label(f, text="Asistanın beyni Google Gemini. Anahtar ücretsiz, kredi kartı gerekmez.",
                 bg=A, fg="#9a96c8", font=("Segoe UI", 10), wraplength=440).pack(pady=(4, 14))

        kutu = tk.Frame(f, bg="#12121c", highlightbackground="#24243a", highlightthickness=1)
        kutu.pack(fill="x", padx=22)
        tk.Label(kutu, text="Anahtarın yoksa adım adım:", bg="#12121c", fg="#c084fc",
                 font=("Segoe UI Semibold", 11)).pack(anchor="w", padx=14, pady=(12, 6))
        for i, adim in enumerate(ANAHTAR_ADIMLARI, 1):
            satir = tk.Frame(kutu, bg="#12121c")
            satir.pack(fill="x", padx=14, pady=3)
            tk.Label(satir, text=str(i), bg="#7c3aed", fg="white", width=2,
                     font=("Segoe UI Semibold", 10)).pack(side="left", anchor="n", padx=(0, 10))
            tk.Label(satir, text=adim, bg="#12121c", fg="#e6e6f0", font=("Segoe UI", 10),
                     wraplength=380, justify="left").pack(side="left", anchor="w")
        ac = tk.Label(kutu, text="🌐  Google AI Studio'yu aç", bg="#1f2a44", fg="#8be9fd",
                      font=("Segoe UI Semibold", 11), pady=8, cursor="hand2")
        ac.pack(fill="x", padx=14, pady=(12, 14))
        ac.bind("<Button-1>", lambda e: webbrowser.open(ANAHTAR_SAYFASI))

        tk.Label(f, text="API anahtarın:", bg=A, fg="#e6e6f0",
                 font=("Segoe UI Semibold", 11)).pack(anchor="w", padx=24, pady=(16, 4))
        satir = tk.Frame(f, bg=A)
        satir.pack(fill="x", padx=22)
        giris = tk.Entry(satir, bg="#1a1a2a", fg="#e6e6f0", insertbackground="#e6e6f0",
                         relief="flat", font=("Consolas", 12), show="•")
        giris.pack(side="left", fill="x", expand=True, ipady=9)
        goz = tk.Label(satir, text="👁", bg="#1a1a2a", fg="#9a96c8", font=("Segoe UI Emoji", 12),
                       padx=10, pady=5, cursor="hand2")
        goz.pack(side="right")
        goz.bind("<Button-1>", lambda e: giris.configure(show="" if giris.cget("show") else "•"))
        giris.focus_set()

        def yapistir(e=None):
            try:
                giris.delete(0, "end")
                giris.insert(0, self.kok.clipboard_get().strip())
            except tk.TclError:
                pass
            return "break"
        giris.bind("<Button-3>", yapistir)  # sag tikla yapistir

        self._anahtar_hata = tk.Label(f, text=hata or "İpucu: kutuya sağ tıklarsan panodakini yapıştırır.",
                                      bg=A, fg="#f87171" if hata else "#6b6890",
                                      font=("Segoe UI", 10), wraplength=460, justify="left")
        self._anahtar_hata.pack(anchor="w", padx=24, pady=(6, 0))

        def kaydet(e=None):
            k = giris.get().strip()
            if len(k) < 20:
                self._anahtar_hata.configure(text="Bu bir API anahtarına benzemiyor, tekrar kopyalayıp yapıştır.",
                                             fg="#f87171")
                return
            self._anahtar_bitir(k)
        giris.bind("<Return>", kaydet)

        alt = tk.Frame(f, bg=A)
        alt.pack(fill="x", padx=22, pady=(14, 0))
        kaydet_d = tk.Label(alt, text="Kaydet ve Başla", bg="#7c3aed", fg="white",
                            font=("Segoe UI Semibold", 12), pady=9, cursor="hand2")
        kaydet_d.pack(fill="x")
        kaydet_d.bind("<Button-1>", kaydet)
        gec = tk.Label(alt, text="Şimdilik geç (sadece temel komutlar çalışır)", bg=A, fg="#6b6890",
                       font=("Segoe UI", 9, "underline"), cursor="hand2")
        gec.pack(pady=(8, 0))
        gec.bind("<Button-1>", lambda e: self._anahtar_bitir(None))

    def _hedef_seviye(self, t):
        d = self.durum_adi
        if d == "speaking":
            if self._zarf is not None and len(self._zarf):
                i = int((time.time() - self._zarf_bas) / self._zarf_adim)
                return float(self._zarf[i]) * 0.95 if 0 <= i < len(self._zarf) else 0.05
            return 0.35 + 0.35 * abs(math.sin(t * 7.3)) * (0.6 + 0.4 * random.random())
        if d == "listening":
            return 0.18 + min(1.0, self.mikrofon_seviyesi) * 0.8
        if d == "thinking":
            return 0.22 + 0.06 * math.sin(t * 4)
        return 0.06 + 0.04 * math.sin(t * 1.4) + min(0.3, self.mikrofon_seviyesi * 0.25)

    # ------------------------------------------------------------ 3D cizim
    def _sahne_kur(self):
        """Ogeleri bir kez olusturur; her karede sadece konum/renk guncellenir (hizli)."""
        c = self.tuval
        self._parilti = [c.create_oval(0, 0, 0, 0, outline="", fill=_hex(ARKA)) for _ in range(10)]
        self._yaylar = [c.create_arc(0, 0, 0, 0, style="arc", width=2, state="hidden") for _ in range(3)]
        # 3D trefoil dugum (torus knot p=2, q=3) uzerinde parcaciklar + egik bir yorunge halkasi
        self._dugum = []
        N = 240
        for i in range(N):
            u = i / N * 2 * math.pi
            r = 2 + math.cos(3 * u)
            self._dugum.append((r * math.cos(2 * u), r * math.sin(2 * u), math.sin(3 * u) * 1.15, u, i / N))
        self._halka = []
        for i in range(70):
            u = i / 70 * 2 * math.pi
            self._halka.append((3.9 * math.cos(u), 3.9 * math.sin(u) * 0.25, 3.9 * math.sin(u), u, -1))
        self._parcaciklar = [c.create_oval(0, 0, 0, 0, outline="") for _ in range(len(self._dugum) + len(self._halka))]
        self._aci_x, self._aci_y = 0.5, 0.0

    def _kare(self):
        if self.kapatildi:
            return
        if not hasattr(self, "_parcaciklar"):
            self._sahne_kur()
        t = time.time() - self._t0
        hedef = self._hedef_seviye(t)
        hiz = 0.45 if hedef > self._seviye else 0.15   # hizli yuksel, yavas son
        self._seviye += (hedef - self._seviye) * hiz
        sev = self._seviye
        d = self.durum_adi

        p = PALETLER.get(d, PALETLER["idle"])
        k = 0.08
        self._renk[0] = _karistir(self._renk[0], p[0], k)
        self._renk[1] = [_karistir(self._renk[1][i], p[1][i], k) for i in range(3)]
        self._renk[2] = _karistir(self._renk[2], p[2], k)
        renkler = self._renk[1]

        c = self.tuval
        g = c.winfo_width() or 440
        cx, cy = g / 2, 200

        # yumusak arka parilti
        for i, oge in enumerate(self._parilti):
            r = 70 + (10 - i) * (11 + 9 * sev)
            guc = ((i + 1) / 10) ** 3 * 0.16   # hafif sis, kure gibi gorunmesin
            c.coords(oge, cx - r, cy - r, cx + r, cy + r)
            c.itemconfigure(oge, fill=_hex(_karistir(ARKA, self._renk[0], guc)))

        # donus hizi duruma gore
        donus = {"thinking": 2.4, "taniyor": 1.6, "speaking": 0.9, "listening": 0.7}.get(d, 0.35)
        self._aci_y += 0.033 * donus
        self._aci_x = 0.55 + 0.25 * math.sin(t * 0.4)
        sy, cyy = math.sin(self._aci_y), math.cos(self._aci_y)
        sx, cxx = math.sin(self._aci_x), math.cos(self._aci_x)

        olcek = 30 + 12 * sev
        dalga = 0.06 + 0.45 * sev
        noktalar = []
        for (x, y, z, u, oran) in self._dugum + self._halka:
            if oran >= 0:   # dugum: konusurken dalgalanir
                f = 1 + dalga * math.sin(6 * u - t * 7) * 0.5 + 0.12 * sev * math.sin(3 * u + t * 3)
                x, y, z = x * f, y * f, z * f
            else:           # halka: kendi etrafinda doner
                a = u + t * (0.6 + 1.5 * sev)
                x, z = 3.9 * math.cos(a), 3.9 * math.sin(a)
            # dondur (Y sonra X ekseni)
            x, z = x * cyy + z * sy, -x * sy + z * cyy
            y, z = y * cxx - z * sx, y * sx + z * cxx
            pers = 9 / (9 + z)
            px, py = cx + x * olcek * pers, cy + y * olcek * pers
            derinlik = max(0.0, min(1.0, (z + 4) / 8))      # 0 yakin, 1 uzak
            if oran >= 0:
                bolum = oran * 3
                i0 = int(bolum) % 3
                renk = _karistir(renkler[i0], renkler[(i0 + 1) % 3], bolum - int(bolum))
                renk = _karistir(renk, self._renk[2], max(0, 0.5 - derinlik) * 0.9)
                boy = (2.2 + 3.2 * sev) * pers * (1.25 - 0.5 * derinlik)
            else:
                renk = self._renk[2]
                boy = 1.3 * pers
            renk = _karistir(ARKA, renk, 0.95 - 0.6 * derinlik)
            noktalar.append((z, px, py, boy, renk))

        noktalar.sort(key=lambda n: -n[0])   # uzaktan yakina ciz
        self._balon_ciz([(z, px - cx, py - cy, boy, renk) for z, px, py, boy, renk in noktalar])
        for oge, (_, px, py, boy, renk) in zip(self._parcaciklar, noktalar):
            c.coords(oge, px - boy, py - boy, px + boy, py + boy)
            c.itemconfigure(oge, fill=_hex(renk))

        # dusunurken donen yaylar
        for j, oge in enumerate(self._yaylar):
            if d == "thinking":
                r = 150 + j * 10
                c.coords(oge, cx - r, cy - r, cx + r, cy + r)
                c.itemconfigure(oge, state="normal", start=(t * (140 + j * 60) + j * 120) % 360,
                                extent=60 + j * 20, outline=_hex(_karistir(ARKA, renkler[j], 0.8)))
            else:
                c.itemconfigure(oge, state="hidden")
        for oge in self._yaylar:
            c.tag_raise(oge)

        self.kok.after(33, self._kare)

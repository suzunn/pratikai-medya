#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
duzenle.py - Dağınık bir klasörü yerinde düzenler (yalnız standart kütüphane).

Kullanım:
    python duzenle.py daginik --dene     # hiçbir şeye dokunmadan ne yapacağını raporlar
    python duzenle.py daginik            # gerçekten taşır
    python duzenle.py daginik --geri-al daginik/duzenle_kayit_20261123-101500.csv [--dene]

Kurallar:
  * Tür klasörleri: Belgeler (pdf), Fotoğraflar (jpg/jpeg/png), Notlar (txt),
    Tablolar (csv), Diğer (geri kalan). İçlerinde değiştirilme yılına göre alt klasör.
  * Ad biçimi: YYYY-AA-GG_ad.uzanti (küçük harf, boşluk/alt çizgi yerine tire,
    "(1)", "- Kopya", "copy" gibi ekler atılır, .jpeg -> .jpg).
  * Aynı ad çıkarsa -2, -3 ... eklenir; hiçbir dosyanın üzerine yazılmaz.
  * Aynı içerikli (SHA-256) dosyalardan en eskisi yerine gider, diğerleri kopyalar/ klasörüne.
  * Hiçbir dosya silinmez. Her taşıma klasörün içindeki duzenle_kayit_*.csv dosyasına yazılır.
  * Taşıma sonucu boşalan alt klasörler kaldırılır (yalnız gerçekten boşsa;
    istemezseniz --bos-klasorleri-birak).
  * Yerleşmiş dosyalara (Tür/YYYY/YYYY-AA-GG_ad.uz) ve kopyalar/ içine ikinci çalıştırmada dokunulmaz.
"""

import argparse
import csv
import hashlib
import os
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime

# --------------------------------------------------------------------------- ayarlar

TURLER = {
    ".pdf": "Belgeler",
    ".jpg": "Fotoğraflar",
    ".png": "Fotoğraflar",
    ".txt": "Notlar",
    ".csv": "Tablolar",
}
DIGER = "Diğer"
KOPYALAR = "kopyalar"
KAYIT_ONEKI = "duzenle_kayit_"
KAYIT_BASLIK = ["eski_yol", "yeni_yol"]
# İşletim sisteminin kendi ürettiği küçük dosyalar: yerinde bırakılır.
SISTEM_DOSYALARI = {"thumbs.db", "desktop.ini", ".ds_store"}

# Kopya ekleri (küçük harfe çevrildikten sonra uygulanır, sonuç değişmeyene dek tekrarlanır)
KOPYA_EKLERI = [
    re.compile(r"\s*\(\d+\)$"),                                         # "ad (1)", "ad(2)"
    re.compile(r"[\s_-]+(?:kopyas[ıi]|kopya|copy)(?:[\s_-]*\(?\d+\)?)?$"),  # "ad - Kopya (2)", "ad copy 3", "ad kopyası"
]
KOPYA_ONEKI = re.compile(r"^copy of[\s_-]+")                            # "Copy of ad"
TARIH_ONEKI = re.compile(r"^(\d{4})-(\d{2})-(\d{2})_")

nc = os.path.normcase  # Windows'ta büyük/küçük harf duyarsız karşılaştırma için


# --------------------------------------------------------------------------- ad işlemleri

def kucuk(metin):
    # Python "İ".lower() -> "i̇" (noktalı birleşik karakter) verir; düz "i" olsun.
    return metin.replace("İ", "i").lower()


def kopya_eklerini_at(kok):
    onceki = None
    while onceki != kok:
        onceki = kok
        kok = KOPYA_ONEKI.sub("", kok)
        for desen in KOPYA_EKLERI:
            kok = desen.sub("", kok)
        kok = kok.strip()
    return kok


def kopya_isareti_var(dosya_adi):
    kok = kucuk(os.path.splitext(dosya_adi)[0]).strip()
    return kopya_eklerini_at(kok) != kok


def uzanti_duzelt(uzanti):
    u = uzanti.lower()
    return ".jpg" if u == ".jpeg" else u


def tur_bul(uzanti):
    return TURLER.get(uzanti_duzelt(uzanti), DIGER)


def yeni_ad(dosya_adi, tarih):
    """dosya_adi -> 'YYYY-AA-GG_ad.uz'. tarih: 'YYYY-AA-GG'."""
    kok, uzanti = os.path.splitext(unicodedata.normalize("NFC", dosya_adi))
    k = kopya_eklerini_at(kucuk(kok))
    k = re.sub(r"[\s_]+", "-", k)
    k = re.sub(r"-{2,}", "-", k)
    k = k.strip("-. ")
    # Ad zaten aynı tarihle başlıyorsa tarihi iki kez yazma
    if k == tarih:
        k = ""
    elif k.startswith(tarih + "-"):
        k = k[len(tarih) + 1:].strip("-. ")
    if not k:
        k = "adsiz"
    return f"{tarih}_{k}{uzanti_duzelt(uzanti)}"


def yerlesmis_mi(parcalar):
    """Göreli yol parçaları Tür/YYYY/YYYY-AA-GG_ad.uz biçiminde ve ad zaten düzgünse True."""
    if len(parcalar) != 3:
        return False
    tur, yil, ad = parcalar
    m = TARIH_ONEKI.match(ad)
    if not m or m.group(1) != yil:
        return False
    if nc(tur) != nc(tur_bul(os.path.splitext(ad)[1])):
        return False
    return yeni_ad(ad, ad[:10]) == ad


# --------------------------------------------------------------------------- yardımcılar

class Dosya:
    __slots__ = ("yol", "ad", "parcalar", "boyut", "mtime", "tarih", "durum",
                 "kopya_isareti", "ozet", "asil")

    def __init__(self, yol, ad, parcalar):
        self.yol = yol
        self.ad = ad
        self.parcalar = parcalar
        self.boyut = 0
        self.mtime = 0.0
        self.tarih = "1970-01-01"
        self.durum = "duzenlenecek"
        self.kopya_isareti = kopya_isareti_var(ad)
        self.ozet = None
        self.asil = None  # kopyaysa, asıl sayılan Dosya

    def sira(self):
        # En eski önce; eşitse adında kopya eki olmayan, sonra kısa ad, sonra yol.
        return (self.mtime, self.kopya_isareti, len(self.ad), nc(self.yol))


def goreli(kok, yol):
    return os.path.relpath(yol, kok).replace(os.sep, "/")


def sha256_ozet(yol):
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for parca in iter(lambda: f.read(1 << 20), b""):
            h.update(parca)
    return h.hexdigest()


def bos_ad_bul(dizin, ad, kaynak, dolu):
    """dizin içinde kullanılmayan bir ad bulur: ad, ad-2, ad-3 ..."""
    kok, uz = os.path.splitext(ad)
    kaynak_nc = nc(kaynak)
    n = 1
    while True:
        aday = os.path.join(dizin, ad if n == 1 else f"{kok}-{n}{uz}")
        a = nc(aday)
        # Dosyanın kendi yeri (yalnız büyük/küçük harf farkı) kabul; başka dosya varsa geç.
        if a == kaynak_nc or (a not in dolu and not os.path.lexists(aday)):
            return aday
        n += 1


class Kayitci:
    """Her taşımayı hemen CSV'ye yazar (yarıda kesilse bile kayıt eksiksiz kalır)."""

    def __init__(self, kok, ek=""):
        self.kok = kok
        self.ek = ek
        self.yol = None
        self._f = None
        self._w = None

    def yaz(self, eski, yeni):
        if self._f is None:
            damga = datetime.now().strftime("%Y%m%d-%H%M%S")
            n = 1
            while True:
                ad = f"{KAYIT_ONEKI}{damga}{self.ek}{'' if n == 1 else f'-{n}'}.csv"
                self.yol = os.path.join(self.kok, ad)
                if not os.path.lexists(self.yol):
                    break
                n += 1
            self._f = open(self.yol, "x", newline="", encoding="utf-8-sig")
            self._w = csv.writer(self._f)
            self._w.writerow(KAYIT_BASLIK)
        self._w.writerow([goreli(self.kok, eski), goreli(self.kok, yeni)])
        self._f.flush()

    def kapat(self):
        if self._f is not None:
            self._f.close()


def bos_ustleri_kaldir(dizin, kok):
    """Taşıma sonrası boşalan klasörleri köke kadar kaldırır. os.rmdir dolu klasörü asla silmez."""
    kaldirilan = 0
    kok_nc = nc(os.path.abspath(kok))
    d = os.path.abspath(dizin)
    while nc(d) != kok_nc and nc(d).startswith(kok_nc + os.sep):
        try:
            os.rmdir(d)
        except OSError:
            break
        kaldirilan += 1
        d = os.path.dirname(d)
    return kaldirilan


# --------------------------------------------------------------------------- tarama ve plan

def tara(kok, hatalar):
    betik_nc = nc(os.path.abspath(__file__))
    dosyalar, dolu = [], set()

    def yuruyus_hatasi(e):
        hatalar.append(f"Klasör okunamadı: {e}")

    for dizin, altlar, adlar in os.walk(kok, onerror=yuruyus_hatasi):
        altlar.sort()
        g = os.path.relpath(dizin, kok)
        dizin_parcalari = [] if g == "." else g.split(os.sep)
        for ad in sorted(adlar):
            yol = os.path.join(dizin, ad)
            dolu.add(nc(yol))
            d = Dosya(yol, ad, dizin_parcalari + [ad])
            dosyalar.append(d)

            if dizin_parcalari and nc(dizin_parcalari[0]) == nc(KOPYALAR):
                d.durum = "kopyalar"
            elif not dizin_parcalari and ad.startswith(KAYIT_ONEKI) and ad.lower().endswith(".csv"):
                d.durum = "atlandi"          # önceki çalıştırmaların kayıtları
            elif ad.lower() in SISTEM_DOSYALARI or nc(yol) == betik_nc:
                d.durum = "atlandi"
            elif os.path.islink(yol):
                d.durum = "atlandi"
            elif yerlesmis_mi(d.parcalar):
                d.durum = "yerlesmis"

            if d.durum in ("duzenlenecek", "yerlesmis"):
                try:
                    st = os.stat(yol)
                except OSError as e:
                    hatalar.append(f"Okunamadı, atlandı: {goreli(kok, yol)} ({e})")
                    d.durum = "atlandi"
                    continue
                d.boyut = st.st_size
                d.mtime = st.st_mtime
                try:
                    d.tarih = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d")
                except (OverflowError, OSError, ValueError):
                    d.tarih = "1970-01-01"
    return dosyalar, dolu


def kopyalari_bul(kok, dosyalar, hatalar):
    duzenlenecek = [d for d in dosyalar if d.durum == "duzenlenecek"]
    yerlesmis = [d for d in dosyalar if d.durum == "yerlesmis"]

    # Önce boyuta göre grupla; yalnız boyutu çakışanların özetini hesapla.
    boyuta_gore = defaultdict(list)
    for d in duzenlenecek + yerlesmis:
        if d.boyut > 0:  # boş dosyalar birbirinin kopyası sayılmaz
            boyuta_gore[d.boyut].append(d)

    hesaplanacak = [d for grup in boyuta_gore.values()
                    if len(grup) > 1 and any(x.durum == "duzenlenecek" for x in grup)
                    for d in grup]
    if hesaplanacak:
        print(f"{len(hesaplanacak)} dosyanın SHA-256 özeti hesaplanıyor...")

    ozete_gore = defaultdict(list)
    for d in hesaplanacak:
        try:
            d.ozet = sha256_ozet(d.yol)
        except OSError as e:
            hatalar.append(f"Özet hesaplanamadı (kopya denetimi yapılmadı): {goreli(kok, d.yol)} ({e})")
            continue
        ozete_gore[(d.boyut, d.ozet)].append(d)

    for grup in ozete_gore.values():
        if len(grup) < 2:
            continue
        # Daha önce yerleşmiş bir dosya varsa asıl odur (yerleşmişlere dokunulmaz).
        yer = [d for d in grup if d.durum == "yerlesmis"]
        asil = min(yer or grup, key=Dosya.sira)
        for d in grup:
            if d is not asil and d.durum == "duzenlenecek":
                d.asil = asil


def planla(kok, dosyalar, dolu):
    plan = []
    for d in sorted((x for x in dosyalar if x.durum == "duzenlenecek"), key=Dosya.sira):
        ad = yeni_ad(d.ad, d.tarih)
        if d.asil is not None:
            hedef_dizin = os.path.join(kok, KOPYALAR)
        else:
            hedef_dizin = os.path.join(kok, tur_bul(os.path.splitext(ad)[1]), d.tarih[:4])
        hedef = bos_ad_bul(hedef_dizin, ad, d.yol, dolu)
        if hedef == d.yol:
            d.durum = "yerlesmis"
            continue
        dolu.add(nc(hedef))
        plan.append((d, hedef))
    return plan


# --------------------------------------------------------------------------- çalıştırma

def duzenle(kok, dene, bos_birak):
    baslangic = time.perf_counter()
    hatalar = []
    print(f"Taranıyor: {kok}")
    dosyalar, dolu = tara(kok, hatalar)
    durumlar = Counter(d.durum for d in dosyalar)
    print(f"{len(dosyalar)} dosya bulundu.")

    kopyalari_bul(kok, dosyalar, hatalar)
    plan = planla(kok, dosyalar, dolu)

    hedef_sayilari = Counter()
    kopya_sayisi = 0
    kaldirilan_klasor = 0
    kesildi = False
    kayitci = None if dene else Kayitci(kok)

    print()
    print("Yapılacaklar (deneme, hiçbir şey değişmeyecek):" if dene else "Taşınıyor:")
    try:
        for d, hedef in plan:
            if not dene:
                try:
                    if not os.path.lexists(d.yol):
                        raise FileNotFoundError("kaynak dosya artık yok")
                    os.makedirs(os.path.dirname(hedef), exist_ok=True)
                    if os.path.lexists(hedef) and nc(hedef) != nc(d.yol):
                        # Bu arada başka bir dosya oraya gelmişse yeni ad bul
                        hedef = bos_ad_bul(os.path.dirname(hedef), os.path.basename(hedef), d.yol, dolu)
                        dolu.add(nc(hedef))
                    os.rename(d.yol, hedef)  # Windows'ta hedef varsa hata verir, üzerine yazmaz
                except OSError as e:
                    hatalar.append(f"Taşınamadı: {goreli(kok, d.yol)} -> {goreli(kok, hedef)} ({e})")
                    continue
                kayitci.yaz(d.yol, hedef)
                if not bos_birak:
                    kaldirilan_klasor += bos_ustleri_kaldir(os.path.dirname(d.yol), kok)

            hedef_sayilari[goreli(kok, os.path.dirname(hedef))] += 1
            if d.asil is not None:
                kopya_sayisi += 1
                print(f"  KOPYA  {goreli(kok, d.yol)} -> {goreli(kok, hedef)}"
                      f"   (aynısı: {goreli(kok, d.asil.yol)})")
            else:
                print(f"  TAŞI   {goreli(kok, d.yol)} -> {goreli(kok, hedef)}")
    except KeyboardInterrupt:
        kesildi = True
    finally:
        if kayitci:
            kayitci.kapat()

    if not plan:
        print("  (taşınacak dosya yok)")

    sure = time.perf_counter() - baslangic
    tasinan = sum(hedef_sayilari.values())

    print()
    print("=" * 60)
    print("ÖZET" + ("  (DENEME - hiçbir dosyaya dokunulmadı)" if dene else ""))
    if kesildi:
        print("!! İşlem kullanıcı tarafından yarıda kesildi.")
    print("=" * 60)
    print(f"Bulunan dosya                 : {len(dosyalar)}")
    print(f"  zaten yerinde (dokunulmadı) : {durumlar['yerlesmis']}")
    print(f"  kopyalar/ içinde zaten      : {durumlar['kopyalar']}")
    print(f"  atlanan (sistem/kayıt vb.)  : {durumlar['atlandi']}")
    print(f"{('Taşınacak dosya' if dene else 'Taşınan dosya'):<30}: {tasinan}")
    for klasor in sorted(hedef_sayilari, key=lambda k: (k == KOPYALAR, k)):
        print(f"  {klasor:<28}: {hedef_sayilari[klasor]}")
    print(f"Ayrılan kopya                 : {kopya_sayisi}")
    if dene:
        print("Boşalan alt klasörler         : " +
              ("kaldırılmayacak" if bos_birak else "gerçek çalıştırmada kaldırılacak (yalnız boş olanlar)"))
    else:
        print(f"Kaldırılan boş klasör         : {kaldirilan_klasor}")
    print(f"Hata                          : {len(hatalar)}")
    print(f"Süre                          : {sure:.1f} sn")
    if kayitci and kayitci.yol:
        print(f"Kayıt dosyası                 : {kayitci.yol}")
        print(f"Geri almak için               : python {os.path.basename(__file__)} "
              f"\"{kok}\" --geri-al \"{kayitci.yol}\"")
    if hatalar:
        print()
        print("Hatalar / uyarılar:")
        for h in hatalar:
            print(f"  - {h}")
    return 1 if (hatalar or kesildi) else 0


def geri_al(kok, kayit_yolu, dene, bos_birak):
    baslangic = time.perf_counter()
    if not os.path.isfile(kayit_yolu) and os.path.isfile(os.path.join(kok, kayit_yolu)):
        kayit_yolu = os.path.join(kok, kayit_yolu)
    if not os.path.isfile(kayit_yolu):
        print(f"Kayıt dosyası bulunamadı: {kayit_yolu}")
        return 2
    with open(kayit_yolu, newline="", encoding="utf-8-sig") as f:
        satirlar = [s for s in csv.reader(f) if s]
    if satirlar and satirlar[0] == KAYIT_BASLIK:
        satirlar = satirlar[1:]

    kok_nc = nc(kok)

    def coz(goreli_yol):
        yol = os.path.abspath(os.path.join(kok, *goreli_yol.split("/")))
        if not nc(yol).startswith(kok_nc + os.sep):
            raise ValueError(f"klasör dışını gösteren yol: {goreli_yol}")
        return yol

    hatalar = []
    geri_alinan = 0
    kaldirilan_klasor = 0
    kayitci = None if dene else Kayitci(kok, ek="_geri-al")
    print("Geri alınacaklar (deneme):" if dene else "Geri alınıyor:")
    try:
        for satir in reversed(satirlar):  # son taşımadan başlayarak
            try:
                eski, yeni = coz(satir[0]), coz(satir[1])
            except (ValueError, IndexError) as e:
                hatalar.append(f"Geçersiz satır {satir}: {e}")
                continue
            if not os.path.lexists(yeni):
                hatalar.append(f"Bulunamadı, atlandı: {satir[1]}")
                continue
            if os.path.lexists(eski) and nc(eski) != nc(yeni):
                hatalar.append(f"Eski yerde başka dosya var, üzerine yazılmadı: {satir[0]}")
                continue
            if not dene:
                try:
                    os.makedirs(os.path.dirname(eski), exist_ok=True)
                    os.rename(yeni, eski)
                except OSError as e:
                    hatalar.append(f"Geri alınamadı: {satir[1]} -> {satir[0]} ({e})")
                    continue
                kayitci.yaz(yeni, eski)
                if not bos_birak:
                    kaldirilan_klasor += bos_ustleri_kaldir(os.path.dirname(yeni), kok)
            geri_alinan += 1
            print(f"  GERİ   {satir[1]} -> {satir[0]}")
    finally:
        if kayitci:
            kayitci.kapat()

    print()
    print("ÖZET" + ("  (DENEME - hiçbir dosyaya dokunulmadı)" if dene else ""))
    print(f"Kayıttaki taşıma      : {len(satirlar)}")
    print(f"{'Geri alınacak' if dene else 'Geri alınan'}         : {geri_alinan}")
    if not dene:
        print(f"Kaldırılan boş klasör : {kaldirilan_klasor}")
    print(f"Hata                  : {len(hatalar)}")
    print(f"Süre                  : {time.perf_counter() - baslangic:.1f} sn")
    if kayitci and kayitci.yol:
        print(f"Kayıt dosyası         : {kayitci.yol}")
    for h in hatalar:
        print(f"  - {h}")
    return 1 if hatalar else 0


def main():
    try:
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

    p = argparse.ArgumentParser(description="Dağınık bir klasörü türe ve yıla göre yerinde düzenler.")
    p.add_argument("klasor", help="düzenlenecek klasör")
    p.add_argument("--dene", action="store_true",
                   help="hiçbir şeye dokunmadan ne yapılacağını raporla")
    p.add_argument("--geri-al", metavar="KAYIT.csv",
                   help="önceki bir çalıştırmanın taşımalarını kayıt dosyasından geri al")
    p.add_argument("--bos-klasorleri-birak", action="store_true",
                   help="taşıma sonrası boşalan alt klasörleri kaldırma")
    a = p.parse_args()

    kok = os.path.abspath(a.klasor)
    if not os.path.isdir(kok):
        print(f"Klasör bulunamadı: {kok}")
        return 2
    if a.geri_al:
        return geri_al(kok, a.geri_al, a.dene, a.bos_klasorleri_birak)
    return duzenle(kok, a.dene, a.bos_klasorleri_birak)


if __name__ == "__main__":
    sys.exit(main())

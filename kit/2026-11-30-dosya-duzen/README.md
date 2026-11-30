# Dağınık klasörü düzenleyen betik: duzenle.py ve prompt

Claude Code'a yazdırdığım `duzenle.py`, bir klasördeki dosyaları türe ve yıla göre ayırıyor, adlarını tek biçime getiriyor, aynı
içerikli kopyaları `kopyalar/` klasörüne taşıyor. Dosya silmiyor, yalnız taşıyor. Videoda 3.000 dosyalık bir deneme klasöründe
gerçek çalıştırma 2,7 saniye sürdü, 300 kopya ayrıldı, sonradan saydığımda 3.000 dosyanın hepsi yerindeydi.

## İçinde ne var

- `duzenle.py`: betiğin kendisi, Claude Code'un yazdığı hâliyle (değiştirmedim). Yalnız Python'un standart kütüphanesini kullanıyor.
- `prompt.txt`: Claude'a verdiğim istek, birebir.
- `README.md`: bu dosya.

## Nasıl kullanılır

1. Bilgisayarında Python 3 kurulu olsun. Düzenleyeceğin klasörün önce yedeğini al (başka bir klasöre ya da diske kopyala).
2. `duzenle.py`'yi bir yere koy ve önce deneme modunda çalıştır: `python duzenle.py "KLASÖRÜN_YOLU" --dene`.
   Hiçbir dosyaya dokunmaz, her dosyanın nereye gideceğini ve sonda özeti listeler.
3. Liste içine siniyorsa gerçek çalıştır: `python duzenle.py "KLASÖRÜN_YOLU"`.
4. Beğenmezsen geri al: klasörün içinde `duzenle_kayit_….csv` adlı bir taşıma kaydı oluşur.
   `python duzenle.py "KLASÖRÜN_YOLU" --geri-al "KLASÖRÜN_YOLU/duzenle_kayit_….csv"` taşımaları sondan başa geri alır.

## Bilmen gerekenler

- Betik dosya silmez, yalnız taşır. Hedefte aynı adda dosya varsa sonuna -2, -3 ekler, hiçbir dosyanın üzerine yazmaz.
- Taşımadan sonra boşalan alt klasörleri kaldırır (yalnız tamamen boşsa). Kalsınlar istersen komutun sonuna `--bos-klasorleri-birak` ekle.
- Klasör adları: Belgeler (pdf), Fotoğraflar (jpg, jpeg, png), Notlar (txt), Tablolar (csv), geri kalanı Diğer. Yıl, dosyanın
  "değiştirilme tarihi"nden alınır, fotoğrafın çekildiği tarih (EXIF) okunmaz.
- Kopyalar içerik özetiyle (SHA-256) bulunur, yani adı farklı ama içeriği aynı dosyalar da yakalanır. Aynı içerikten en eski dosya
  yerine gider, diğerleri `kopyalar/`'a taşınır.
- Adlardaki "(1)", "- Kopya" gibi ekler atıldığı için birçok dosya aynı ada iner ve -2, -3 diye sıralanır. `--dene` çıktısına bakıp karar ver.
- `--geri-al` seçeneğini Claude kendisi ekledi. Ayrı bir kopyada denedim: 3.000 dosya düzenlendi, sonra geri alındı ve hepsi ilk
  hâline döndü. Yine de yedeksiz çalıştırma.
- Videodaki süre ve maliyet benim denememe ait (maliyet liste fiyatı karşılığı). Senin klasöründe süre dosya sayısına ve diske göre değişir.

Pratik AI · her gün yeni kit: https://suzunn.github.io/pratikai-medya/kit/

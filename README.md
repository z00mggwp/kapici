# Kapıcı

Apartman ve siteler için plaka tanıma: araç kapıya gelir, plaka kayıtlıysa bariyer açılır,
giriş ve çıkışlar kaydedilir. Her şey kendi bilgisayarınızda çalışır; görüntü hiçbir yere
gönderilmez, aylık ücret yoktur.

*Self-hosted license plate gate opener for apartment buildings (Turkish UI). Reads plates
from an IP/USB camera, opens a barrier through a relay, and logs entries and exits.*

![Kapıcı canlı izleme ekranı (uydurma plaka ve adlarla)](docs/panel.png)

## Neler yapar

- Kayıtlı plakaya kapıyı açar; kayıtsız ve süresi dolmuş olanı kaydeder, açmaz.
- Araca yalnızca belirli gün ve saatlerde izin verebilirsiniz (temizlikçi, servis).
- Sakin listesini Excel'den yapıştırıp toplu yükleyin, panelden indirin, şifreyi değiştirin.
- Misafir için son gün verebilirsiniz; kapıda bekleyen araca canlı ekrandan tek tıkla
  **bugünlük izin** verin, kapı açılır.
- Sakin listesi her gün `yedek/` klasörüne yedeklenir (`kapici ice-aktar` ile geri yüklenir).
- Giriş-çıkış geçmişi ve "şu an içeride kim var" listesi.
- **Canlı izleme:** kamera görüntüsü, görünen plakanın kime ait olduğu ve daire numarası.
- Yalnızca şifreyle giriş yapılan yönetici paneli (telefondan da açılır): sakin ekle,
  düzenle, ara; kayıtsız aracı tek tıkla kaydet; geçmişte ara ve indir; kapıyı elle aç.
- Tek karelik yanlış okumayla açmaz: aynı plakayı birkaç karede görmesi gerekir.
- İsteğe bağlı geçiş fotoğrafı; eski kayıtlar kendiliğinden silinir.

## Elinizde yalnızca kamera ve bilgisayar varsa

Röle ve bariyer olmadan başlayabilirsiniz: **deneme** modunda Kapıcı plakaları okur ve
kaydeder, kapıya hiç dokunmaz. Windows için:

1. [python.org](https://www.python.org/downloads/)'dan 64 bit **Python 3.13** kurun.
2. [Kapıcı'yı ZIP olarak indirin](https://github.com/z00mggwp/kapici/archive/refs/heads/main.zip),
   klasöre çıkarın, `kur.bat` dosyasına çift tıklayın.
3. `kapici.toml` dosyasını Not Defteri ile açın ve `kaynak` satırını değiştirin.
   `tur = "deneme"` satırı olduğu gibi kalsın.

   | Kameranız | `kaynak` satırı |
   | --- | --- |
   | USB (web kamerası) | `kaynak = "0"` (açılmazsa `"1"`) |
   | IP, Hikvision | `kaynak = "rtsp://kullanici:parola@192.168.1.64:554/Streaming/Channels/101"` |
   | IP, Dahua | `kaynak = "rtsp://kullanici:parola@192.168.1.108:554/cam/realmonitor?channel=1&subtype=0"` |
   | IP, TP-Link Tapo | `kaynak = "rtsp://kullanici:parola@192.168.1.50:554/stream1"` |

   IP adresi, kameranızın uygulamasında ya da modemin cihaz listesinde yazar. Başka markada
   "marka adı + RTSP adresi" diye arayın. Parolada `@` varsa `%40`, `#` varsa `%23` yazın.
   Yalnızca kendi uygulamasıyla izlenen, RTSP vermeyen kameralar çalışmaz.
4. `kontrol.bat` dosyasına çift tıklayın. Görüntü geliyorsa `TAMAM` yazar ve kameranın
   gördüğü kareyi `kontrol-giris.jpg` olarak kaydeder.
5. `baslat.bat` ile çalıştırın, <http://127.0.0.1:8450> adresinde şifrenizi belirleyin,
   **Sakinler** sayfasına plakaları ekleyin.

Birkaç gün böyle izleyin: **Geçmiş** sayfasında doğru okuyorsa röle alın.

### Kapıyı açmak için sonradan gerekecekler

Bariyer ya da motorlu kapı yoksa o da gerekir. Motoru olan bir kapıda yalnızca röle ve iki
tel yeter. Şu ikisinden birini seçin:

| Röle | Ne zaman | `kapici.toml` |
| --- | --- | --- |
| **Shelly Plus 1** ya da **Shelly 1 Gen3 / Gen4** (Wi-Fi, kuru kontak) | Bilgisayar motora uzaksa | `tur = "shelly"`, `adres = "http://röle-ip"`, `sifre = "..."` |
| **LCUS-1 USB röle** (CH340) | Bilgisayardan motora tel çekilebiliyorsa; en ucuzu | `tur = "seri"`, `adres = "COM3"` |

"PM" ya da "Mini PM" yazan Shelly modellerini almayın: kuru kontak çıkışları yoktur.
Bağlantıyı aşağıdaki [Bağlantı](#bağlantı) bölümüne göre yaptırın, sonra `kapici kapi-test giris`.

## Kamera almadan deneyin

```bash
pip install git+https://github.com/z00mggwp/kapici.git
kapici demo
```

<http://127.0.0.1:8450> adresini açın, şifre `demo`. Uydurma plakalı çizim araçlar sırayla
kapıya gelir: kayıtlı olana açılır, kayıtsız olana açılmaz. Gerçek röleye dokunmaz, her
çalıştırmada sıfırdan başlar.

## Gerekli eşyalar

| Eşya | Ne aranmalı |
| --- | --- |
| **Kamera** | RTSP veren dış mekân IP kamera (IP66+). Gece görüşü (IR) olmalı; enstantane (shutter) elle ayarlanabilmeli; yakınlaştırmalı (ör. 2.8–12 mm) lens işinizi kolaylaştırır. Denemek için USB web kamerası yeter. |
| **Bilgisayar** | Sürekli açık kalacak bir mini PC (4 çekirdek, 8 GB RAM yeterli olmalı) ya da Raspberry Pi 5. |
| **Röle** | Ağdan kontrol edilen, **kuru kontak** çıkışlı bir röle, ör. Shelly Plus 1. USB röle (LCUS tipi) ya da Raspberry Pi GPIO rölesi de olur. |
| **Bariyer / kapı motoru** | Kumanda kartında harici buton (start) girişi olan herhangi bir motor. Zaten varsa yenisi gerekmez. |
| **Ağ** | Kameraya kablolu ağ; PoE kamera alırsanız bir PoE switch. |
| **Güç** | Elektrik kesintisi için küçük bir UPS. |
| **Levha** | "Bu alanda plaka tanıma yapılmaktadır" aydınlatma levhası (KVKK). |

Çıkışta da takip istiyorsanız ikinci bir kamera gerekir.

## Bağlantı

```
Kamera ──ağ──> Bilgisayar (Kapıcı) ──ağ/USB──> Röle ──2 tel──> Motorun buton girişi
```

- Rölenin kontağını motor kartındaki **buton girişine** bağlayın (etiketi genelde
  `START`, `PB` ya da `OPEN`). Motorun besleme hattını röle üzerinden anahtarlamayın.
- Motorun **fotoseli / emniyet döngüsü bağlı ve çalışır** kalmalı. Kapıcı yalnızca butona
  basar; aracın ya da insanın üstüne kapanmayı önlemek motorun işidir.
- 230 V bağlantıları elektrikçiye ya da kapı motoru servisine yaptırın.
- Shelly kullanıyorsanız cihaza parola koyun; yoksa aynı ağdaki herkes kapıyı açabilir.

## Kamerayı yerleştirme

- Plaka görüntüde en az 120 piksel genişliğinde olsun.
- Kamera araca olabildiğince karşıdan baksın; 30 dereceden fazla açıdan kaçının.
- Aracın durduğu ya da yavaşladığı noktayı görsün.
- Enstantaneyi 1/500 sn ya da daha kısa yapın, yoksa hareketli plaka bulanır. Plakası 150
  piksel görünen, 10 km/sa giden bir araçta bulanıklık 1/500'de yaklaşık 2 piksel, 1/50'de
  16 pikseldir; 16 pikselde plaka okunmaz. Gece bunun için IR aydınlatma gerekir.

## Kurulum

64 bit Python 3.11, 3.12 ya da 3.13 gerekir.

**Windows:** repoyu indirip (Code > Download ZIP) klasörde `kur.bat` dosyasına çift tıklayın,
`kapici.toml` içine kamera adresini yazın, sonra `baslat.bat`. Aşağıdaki komutları
`.venv\Scripts\kapici` ile çalıştırabilirsiniz.

**Linux / macOS:**

```bash
git clone https://github.com/z00mggwp/kapici.git
cd kapici
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install .                 # USB röle: ".[seri]"   Pi GPIO: ".[gpio]"
cp ornek/kapici.toml .        # kamera adresini ve röleyi yazın
```

Plaka tanıma modelleri (yaklaşık 13 MB) ilk çalıştırmada indirilir.

```bash
kapici oku arac.jpg                     # bir fotoğrafta plaka okunuyor mu?
kapici ekle "34 ABC 123" --daire 5 --ad "Ayşe"
kapici ekle "06 KLM 45" --daire 2 --son-gun 2027-01-15    # misafir
kapici ekle "35 TR 4096" --gunler 25 --saat 09:00-17:00   # salı ve cuma
kapici ice-aktar ornek/sakinler.csv     # toplu yükleme
kapici kapi-test giris                  # röle bağlantısını dene
kapici kontrol                          # kamera, okuma ve röle tamam mı? (kapıyı açmaz)
kapici calistir                         # izlemeye başla
```

`kontrol`, her kameranın gördüğü kareyi `kontrol-<ad>.jpg` olarak kaydeder ve okunan plakanın
piksel genişliğini söyler; kamerayı yerleştirirken işe yarar.

Panel: <http://127.0.0.1:8450>. İlk açılışta (Kapıcı'nın çalıştığı bilgisayardan) yönetici
şifresini belirlersiniz; sonrasında giriş yalnızca o şifreyle yapılır. Şifreyi unutursanız
`kapici sifre` ile yenisini verin. Telefondan erişmek için `kapici.toml` içinde
`adres = "0.0.0.0"` yazın. Panel HTTP kullanır: yalnızca güvendiğiniz yerel ağda açın,
internete port yönlendirmeyin.

Önce `tur = "deneme"` ile bir süre çalıştırın: kapıya dokunmadan neyi okuduğunu panelden
görürsünüz. Bilgisayar açılınca kendiliğinden başlaması için Linux'ta
[`ornek/kapici.service`](ornek/kapici.service) dosyasını kullanabilirsiniz.

## Başında kimse yokken

- **Elektrik gidip gelince:** Linux'ta `ornek/kapici.service`, Windows'ta `otomatik-baslat.bat`
  (bilgisayarın oturumu kendiliğinden açacak şekilde ayarlı olmalı). BIOS'ta "güç gelince
  aç" seçeneğini de açın.
- **Bir şey bozulunca:** `kapici.toml` içinde `[bildirim]` adresini verin, telefonunuza
  [ntfy](https://ntfy.sh) uygulamasıyla haber gelsin; `kapici bildirim-test` ile deneyin.
  ntfy.sh herkese açık bir sunucudur: konu adını tahmin edilemez seçin. `kayitsiz` olayını
  eklerseniz plakalar o sunucuya gider (KVKK açısından varsayılan olarak kapalıdır).
- **Sonradan ne olduğuna bakmak:** `kapici.log`.

## Ne kadar güvenli?

Plaka tanıma **kolaylıktır, güvenlik sistemi değildir**. Kayıtlı bir plakanın çıktısını
tutan biri de kapıyı açtırabilir. Güvenlik önemliyse kamera kaydı, güvenlik görevlisi ya
da ikinci bir doğrulama kullanın.

`0/O`, `8/B` gibi karışıklıklar yalnızca okunan metin geçerli bir Türk plakası olamıyorsa
düzeltilir; böylece başka bir aracın gerçek plakası sizinkine benzetilmez.

## Kişisel veriler (KVKK)

Plaka kişisel veridir. Site yönetimi olarak: girişe aydınlatma levhası asın, sakinleri
bilgilendirin, kayıtları gereğinden uzun tutmayın (`kayit_gunu`, varsayılan 30 gün),
paneli yalnızca yetkililere açın. Bu yazılım hukuki uygunluğu sizin yerinize sağlamaz.

## Test durumu

Kurulu bir **kapı kamerasında henüz denenmedi**. Kendi kapınızda `deneme` modunda denemeden
gerçek röleye bağlamayın.

**Gerçek fotoğraflar:** 47 Türk plakalı araç fotoğrafında (gündüz, duran araç, önden, plaka
yaklaşık 70–100 piksel) 43'ü doğru okundu, güvenilir sayılan yanlış okuma çıkmadı. Aynı
fotoğraflar büyütülüp yapay hareket bulanıklığı eklenince 9 piksellik bulanıklıkta 14'e,
15 piksellikte 1'e düştü. Küçük bir örnek, gece ve yağmur yok. Fotoğraflar repoda değil.

**Sentetik görüntüler:** otomatik testler ve aşağıdaki tablo uydurma plakalar kullanır;
gerçek hayatta sonuçlar bundan kötü olabilir.

Tek karede okuma (60 plaka, `python tests/olcum.py`). "Yanlış": güvenilir sayılan ama hatalı
okuma. Kapı açılması için ayrıca aynı plakanın 3 karede görülmesi gerekir.

| Koşul | Doğru | Yanlış |
| --- | --- | --- |
| Temiz | %98 | %0 |
| Karanlık | %95 | %3 |
| Çok karanlık | %80 | %5 |
| 30° / 50° açı | %98 / %95 | %0 / %2 |
| Yağmur ve damla | %97 | %0 |
| Far parlaması | %95 | %0 |
| Küçük plaka (120 / 75 piksel) | %85 / %100 | %0 |
| Gece, hareket ve açı birlikte | %92 | %5 |
| **Güçlü hareket bulanıklığı** | **%53** | %2 |

En zayıf nokta hareket bulanıklığı: enstantaneyi kısa tutun ve kamerayı aracın yavaşladığı
yere çevirin. Gerçek sonuçlarınızı bir issue olarak yazarsanız çok işe yarar (fotoğraflarda
plakayı kapatın).

## Teşekkür

Plaka bulma ve okuma [fast-alpr](https://github.com/ankandrew/fast-alpr) ile yapılır.

## Lisans

[MIT](LICENSE)

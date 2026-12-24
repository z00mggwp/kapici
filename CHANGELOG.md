# Değişiklikler

## Yayımlanmadı

- `kapici kamera` / `kamera-ayarla.bat`: kamerayı sorularla bağlar, görüntüyü dener, ayar
  dosyasını kendisi yazar. `kur.bat` ilk kurulumda bunu açar.
- Düzeltme: başında BOM olan `kapici.toml` okunamıyordu.
- Düzeltme: IP kameraya ulaşılamayınca, parolasında işaret olan RTSP adresi ekrana yazılıyordu.
- Düzeltme: kameraya ulaşılamadığında `kontrol` ve `kamera` komutları kapanırken çökebiliyordu.
- README'de "yalnızca kamera ve bilgisayar" başlangıç yolu, `kontrol.bat`.
- `kur.bat` USB röle desteğini de kuruyor.
- Düzeltme: Windows'ta çıktı yönlendirildiğinde Türkçe harf yüzünden komutlar çöküyordu.

## 0.5.0

- IP kamera TCP üzerinden okunuyor; yanıt vermeyen kamera 30 yerine 10 saniyede bırakılıyor.
- İsteğe bağlı bildirim: kamera görüntüsü kesilince, röleye ulaşılamayınca.
- Günlük dosyası (`kapici.log`), kayıtlarla aynı süre saklanır.
- Windows: çökerse yeniden başlar, `otomatik-baslat.bat` ile oturum açılışında başlar.

## 0.4.0

- `kapici demo`: kamera ve röle olmadan deneme.
- Gün ve saat sınırlı giriş izni.
- Panelden toplu yükleme (Türkçe Excel'in `;` ayracı dahil), liste indirme, şifre değiştirme.
- Eski veritabanları kendiliğinden güncellenir.

## 0.3.0

- Uzaktaki (küçük) plakalar için ikinci bir algılayıcı.
- Tek bir harfi bile şüpheli olan okuma sayılmıyor (`en_dusuk_harf`); sentetik ölçümde
  hatalı okuma belirgin biçimde azaldı.
- `tests/olcum.py`: zor koşullarda okuma ölçümü.

## 0.2.0

- Düzeltme: kapıda beklerken kaydedilen araca kapı açılmıyordu.
- Düzeltme: röle hatasından sonra araç görüntüdeyken yeniden denenmiyordu.
- Canlı ekranda "Bugün için izin ver" düğmesi (misafir).
- `kapici kontrol`: kamera, okuma ve röleyi kapıyı açmadan denetler.
- Sakin listesinin günlük yedeği (son 14 gün).
- Windows için `kur.bat` ve `baslat.bat`.

## 0.1.0

İlk sürüm: plaka okuma, kayıtlı araca kapı açma, giriş-çıkış kayıtları, şifreli yönetici
paneli ve canlı izleme,
Shelly / HTTP / USB / GPIO röle desteği.

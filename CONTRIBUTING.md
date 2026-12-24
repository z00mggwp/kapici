# Katkı

Hata bildirimi, gerçek kamera deneyimi ve yeni röle sürücüleri çok makbul.

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

- Gerçek plaka, yüz, adres ya da kayıt dosyası göndermeyin. Testlerde uydurma plaka kullanın.
- Yeni davranış için test ekleyin.
- Kapıyı daha kolay açtıracak değişikliklerde (eşleştirme, eşikler) gerekçeyi yazın.

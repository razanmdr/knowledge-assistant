# Dataset peternakan: itik DOD dan lovebird

Dataset contoh berbahasa Indonesia untuk usaha penetasan itik dan penangkaran lovebird. **Semua isinya fiktif**: nama usaha, harga, angka, dan SOP hanya contoh untuk demo, bukan saran dokter hewan.

## Menjalankan

Di file `.env` (salinan dari `.env.example`):

```
DATASET=peternakan
EMBED_MODEL=bge-m3
```

Lalu:

```powershell
docker compose up -d --build
docker compose logs -f ollama-pull     # tunggu sampai semua model selesai diunduh
```

Buka http://localhost:8080, pilih bahasa **Bahasa Indonesia** di bawah, lalu masuk sebagai `admin` dengan kata sandi `demo`, dan klik **Indeks ulang**.

| Akun | Peran | Boleh membaca |
|---|---|---|
| `admin` | pemilik | semua dokumen, boleh indeks ulang |
| `kandang` | `bebek` | dokumen umum + `docs/bebek/` |
| `toko` | `burung` | dokumen umum + `docs/burung/` |
| `keuangan` | `keuangan` | dokumen umum + `docs/keuangan/` |

Kata sandi semua akun demo: `demo`.

## Coba ini

- Sebagai `toko`: *"Berapa harga DOD itik hibrida kalau beli 100 ekor?"* (dokumen umum)
- Sebagai `kandang`: *"Berapa suhu mesin tetas untuk telur itik?"* lalu tanyakan hal yang sama sebagai `toko`: harus dijawab tidak ditemukan.
- Sebagai `keuangan`: *"Berapa total nota pembelian pakan nomor 0457?"* (jawaban dari PDF hasil scan, sumber bertanda **OCR**)
- Sebagai `kandang`: *"Berapa daya tetas bulan April?"* (angkanya hanya ada di grafik, butuh model vision)
- **Buat laporan**: masukkan kelima file dari `samples/laporan/`, pilih bahasa laporan Bahasa Indonesia.

## Memakai dokumen usaha yang asli

1. **Dokumen:** hapus file contoh di `docs/` dan taruh dokumen asli. Dokumen untuk semua orang langsung di `docs/`; dokumen khusus di subfolder, misalnya `docs/keuangan/`. Format: PDF (termasuk hasil scan atau foto nota), `.md`, `.txt`, `.png`, `.jpg`.
2. **Pengguna:** ubah `users.json`. Buat kata sandi baru untuk setiap akun:
   ```powershell
   docker compose exec api python -m app.users "kata-sandi-baru"
   ```
   lalu salin hasilnya ke `password_hash`. Nama folder di `docs/` harus sama dengan nama peran di `roles`.
3. **Contoh pertanyaan di layar awal:** ubah `examples` di `app.json`.
4. **Keamanan:** isi `JWT_SECRET` di `.env` dengan teks acak yang panjang.
5. Klik **Indeks ulang** sebagai admin.

## Mengukur kualitas jawaban

`eval.yaml` berisi pertanyaan uji beserta jawaban dan sumber yang benar. Setelah memakai dokumen asli, ganti pertanyaannya dengan pertanyaan yang sering ditanyakan pelanggan atau staf, lalu jalankan:

```powershell
docker compose exec api python -m app.evaluate --retrieval-only   # cepat: apakah dokumen yang benar ditemukan?
docker compose exec api python -m app.evaluate --out /tmp/eval.md # lengkap: termasuk jawaban model
```

Hasilnya: *hit rate* (seberapa sering dokumen yang benar ditemukan), *answer accuracy* (seberapa sering jawabannya benar), dan *access leaks* (harus selalu 0).

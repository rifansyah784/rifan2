# RuangBaja

Website katalog produk besi, aluminium, dan kaca dengan kalkulator estimasi harga.
Dibuat dengan Python standard library, HTML, CSS, dan JavaScript tanpa instalasi paket.
Harga produk dan transaksi dashboard disimpan di database SQLite lokal.

## Menjalankan website

Pastikan Python 3 sudah terpasang, lalu jalankan dari folder proyek:

```powershell
python app.py
```

Buka http://127.0.0.1:8000 di browser. Hentikan server dengan `Ctrl+C`.

## Dashboard admin dan kasir

Buka http://127.0.0.1:8000/dashboard.html, lalu masuk dengan akun awal:

| Peran | Username | Kata sandi awal |
| --- | --- | --- |
| Admin | `admin` | `AdminRuangBaja2026!` |
| Kasir | `kasir` | `KasirRuangBaja2026!` |

Admin dan kasir dapat mengubah harga satuan semua produk. Hanya admin yang dapat
mencatat pemasukan/pengeluaran serta melihat ringkasan dan riwayat transaksi.
Kategori `Belanja bahan pokok` tersedia untuk pencatatan belanja material.
Perubahan harga langsung digunakan katalog dan kalkulator.

Untuk mengganti kata sandi awal, atur `RUANGBAJA_ADMIN_PASSWORD` dan/atau
`RUANGBAJA_KASIR_PASSWORD` sebelum menjalankan aplikasi untuk pertama kali.
Kata sandi hanya diterapkan saat akun pertama kali dibuat; akun yang sudah
tersimpan tidak ditimpa. Database `ruangbaja.sqlite3` dibuat otomatis di folder
proyek dan menyimpan harga, akun, serta transaksi.

Harga yang ditampilkan adalah estimasi; penawaran akhir mengikuti spesifikasi
material dan kebutuhan pemasangan.

## Katalog dan permintaan pesanan

Kartu katalog menyediakan pintasan ke kalkulator. Untuk aluminium, pemesan dapat
memilih variasi kaca dan warna rangka; pilihannya dicantumkan dalam estimasi dan
pesan konsultasi WhatsApp. Pilihan variasi tidak otomatis mengubah harga dasar.
Isi `whatsappPhone` di `index.html` dengan nomor toko dalam format internasional
angka saja (contoh Indonesia: `62812...`) agar permintaan langsung menuju nomor
toko. Jika dibiarkan kosong, WhatsApp akan dibuka tanpa penerima yang ditentukan.

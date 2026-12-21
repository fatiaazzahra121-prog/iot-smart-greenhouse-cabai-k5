# Sistem Kontrol Penyiraman Otomatis Berbasis MQTT pada Rumah Pembibitan Tanaman (Smart Greenhouse Cabai Rawit)

**Kelompok 5** — Mata Kuliah Sistem Tertanam & IoT  
**Anggota:**
- Hafizh Ikhwanul Muslim (2411512022)
- Fatia Azzahra (2411513014)

## Ringkasan Sistem
Proyek ini mengimplementasikan sistem pemantauan dan penyiraman otomatis untuk rumah pembibitan cabai rawit menggunakan **ESP32 (simulasi Wokwi)**, broker **EMQX Cloud (MQTT over TLS port 8883)**, dan dashboard **Node-RED**.

Fitur utama yang diimplementasikan:
- **Sinyal & Kontrol:** Filter *Moving Average* ($N=5$), kontrol *Hysteresis* (ON `< 50%`, OFF `> 70%`), dan *Failsafe* pompa otomatis (batas durasi menyala maksimal 30 detik).
- **Keandalan Komunikasi:** *Last Will and Testament* (LWT) untuk deteksi node *offline* serta *Store-and-Forward* saat koneksi terputus.
- **Keamanan:** Enkripsi TLS (port 8883), autentikasi akun terpisah dengan *Access Control List* (ACL), serta proteksi *Anti-Replay* berbasis *sequence number* (`seq`).

## Struktur Repositori
## Struktur Repositori
```text
├── analysis/        # Skrip Python eksperimen E1/E2 & grafik hasil (.png)
├── broker-config/   # Dokumentasi konfigurasi & ACL EMQX Cloud (tanpa kredensial)
├── dashboard/       # File export flow Node-RED (flows.json)
├── data/            # Dataset mentah & ringkasan hasil eksperimen (.csv)
├── firmware/        # Kode ESP32 Wokwi (sketch.ino, diagram.json, libraries.txt)
├── security-logs/   # Bukti pengujian TLS (Wireshark), ACL, dan Anti-Replay
├── AI_USAGE.md      # Catatan penggunaan AI selama pengerjaan proyek
└── README.md
```
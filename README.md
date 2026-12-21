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

## Cara Menjalankan

### 1. Broker MQTT (EMQX Cloud)
1. Buat *deployment* EMQX Cloud (atau gunakan broker eksternal TLS port `8883`).
2. Buat dua kredensial terpisah (`node_cabai` dan `dashboard_app`) serta terapkan aturan **ACL Whitelist** sesuai dokumentasi di `broker-config/`.
3. Pastikan sertifikat CA (`broker-config/emqxsl-ca.crt`) tersedia untuk verifikasi TLS.

### 2. Firmware ESP32 (Wokwi)
1. Buka proyek di [Wokwi](https://wokwi.com) dan muat berkas `firmware/sketch.ino`, `firmware/diagram.json`, dan `firmware/libraries.txt`.
2. Masukkan *hostname* broker, `username`, dan `password` akun `node_cabai` pada bagian konfigurasi kode (jangan unggah kredensial ke repositori publik).
3. Jalankan simulasi dan pantau koneksi MQTT TLS serta telemetri pada *Serial Monitor*.

### 3. Dashboard Node-RED
1. Jalankan Node-RED secara lokal (`node-red`) dan buka `http://127.0.0.1:1880`.
2. Impor berkas `dashboard/flows.json`, isi kredensial `dashboard_app` pada node konfigurasi MQTT broker, lalu klik **Deploy**.
3. Akses antarmuka dashboard di `http://127.0.0.1:1880/ui`.

### 4. Pengujian Keamanan & Analisis Eksperimen
Pastikan Python 3 dan pustaka (`paho-mqtt`, `numpy`, `matplotlib`) sudah terpasang, lalu jalankan dari direktori utama repositori:

```powershell
# Uji keamanan (Autentikasi, ACL, dan Anti-Replay)
python security-logs/run_security_tests.py

# Eksperimen E1 (Stabilitas Kontrol: 4 Varian Kontroler)
python analysis/exp_e1.py

# Eksperimen E2 (QoS 0 vs QoS 1) & pembuatan grafik
python analysis/exp_e2.py --mode normal_qos0
python analysis/exp_e2.py --mode normal_qos1
python analysis/exp_e2.py --mode impair_qos0
python analysis/exp_e2.py --mode impair_qos1
python analysis/exp_e2.py --summarize
```
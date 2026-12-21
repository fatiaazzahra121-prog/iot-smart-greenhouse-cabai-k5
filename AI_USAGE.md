# Catatan Penggunaan AI (`AI_USAGE.md`)

**Kelompok 5 — Sistem Tertanam & IoT**  
Proyek: *Sistem Kontrol Penyiraman Otomatis Berbasis MQTT pada Rumah Pembibitan Tanaman (Smart Greenhouse Cabai Rawit)*

Selama pengerjaan proyek ini, kami menggunakan bantuan AI generatif (**Gemini**) secara terbatas sebagai alat bantu pemrograman (*coding assistant*) untuk bagian implementasi kode yang kompleks dan *troubleshooting*. Seluruh perancangan sistem, konfigurasi layanan, eksekusi pengujian, dan verifikasi hasil dilakukan secara langsung oleh tim.

## 1. Bagian yang Dibantu AI
- **Struktur Firmware ESP32 (`firmware/sketch.ino`):** Membantu menyusun kerangka kode yang cukup panjang untuk integrasi `WiFiClientSecure` (MQTT over TLS port 8883), mekanisme *Store-and-Forward* berbasis antrean RAM, serta format payload JSON (`telemetry`, `cmd`, dan `ack`).
- **Logika Fungsi Node-RED (`dashboard/flows.json`):** Membantu menulis fungsi JavaScript untuk validasi *anti-replay* berbasis `seq`, *alert debounce*, dan pemisahan data sensor ke widget dashboard.
- **Skrip Otomatisasi Pengujian & Analisis (`security-logs/run_security_tests.py`, `analysis/exp_e2.py`):** Membantu membuat skrip Python (`paho-mqtt`, `numpy`, `matplotlib`) untuk menjalankan pengujian autentikasi/ACL/replay secara otomatis serta merekam metrik RTT (median, P95, *loss*) dan membuat grafik perbandingan QoS 0 vs QoS 1.
- **Troubleshooting Teknis:** Membantu mendiagnosis error saat pengembangan, seperti *TLS handshake timeout* saat pengujian gangguan jaringan dan sinkronisasi Git.

## 2. Bagian yang Dikerjakan & Diverifikasi Mandiri oleh Tim
- Penentuan spesifikasi proyek, parameter kontrol (*Moving Average* $N=5$, *hysteresis* `< 50%` / `> 70%`, *failsafe* 30 detik), dan skema topik MQTT.
- Konfigurasi broker **EMQX Cloud**, pembuatan kredensial terpisah (`node_cabai` dan `dashboard_app`), serta pengaturan aturan **ACL Whitelist**.
- Perakitan rangkaian simulasi di **Wokwi**, *deployment* **Node-RED**, serta pengujian fungsional *end-to-end* (sensor, pompa, LWT, *failsafe*, dan *Store-and-Forward*).
- Eksekusi langsung seluruh pengujian keamanan, *packet capture* TLS port 8883 menggunakan **Wireshark**, serta simulasi gangguan jaringan menggunakan **Clumsy** untuk Eksperimen E2.
- Pemeriksaan ulang seluruh kode agar tidak ada kredensial/password yang ikut terunggah ke repositori publik, serta analisis hasil eksperimen untuk laporan.

## 3. Ringkasan Log Penggunaan AI
| Tanggal           | Alat      | Keperluan                                                                                                         | Berkas Terdampak                              |
| :---              | :---      | :---                                                                                                              | :---                                          |
| 15–19 Des 2026    | Gemini    | Penyusunan kerangka firmware ESP32 (TLS, Store-and-Forward, JSON) & fungsi Node-RED (*anti-replay*, *debounce*)   | `firmware/sketch.ino`, `dashboard/flows.json` |
| 20–21 Des 2026    | Gemini    | Pembuatan skrip pengujian keamanan otomatis,
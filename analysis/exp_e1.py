import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# ===================== KONFIGURASI EKSPERIMEN E1 =====================
np.random.seed(42)  # Seed tetap agar hasil 100% reproduktif

DURATION_HOURS   = 2.0
SAMPLE_INTERVAL  = 2          # 2 detik (sama dengan Wokwi)
N_SAMPLES        = int((DURATION_HOURS * 3600) / SAMPLE_INTERVAL)  # 3600 sampel

NOISE_STD_DEV    = 2.5        # Standar deviasi Gaussian noise (%)
SPIKE_CHANCE     = 0.05       # 5% peluang spike
SPIKE_MAGNITUDE  = 15.0       # +/- 15% lonjakan acak

MA_WINDOW        = 5          # Jendela Moving Average (N = 5)
SINGLE_THRESH    = 60.0       # Baseline ambang tunggal (titik tengah 50% dan 70%)
HYST_ON          = 50.0       # Ambang bawah hysteresis (pompa ON)
HYST_OFF         = 70.0       # Ambang atas hysteresis (pompa OFF)

os.makedirs("data", exist_ok=True)
os.makedirs("analysis", exist_ok=True)

# ===================== 1. BUAT PROFIL SINTETIS 2 JAM =====================
time_sec = np.arange(N_SAMPLES) * SAMPLE_INTERVAL
time_min = time_sec / 60.0

# Pola realistis media tanam bibit cabai rawit selama 2 jam:
# Berosilasi pelan melewati zona kering (<50%), zona ambang (~60%), dan zona basah (>70%)
soil_ideal = (
    58.0
    + 14.0 * np.sin(2 * np.pi * time_min / 45.0)
    + 5.0 * np.cos(2 * np.pi * time_min / 17.0)
)
soil_ideal = np.clip(soil_ideal, 20.0, 90.0)

# Injeksi derau Gaussian dan lonjakan acak (spike)
gaussian_noise = np.random.normal(0.0, NOISE_STD_DEV, N_SAMPLES)
is_spike = np.random.rand(N_SAMPLES) < SPIKE_CHANCE
spike_sign = np.random.choice([-1.0, 1.0], size=N_SAMPLES)
spike_val = np.where(is_spike, spike_sign * SPIKE_MAGNITUDE, 0.0)

soil_noisy = np.clip(soil_ideal + gaussian_noise + spike_val, 0.0, 100.0)

# Filter Moving Average (N = 5) sesuai cara kerja buffer di firmware ESP32
soil_filtered = pd.Series(soil_noisy).rolling(window=MA_WINDOW, min_periods=1).mean().to_numpy()

# Simpan data mentah ke CSV (wajib ada di repo Git)
df_raw = pd.DataFrame({
    "seq": np.arange(1, N_SAMPLES + 1),
    "time_sec": time_sec,
    "time_min": np.round(time_min, 3),
    "soil_ideal": np.round(soil_ideal, 3),
    "soil_noisy": np.round(soil_noisy, 3),
    "soil_filtered": np.round(soil_filtered, 3),
    "is_spike": is_spike.astype(int),
})
df_raw.to_csv("data/e1_raw_soil_2jam.csv", index=False)

# ===================== 2. REPLAY KE 4 VARIAN KONTROLER =====================
def sim_single_threshold(signal, threshold):
    states = np.zeros(len(signal), dtype=int)
    for i, val in enumerate(signal):
        states[i] = 1 if val < threshold else 0
    switches = int(np.sum(np.abs(np.diff(states))))
    return states, switches

def sim_hysteresis(signal, thresh_on, thresh_off):
    states = np.zeros(len(signal), dtype=int)
    current = 0
    for i, val in enumerate(signal):
        if current == 0 and val < thresh_on:
            current = 1
        elif current == 1 and val > thresh_off:
            current = 0
        states[i] = current
    switches = int(np.sum(np.abs(np.diff(states))))
    return states, switches

v1_state, v1_sw = sim_single_threshold(soil_noisy, SINGLE_THRESH)
v2_state, v2_sw = sim_single_threshold(soil_filtered, SINGLE_THRESH)
v3_state, v3_sw = sim_hysteresis(soil_noisy, HYST_ON, HYST_OFF)
v4_state, v4_sw = sim_hysteresis(soil_filtered, HYST_ON, HYST_OFF)

# ===================== 3. HITUNG METRIK & TEORI VS UKUR =====================
# Simpangan baku total pembacaan & simpangan baku residual (galat terhadap sinyal ideal)
std_raw_total   = float(np.std(soil_noisy, ddof=1))
std_filt_total  = float(np.std(soil_filtered, ddof=1))

res_noisy       = soil_noisy - soil_ideal
res_filtered    = soil_filtered - soil_ideal
std_res_noisy   = float(np.std(res_noisy, ddof=1))
std_res_filt    = float(np.std(res_filtered, ddof=1))

# Teori Moving Average (N=5): sigma_out_teori = sigma_in / sqrt(N)
std_res_teori_full     = std_res_noisy / np.sqrt(MA_WINDOW)
std_res_teori_gaussian = NOISE_STD_DEV / np.sqrt(MA_WINDOW)
galat_teori_pct        = abs(std_res_filt - std_res_teori_full) / std_res_teori_full * 100.0

summary_rows = [
    {
        "Varian Kontroler": "V1: Ambang Tunggal (60%)",
        "Filter MA (N=5)": "Tidak",
        "Total Switching (2 Jam)": v1_sw,
        "Switching / Jam": round(v1_sw / DURATION_HOURS, 2),
        "Reduksi vs V1 (%)": 0.0,
        "Std Dev Sinyal (%)": round(std_raw_total, 3),
        "Std Dev Residual Noise (%)": round(std_res_noisy, 3),
    },
    {
        "Varian Kontroler": "V2: Ambang Tunggal + Filter",
        "Filter MA (N=5)": "Ya",
        "Total Switching (2 Jam)": v2_sw,
        "Switching / Jam": round(v2_sw / DURATION_HOURS, 2),
        "Reduksi vs V1 (%)": round((1 - v2_sw / max(v1_sw, 1)) * 100, 2),
        "Std Dev Sinyal (%)": round(std_filt_total, 3),
        "Std Dev Residual Noise (%)": round(std_res_filt, 3),
    },
    {
        "Varian Kontroler": "V3: Hysteresis (50%-70%)",
        "Filter MA (N=5)": "Tidak",
        "Total Switching (2 Jam)": v3_sw,
        "Switching / Jam": round(v3_sw / DURATION_HOURS, 2),
        "Reduksi vs V1 (%)": round((1 - v3_sw / max(v1_sw, 1)) * 100, 2),
        "Std Dev Sinyal (%)": round(std_raw_total, 3),
        "Std Dev Residual Noise (%)": round(std_res_noisy, 3),
    },
    {
        "Varian Kontroler": "V4: Hysteresis + Filter",
        "Filter MA (N=5)": "Ya",
        "Total Switching (2 Jam)": v4_sw,
        "Switching / Jam": round(v4_sw / DURATION_HOURS, 2),
        "Reduksi vs V1 (%)": round((1 - v4_sw / max(v1_sw, 1)) * 100, 2),
        "Std Dev Sinyal (%)": round(std_filt_total, 3),
        "Std Dev Residual Noise (%)": round(std_res_filt, 3),
    },
]

df_summary = pd.DataFrame(summary_rows)
df_summary.to_csv("data/e1_summary_results.csv", index=False)

print("\n=== RINGKASAN HASIL EKSPERIMEN E1 (2 JAM, 3600 SAMPEL) ===")
print(df_summary.to_string(index=False))
print("\n=== ANALISIS TEORI VS UKUR (FILTER MOVING AVERAGE N=5) ===")
print(f"Std Dev Residual Sebelum Filter (Ukur)         : {std_res_noisy:.3f} %")
print(f"Std Dev Residual Sesudah Filter (Ukur)         : {std_res_filt:.3f} %")
print(f"Std Dev Residual Sesudah Filter (Teori sigma/sqrt(N)): {std_res_teori_full:.3f} %")
print(f"Std Dev Teori Gaussian Murni (2.5/sqrt(5))     : {std_res_teori_gaussian:.3f} %")
print(f"Selisih Teori vs Ukur (Residual Total)         : {galat_teori_pct:.2f} %")

# ===================== 4. CETAK GRAFIK UNTUK PAPER IEEE =====================
# Grafik 1: Sinyal Sensor (Zoom 20 menit pertama agar spike & smoothing terlihat jelas)
zoom_mask = time_min <= 20.0
plt.figure(figsize=(8.5, 4.2), dpi=300)
plt.plot(time_min[zoom_mask], soil_noisy[zoom_mask], color="#90CAF9", linewidth=0.9, label="Sensor Mentah (Noisy + Spike)")
plt.plot(time_min[zoom_mask], soil_filtered[zoom_mask], color="#1565C0", linewidth=1.6, label="Hasil Filter Moving Average (N=5)")
plt.plot(time_min[zoom_mask], soil_ideal[zoom_mask], color="#212121", linestyle="--", linewidth=1.2, label="Sinyal Ideal")
plt.axhline(HYST_OFF, color="#2E7D32", linestyle=":", linewidth=1.2, label="Ambang Atas Hysteresis (70%)")
plt.axhline(SINGLE_THRESH, color="#EF6C00", linestyle="-.", linewidth=1.0, label="Ambang Tunggal (60%)")
plt.axhline(HYST_ON, color="#C62828", linestyle=":", linewidth=1.2, label="Ambang Bawah Hysteresis (50%)")
plt.xlabel("Waktu (menit)")
plt.ylabel("Kelembapan Media Tanam (%)")
plt.title("Perbandingan Sinyal Sensor Mentah vs Filter Moving Average (Zoom 20 Menit)")
plt.grid(True, linestyle="--", alpha=0.4)
plt.legend(loc="lower left", fontsize=8, ncol=2)
plt.tight_layout()
plt.savefig("analysis/fig_e1_timeseries.png", dpi=300)
plt.close()

# Grafik 2: Perbandingan Switching per Jam (4 Varian Kontroler)
labels = ["V1:\nAmbang\nTunggal", "V2:\nAmbang +\nFilter", "V3:\nHysteresis\n(50-70%)", "V4:\nHysteresis +\nFilter"]
sw_per_hour = [r["Switching / Jam"] for r in summary_rows]
colors = ["#E53935", "#FB8C00", "#1E88E5", "#2E7D32"]

plt.figure(figsize=(7.0, 4.2), dpi=300)
bars = plt.bar(labels, sw_per_hour, color=colors, width=0.55, edgecolor="black", linewidth=0.7)
for bar, val in zip(bars, sw_per_hour):
    plt.text(bar.get_x() + bar.get_width() / 2, val + max(sw_per_hour) * 0.02,
             f"{val:.1f}/jam", ha="center", va="bottom", fontsize=9, fontweight="bold")
plt.ylabel("Jumlah Switching Aktuator per Jam")
plt.title("Perbandingan Stabilitas Kontrol pada 4 Varian Kontroler (Durasi 2 Jam)")
plt.ylim(0, max(sw_per_hour) * 1.18)
plt.grid(axis="y", linestyle="--", alpha=0.4)
plt.tight_layout()
plt.savefig("analysis/fig_e1_switching.png", dpi=300)
plt.close()

print("\n[OK] File selesai dibuat:")
print(" - data/e1_raw_soil_2jam.csv")
print(" - data/e1_summary_results.csv")
print(" - analysis/fig_e1_timeseries.png")
print(" - analysis/fig_e1_switching.png")

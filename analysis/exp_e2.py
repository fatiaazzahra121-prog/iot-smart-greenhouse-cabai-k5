import argparse
import csv
import getpass
import json
import os
import threading
import time
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import paho.mqtt.client as mqtt

BROKER = "e60ffc6f.ala.asia-southeast1.emqxsl.com"
PORT = 8883
CA_CERT = "broker-config/emqxsl-ca.crt"
TOPIC_CMD = "nursery/cabai/node1/cmd"
TOPIC_ACK = "nursery/cabai/node1/ack"

CONDITIONS = [
    ("normal_qos0", "Normal (QoS 0)", 0),
    ("normal_qos1", "Normal (QoS 1)", 1),
    ("impair_qos0", "Gangguan (QoS 0)", 0),
    ("impair_qos1", "Gangguan (QoS 1)", 1),
]


def run_condition(mode, qos_level, trials, timeout_s, dash_pass):
    os.makedirs("data", exist_ok=True)
    out_csv = f"data/e2_raw_{mode}.csv"

    pending = {"cmd_id": None, "t_recv": None, "status": None}
    ack_event = threading.Event()
    connected_event = threading.Event()

    def on_connect(client, userdata, flags, reason_code, properties):
        if str(reason_code) == "Success":
            client.subscribe(TOPIC_ACK, qos=1)
            connected_event.set()
            print(f"[MQTT] Terhubung ke EMQX (mode={mode}, qos={qos_level})")
        else:
            print(f"[MQTT] Gagal konek: {reason_code}")

    def on_message(client, userdata, msg):
        t_now = time.perf_counter()
        try:
            data = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            return
        if data.get("cmd_id") == pending["cmd_id"]:
            pending["t_recv"] = t_now
            pending["status"] = data.get("status", "OK")
            ack_event.set()

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"exp_e2_{mode}_k5",
        protocol=mqtt.MQTTv5,
    )
    client.tls_set(ca_certs=CA_CERT)
    client.username_pw_set("dashboard_app", dash_pass)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(BROKER, PORT, keepalive=15)
    client.loop_start()

    if not connected_event.wait(timeout=10):
        client.loop_stop()
        raise RuntimeError("Timeout koneksi ke broker EMQX. Cek internet/password.")

    # Reset failsafe dulu sebelum mulai uji
    client.publish(TOPIC_CMD, json.dumps({"cmd": "RESET_FAILSAFE", "cmd_id": "init"}), qos=1)
    time.sleep(1.5)
    if "impair" in mode:
        input(">>> Koneksi TLS aman. Sekarang klik START di Clumsy, lalu tekan ENTER...")

    rows = []
    print(f"\n=== MULAI EKSPERIMEN E2: {mode} (QoS {qos_level}, {trials} percobaan) ===")

    for i in range(1, trials + 1):
        cmd_id = f"{mode}_{i}"
        cmd = "PUMP_ON" if i % 2 == 1 else "PUMP_OFF"
        payload = json.dumps({"cmd": cmd, "cmd_id": cmd_id})

        ack_event.clear()
        pending["cmd_id"] = cmd_id
        pending["t_recv"] = None
        pending["status"] = None

        t_send = time.perf_counter()
        ts_iso = datetime.now().isoformat(timespec="milliseconds")
        info = client.publish(TOPIC_CMD, payload, qos=qos_level)

        acked = ack_event.wait(timeout=timeout_s)
        if acked and pending["t_recv"] is not None:
            rtt_ms = (pending["t_recv"] - t_send) * 1000.0
            print(f"[{i:02d}/{trials}] {cmd:<8} | ACK OK | RTT = {rtt_ms:7.1f} ms")
        else:
            rtt_ms = ""
            print(f"[{i:02d}/{trials}] {cmd:<8} | HILANG / TIMEOUT (>{timeout_s}s, rc={info.rc})")

        rows.append({
            "timestamp": ts_iso,
            "condition": mode,
            "qos": qos_level,
            "trial": i,
            "cmd": cmd,
            "cmd_id": cmd_id,
            "acked": int(acked),
            "rtt_ms": f"{rtt_ms:.2f}" if acked else "",
        })
        time.sleep(0.6)

    # Kembalikan pompa ke mode AUTO setelah selesai
    client.publish(TOPIC_CMD, json.dumps({"cmd": "MODE_AUTO", "cmd_id": "done"}), qos=1)
    time.sleep(0.5)
    client.loop_stop()
    client.disconnect()

    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    rtts = [float(r["rtt_ms"]) for r in rows if r["acked"] == 1]
    loss_pct = (1.0 - len(rtts) / trials) * 100.0
    med = np.median(rtts) if rtts else float("nan")
    p95 = np.percentile(rtts, 95) if rtts else float("nan")
    print(f"--- Selesai {mode}: Median={med:.1f} ms | P95={p95:.1f} ms | Loss={loss_pct:.1f}% ---")
    print(f"Tersimpan di: {out_csv}\n")


def summarize_and_plot():
    os.makedirs("analysis", exist_ok=True)
    all_rows = []
    summary_rows = []

    print("\n=== RINGKASAN EKSPERIMEN E2 (QoS 0 vs QoS 1) ===")
    print(f"{'Kondisi':<20} | {'N':>3} | {'Median (ms)':>11} | {'P95 (ms)':>10} | {'Loss (%)':>8}")
    print("-" * 64)

    for mode, label, qos in CONDITIONS:
        path = f"data/e2_raw_{mode}.csv"
        if not os.path.exists(path):
            print(f"[SKIP] File belum ada: {path}")
            continue

        with open(path, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        all_rows.extend(rows)

        total = len(rows)
        rtts = [float(r["rtt_ms"]) for r in rows if r["acked"] == "1" and r["rtt_ms"]]
        lost = total - len(rtts)
        loss_pct = (lost / total * 100.0) if total else 0.0
        med = float(np.median(rtts)) if rtts else 0.0
        p95 = float(np.percentile(rtts, 95)) if rtts else 0.0
        mean = float(np.mean(rtts)) if rtts else 0.0

        summary_rows.append({
            "condition": mode,
            "label": label,
            "qos": qos,
            "trials": total,
            "received": len(rtts),
            "lost": lost,
            "loss_pct": round(loss_pct, 2),
            "median_ms": round(med, 2),
            "p95_ms": round(p95, 2),
            "mean_ms": round(mean, 2),
        })
        print(f"{label:<20} | {total:>3} | {med:>11.1f} | {p95:>10.1f} | {loss_pct:>7.1f}%")

    if not summary_rows:
        print("Belum ada data E2 untuk diringkas.")
        return

    with open("data/e2_qos_all.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        writer.writeheader()
        writer.writerows(all_rows)

    with open("data/e2_qos_summary.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
        writer.writeheader()
        writer.writerows(summary_rows)

    # Buat grafik perbandingan 2 panel (Latensi Median & P95 + Persentase Loss)
    labels = [r["label"] for r in summary_rows]
    medians = [r["median_ms"] for r in summary_rows]
    p95s = [r["p95_ms"] for r in summary_rows]
    losses = [r["loss_pct"] for r in summary_rows]
    x = np.arange(len(labels))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))

    w = 0.35
    b1 = ax1.bar(x - w / 2, medians, w, label="Median RTT", color="#2b7bba")
    b2 = ax1.bar(x + w / 2, p95s, w, label="P95 RTT", color="#e67e22")
    ax1.set_title("Latensi Perintah-ke-ACK (QoS 0 vs QoS 1)")
    ax1.set_ylabel("Latensi (ms)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=15, ha="right")
    ax1.grid(axis="y", linestyle="--", alpha=0.4)
    ax1.legend()
    for bar in list(b1) + list(b2):
        h = bar.get_height()
        ax1.annotate(f"{h:.0f}", (bar.get_x() + bar.get_width() / 2, h),
                     xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8)

    b3 = ax2.bar(x, losses, width=0.5, color="#c0392b")
    ax2.set_title("Persentase Perintah Hilang / Timeout")
    ax2.set_ylabel("Packet/Command Loss (%)")
    ax2.set_ylim(0, max(10, max(losses) + 10))
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, rotation=15, ha="right")
    ax2.grid(axis="y", linestyle="--", alpha=0.4)
    for bar in b3:
        h = bar.get_height()
        ax2.annotate(f"{h:.1f}%", (bar.get_x() + bar.get_width() / 2, h),
                     xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8)

    plt.tight_layout()
    out_png = "analysis/fig_e2_qos_comparison.png"
    plt.savefig(out_png, dpi=200)
    print(f"\nCSV gabungan : data/e2_qos_all.csv & data/e2_qos_summary.csv")
    print(f"Grafik E2    : {out_png}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["normal_qos0", "normal_qos1", "impair_qos0", "impair_qos1"])
    parser.add_argument("--trials", type=int, default=30)
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--summarize", action="store_true")
    args = parser.parse_args()

    if args.summarize:
        summarize_and_plot()
    elif args.mode:
        qos_map = dict((m, q) for m, _, q in CONDITIONS)
        dash_pass = getpass.getpass("Password akun 'dashboard_app': ")
        run_condition(args.mode, qos_map[args.mode], args.trials, args.timeout, dash_pass)
    else:
        print("Gunakan --mode [normal_qos0|normal_qos1|impair_qos0|impair_qos1] atau --summarize")
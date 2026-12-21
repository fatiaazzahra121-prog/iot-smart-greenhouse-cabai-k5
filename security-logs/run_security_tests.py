import json
import time
import getpass
from datetime import datetime
import paho.mqtt.client as mqtt

BROKER = "e60ffc6f.ala.asia-southeast1.emqxsl.com"
PORT = 8883
CA_CERT = "broker-config/emqxsl-ca.crt"
LOG_FILE = "security-logs/security_test_log.txt"

logs = []


def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)
    logs.append(line)


def run_test_1_auth():
    log("=== UJI 1: AUTENTIKASI DITOLAK (PASSWORD SALAH) ===")
    result = {"rc": None}

    def on_connect(client, userdata, flags, reason_code, properties):
        result["rc"] = str(reason_code)
        log(f"[TEST 1] Respon Broker: {reason_code}")

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="uji_auth_ilegal", protocol=mqtt.MQTTv5)
    c.tls_set(ca_certs=CA_CERT)
    c.username_pw_set("node_cabai", "PASSWORD_SALAH_12345")
    c.on_connect = on_connect
    c.connect(BROKER, PORT, 15)
    c.loop_start()
    time.sleep(3)
    c.loop_stop()
    c.disconnect()
    if result["rc"] is None:
        log("[TEST 1] Koneksi ditolak / timeout oleh broker.")


def run_test_2_acl(node_pass):
    log("\n=== UJI 2: OTORISASI ACL DITOLAK (node_cabai PUBLISH KE /cmd) ===")
    pub_rc = {"rc": None}

    def on_connect(client, userdata, flags, reason_code, properties):
        log(f"[TEST 2] Login node_cabai: {reason_code}")

    def on_publish(client, userdata, mid, reason_code, properties):
        pub_rc["rc"] = str(reason_code)
        log(f"[TEST 2] PUBACK Broker untuk publish ke /cmd: {reason_code}")

    def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
        log(f"[TEST 2] Disconnect event: {reason_code}")

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="uji_acl_ilegal", protocol=mqtt.MQTTv5)
    c.tls_set(ca_certs=CA_CERT)
    c.username_pw_set("node_cabai", node_pass)
    c.on_connect = on_connect
    c.on_publish = on_publish
    c.on_disconnect = on_disconnect
    c.connect(BROKER, PORT, 15)
    c.loop_start()
    time.sleep(2)

    topic_ilegal = "nursery/cabai/node1/cmd"
    payload = json.dumps({"cmd": "PUMP_ON", "source": "unauthorized_acl_test"})
    log(f"[TEST 2] Mencoba publish QoS 1 ke '{topic_ilegal}'...")
    info = c.publish(topic_ilegal, payload, qos=1)
    time.sleep(3)
    c.loop_stop()
    c.disconnect()
    if pub_rc["rc"] is None:
        log("[TEST 2] Publish tidak mendapat PUBACK sukses (ditolak/diputus ACL broker).")


def run_test_4_antireplay(node_pass):
    log("\n=== UJI 4: ANTI-REPLAY (INJEKSI ULANG seq=1 LAMA) ===")

    def on_connect(client, userdata, flags, reason_code, properties):
        log(f"[TEST 4] Login node_cabai: {reason_code}")

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="uji_replay_k5", protocol=mqtt.MQTTv5)
    c.tls_set(ca_certs=CA_CERT)
    c.username_pw_set("node_cabai", node_pass)
    c.on_connect = on_connect
    c.connect(BROKER, PORT, 15)
    c.loop_start()
    time.sleep(2)

    replay_payload = json.dumps({
        "seq": 1,
        "soil_noisy": 12.3,
        "soil_filt": 12.3,
        "temp": 28.0,
        "hum": 65.0,
        "pump": True,
        "failsafe": False,
        "mode": "AUTO",
        "buffered": False
    })
    log(f"[TEST 4] Mengirim paket replay (seq=1) ke nursery/cabai/node1/telemetry...")
    c.publish("nursery/cabai/node1/telemetry", replay_payload, qos=1)
    time.sleep(2)
    c.loop_stop()
    c.disconnect()
    log("[TEST 4] Selesai! Cek Dashboard & Debug Node-RED -> harus muncul '[REPLAY DITOLAK] seq=1 <= last_seq=...'")


if __name__ == "__main__":
    print("Masukkan password akun 'node_cabai' (input tersembunyi, tidak disimpan ke file):")
    node_pass = getpass.getpass("Password node_cabai: ")

    run_test_1_auth()
    run_test_2_acl(node_pass)
    run_test_4_antireplay(node_pass)

    with open(LOG_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(logs) + "\n")
    print(f"\nLog teks tersimpan aman di: {LOG_FILE}")
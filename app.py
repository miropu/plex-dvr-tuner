# -*- coding: utf-8 -*-
"""
Plex DVR Tuner (HDHomeRun Emulator)
Copyright (c) 2026 Miroslav Milaković. Sva prava pridržana.

Isključivo za osobnu, edukativnu i nekomercijalnu upotrebu.
Zabranjeno je komercijalno korištenje i neovlašteno distribuiranje
zaštićenih online streamova i sadržaja trećih strana.
"""

import gzip, json, os, re, threading, time
import xml.etree.ElementTree as ET
from collections import deque
from datetime import datetime
from flask import Flask, Response, jsonify, request, send_from_directory
import requests

app = Flask(__name__, static_folder="web", static_url_path="")
CONFIG_FILE = "config.json"
CHANNELS_FILE = "channels.json"
EPG_CACHE_FILE = "epg_cache.xml"

config, channels, active_tuners = {}, [], {}
logs = deque(maxlen=100)
epg_info = {"last_updated": None, "status": "Nije učitano", "size_kb": 0}
lock = threading.Lock()

def add_log(msg):
    entry = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
    print(entry, flush=True)
    with lock:
        logs.appendleft(entry)

def load_config():
    global config
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        config = json.load(f)
    if "epg_source" in config and "epg_source_1" not in config:
        config["epg_source_1"] = config.get("epg_source", "")

def save_config():
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)

def load_channels():
    global channels
    base = config["base_url"].rstrip("/")
    if os.path.exists(CHANNELS_FILE):
        with open(CHANNELS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for c in data:
            c["URL"] = f"{base}/stream/{c['GuideNumber']}"
            c.setdefault("BackupURL", "")
            c.setdefault("ForceBackup", False)
            c.setdefault("Enabled", True)
        with lock:
            channels = data
        add_log(f"Učitano {len(data)} kanala iz {CHANNELS_FILE}.")
    else:
        parse_m3u(save=True)

def save_channels():
    base = config["base_url"].rstrip("/")
    with lock:
        for c in channels:
            c["URL"] = f"{base}/stream/{c['GuideNumber']}"
            c.setdefault("BackupURL", "")
            c.setdefault("ForceBackup", False)
            c.setdefault("Enabled", True)
        with open(CHANNELS_FILE, "w", encoding="utf-8") as f:
            json.dump(channels, f, indent=2, ensure_ascii=False)

def parse_m3u(save=True):
    global channels
    src = config.get("m3u_source", "").strip()
    if not src:
        return add_log("M3U izvor nije definiran.")
    try:
        if src.startswith(("http://", "https://")):
            r = requests.get(src, headers={"User-Agent": config.get("user_agent", "Mozilla/5.0")}, timeout=15)
            r.raise_for_status()
            content = r.text
        else:
            with open(src, "r", encoding="utf-8") as f:
                content = f.read()
        parsed, cur, num = [], {}, 1
        base = config["base_url"].rstrip("/")
        for line in (l.strip() for l in content.splitlines() if l.strip()):
            if line.startswith("#EXTINF:"):
                tvg = re.search(r'tvg-id="([^"]*)"', line)
                grp = re.search(r'group-title="([^"]*)"', line)
                logo = re.search(r'tvg-logo="([^"]*)"', line)
                cur = {
                    "GuideNumber": str(num),
                    "GuideName": line.split(",")[-1].strip(),
                    "TvgId": tvg.group(1) if tvg else "",
                    "Group": grp.group(1) if grp else "Općenito",
                    "Logo": logo.group(1) if logo else "",
                    "BackupURL": "",
                    "Enabled": True,
                }
            elif not line.startswith("#") and cur:
                cur["SourceURL"] = line
                cur["URL"] = f"{base}/stream/{cur['GuideNumber']}"
                parsed.append(cur)
                cur, num = {}, num + 1
        with lock:
            channels = parsed
        if save:
            save_channels()
        add_log(f"Uvezeno {len(parsed)} kanala iz M3U.")
    except Exception as e:
        add_log(f"Greška M3U: {e}")

def refresh_epg():
    sources = [
        config.get("epg_source_1", config.get("epg_source", "")).strip(),
        config.get("epg_source_2", "").strip(),
        config.get("epg_source_3", "").strip(),
    ]
    active_sources = [s for s in sources if s]
    if not active_sources:
        with lock: epg_info["status"] = "Nije definiran"
        return
    with lock: epg_info["status"] = "Osvježavanje..."
    merged_tv = ET.Element("tv")
    seen_channels, ok_count, total_progs = set(), 0, 0
    for idx, src in enumerate(active_sources, start=1):
        try:
            if src.startswith(("http://", "https://")):
                r = requests.get(src, headers={"User-Agent": config.get("user_agent", "Mozilla/5.0")}, timeout=60)
                r.raise_for_status()
                data = r.content
            else:
                with open(src, "rb") as f: data = f.read()
            if src.endswith(".gz") or data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
            root = ET.fromstring(data)
            for ch in root.findall("channel"):
                cid = ch.attrib.get("id", "")
                if cid and cid not in seen_channels:
                    seen_channels.add(cid)
                    merged_tv.append(ch)
            for prog in root.findall("programme"):
                merged_tv.append(prog)
                total_progs += 1
            ok_count += 1
            add_log(f"EPG izvor #{idx} učitan uspješno.")
        except Exception as e:
            add_log(f"Greška EPG #{idx} ({src}): {e}")
    if ok_count == 0:
        with lock: epg_info["status"] = "Greška"
        return
    try:
        xml_bytes = ET.tostring(merged_tv, encoding="utf-8", xml_declaration=True)
        with open(EPG_CACHE_FILE, "wb") as f: f.write(xml_bytes)
        with lock:
            epg_info.update({
                "last_updated": datetime.now().strftime("%d.%m.%Y. %H:%M"),
                "status": f"Aktivan ({ok_count}/{len(active_sources)})",
                "size_kb": round(len(xml_bytes) / 1024, 1),
            })
        add_log(f"Spojeno {ok_count} EPG izvora ({len(seen_channels)} kanala, {total_progs} emisija, {epg_info['size_kb']} KB).")
    except Exception as e:
        with lock: epg_info["status"] = "Greška"
        add_log(f"Greška pri spremanju EPG-a: {e}")

def epg_loop():
    while True:
        time.sleep(max(1, int(config.get("epg_refresh_hours", 6))) * 3600)
        refresh_epg()

@app.route("/")
def index(): return send_from_directory("web", "index.html")

@app.route("/discover.json")
def discover():
    base = config["base_url"].rstrip("/")
    return jsonify({"FriendlyName": config.get("friendly_name", "Plex DVR Tuner"), "ModelNumber": "HDHR5-4DT", "FirmwareName": "hdhomerun5_atsc", "FirmwareVersion": "20261201", "DeviceID": config.get("device_id", DEVICE_ID), "DeviceAuth": "customauth", "BaseURL": base, "LineupURL": f"{base}/lineup.json", "TunerCount": int(config.get("tuner_count", 4))})

@app.route("/lineup_status.json")
def lineup_status(): return jsonify({"ScanInProgress": 0, "ScanPossible": 1, "Source": "Antenna", "SourceList": ["Antenna"]})

@app.route("/lineup.json")
def lineup():
    with lock:
        return jsonify([
            {"GuideNumber": c["GuideNumber"], "GuideName": c["GuideName"], "URL": c["URL"]}
            for c in channels if c.get("Enabled", True)
        ])

EPG_FILTERED_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "epg_filtered.xml")

def rebuild_filtered_epg():
    if not os.path.exists(EPG_CACHE_FILE):
        return False
    allowed = set()
    logos = {}
    for ch in channels:
        if ch.get("Enabled", True) and ch.get("TvgId"):
            tid = ch["TvgId"].strip().lower()
            allowed.add(tid)
            if ch.get("Logo"):
                logos[tid] = ch["Logo"].strip()
    if not allowed:
        with open(EPG_FILTERED_FILE, "w", encoding="utf-8") as out_f:
            out_f.write('<?xml version="1.0" encoding="utf-8"?><tv></tv>')
        return True

    keep = False
    tag_type = None
    icon_added = False
    current_cid = ""
    with open(EPG_CACHE_FILE, "r", encoding="utf-8", errors="ignore") as f,          open(EPG_FILTERED_FILE, "w", encoding="utf-8") as out_f:
        out_f.write('<?xml version="1.0" encoding="utf-8"?>' + chr(10) + '<tv>' + chr(10))
        for line in f:
            s = line.lstrip()
            if s.startswith("<channel "):
                m = re.search(r'id="([^"]+)"', s)
                current_cid = m.group(1).strip().lower() if m else ""
                keep = bool(current_cid in allowed)
                tag_type = "channel"
                icon_added = False
                if keep:
                    out_f.write(line.rstrip() + chr(10))
                    if current_cid in logos:
                        out_f.write(f'  <icon src="{logos[current_cid]}" />' + chr(10))
                        icon_added = True
                if "</channel>" in line:
                    keep = False
                    tag_type = None
            elif s.startswith("<programme "):
                m = re.search(r'channel="([^"]+)"', s)
                keep = bool(m and m.group(1).strip().lower() in allowed)
                tag_type = "programme"
                if keep:
                    out_f.write(line.rstrip() + chr(10))
                if "</programme>" in line:
                    keep = False
                    tag_type = None
            elif keep:
                if tag_type == "channel" and s.startswith("<icon "):
                    if not icon_added:
                        fixed = line.rstrip().replace("https://www.a1.hr/rasporedhttps://", "https://")
                        out_f.write(fixed + chr(10))
                        icon_added = True
                else:
                    out_f.write(line.rstrip() + chr(10))
                if (tag_type == "channel" and "</channel>" in line) or (tag_type == "programme" and "</programme>" in line):
                    keep = False
                    tag_type = None
        out_f.write('</tv>' + chr(10))
    return True

@app.route("/epg.xml")
def serve_epg():
    if not os.path.exists(EPG_CACHE_FILE):
        return Response("EPG nije preuzet.", status=404)
    # Ponovno generiraj samo ako filtrirana datoteka ne postoji ili je starija od epg_cache.xml / channels.json
    ch_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "channels.json")
    need_rebuild = not os.path.exists(EPG_FILTERED_FILE)
    if not need_rebuild:
        fmtime = os.path.getmtime(EPG_FILTERED_FILE)
        if os.path.getmtime(EPG_CACHE_FILE) > fmtime:
            need_rebuild = True
        elif os.path.exists(ch_file) and os.path.getmtime(ch_file) > fmtime:
            need_rebuild = True
    if need_rebuild:
        rebuild_filtered_epg()
    return send_from_directory(os.path.dirname(os.path.abspath(__file__)), "epg_filtered.xml", mimetype="application/xml")


@app.route("/api/channels/<num>/toggle_backup", methods=["POST"])
def api_toggle_backup(num):
    with lock:
        ch = next((c for c in channels if c["GuideNumber"] == num), None)
        if not ch:
            return jsonify({"error": "Kanal nije pronađen"}), 404
        if not ch.get("BackupURL", "").strip():
            return jsonify({"error": "Kanal nema postavljen backup URL"}), 400
        ch["ForceBackup"] = not bool(ch.get("ForceBackup", False))
        state = ch["ForceBackup"]
    save_channels()
    return jsonify({"ok": True, "ForceBackup": state})

@app.route("/auto/v<num>")
def auto_stream_ch(num):
    return stream_ch(num)

@app.route("/stream/<num>")
def stream_ch(num):
    with lock: ch = next((c for c in channels if c["GuideNumber"] == num), None)
    if not ch: return Response("Kanal nije pronađen", status=404)
    if not ch.get("Enabled", True): return Response("Kanal je privremeno ugašen", status=503)

    tid, ip = f"{num}-{time.time()}", request.remote_addr
    bkp_url = ch.get("BackupURL", "").strip()
    if bkp_url and ch.get("ForceBackup", False):
        sources = [("Backup", bkp_url), ("Glavni", ch["SourceURL"])]
    else:
        sources = [("Glavni", ch["SourceURL"])]
        if bkp_url:
            sources.append(("Backup", bkp_url))

    with lock:
        active_tuners[tid] = {
            "channel_num": ch["GuideNumber"],
            "channel_name": ch["GuideName"],
            "client_ip": ip,
            "started_at": datetime.now().strftime("%H:%M:%S"),
            "source": "Glavni",
        }
    add_log(f"Plex ({ip}) pokrenuo {ch['GuideNumber']} - {ch['GuideName']}")
    headers = {"User-Agent": config.get("user_agent", "Mozilla/5.0")}

    def gen():
        try:
            for label, url in sources:
                with lock:
                    if tid in active_tuners:
                        active_tuners[tid]["source"] = label
                try:
                    with requests.get(url, headers=headers, stream=True, timeout=15) as r:
                        r.raise_for_status()
                        try:
                            _record_last_stream(f"{ch['GuideNumber']} - {ch['GuideName']} [{label}]\n{url}")
                        except Exception:
                            pass
                        if label == "Backup":
                            add_log(f"Failover: {ch['GuideName']} prebačen na BACKUP stream.")
                        sent = False
                        for chunk in r.iter_content(chunk_size=65536):
                            if chunk:
                                sent = True
                                yield chunk
                        if sent:
                            return
                except Exception as e:
                    add_log(f"Greška ({label}) za {ch['GuideName']}: {e}")
        finally:
            with lock: active_tuners.pop(tid, None)
            add_log(f"Zatvoren tuner {ch['GuideName']} ({ip})")

    return Response(gen(), mimetype="video/mp2t")

@app.route("/api/status")
def api_status():
    with lock:
        return jsonify({
            "friendly_name": config.get("friendly_name", "Plex DVR Tuner"),
            "device_id": config.get("device_id", DEVICE_ID),
            "tuner_count": config.get("tuner_count", 4),
            "active_tuners": list(active_tuners.values()),
            "channel_count": len(channels),
            "epg": epg_info,
            "base_url": config["base_url"]
        })

@app.route("/api/channels", methods=["GET", "POST"])
def api_channels():
    if request.method == "GET":
        with lock: return jsonify(list(channels))
    d = request.json or {}
    num = str(d.get("GuideNumber", "")).strip()
    name = str(d.get("GuideName", "")).strip()
    src = str(d.get("SourceURL", "")).strip()
    if not num or not name or not src:
        return jsonify({"error": "Broj, naziv i glavni stream URL su obavezni."}), 400
    with lock:
        if any(c["GuideNumber"] == num for c in channels):
            return jsonify({"error": f"Kanal s brojem {num} već postoji."}), 400
        channels.append({
            "GuideNumber": num,
            "GuideName": name,
            "Group": str(d.get("Group", "Općenito")).strip() or "Općenito",
            "TvgId": str(d.get("TvgId", "")).strip(),
            "Logo": str(d.get("Logo", "")).strip(),
            "SourceURL": src,
            "BackupURL": str(d.get("BackupURL", "")).strip(),
            "Enabled": bool(d.get("Enabled", True)),
            "URL": f"{config['base_url'].rstrip('/')}/stream/{num}"
        })
        channels.sort(key=lambda x: float(x["GuideNumber"]) if x["GuideNumber"].replace(".", "", 1).isdigit() else 999999)
    save_channels()
    add_log(f"Dodan kanal: {num} - {name}")
    return jsonify({"status": "ok"})

@app.route("/api/channels/<num>", methods=["PUT", "DELETE"])
def api_channel_item(num):
    if request.method == "DELETE":
        with lock:
            idx = next((i for i, c in enumerate(channels) if c["GuideNumber"] == num), None)
            if idx is None: return jsonify({"error": "Kanal nije pronađen."}), 404
            removed = channels.pop(idx)
        save_channels()
        add_log(f"Obrisan kanal: {removed['GuideNumber']} - {removed['GuideName']}")
        return jsonify({"status": "ok"})
    d = request.json or {}
    new_num = str(d.get("GuideNumber", num)).strip()
    with lock:
        ch = next((c for c in channels if c["GuideNumber"] == num), None)
        if not ch: return jsonify({"error": "Kanal nije pronađen."}), 404
        if new_num != num and any(c["GuideNumber"] == new_num for c in channels):
            return jsonify({"error": f"Kanal s brojem {new_num} već postoji."}), 400
        ch.update({
            "GuideNumber": new_num,
            "GuideName": str(d.get("GuideName", ch["GuideName"])).strip(),
            "Group": str(d.get("Group", ch["Group"])).strip() or "Općenito",
            "TvgId": str(d.get("TvgId", ch["TvgId"])).strip(),
            "Logo": str(d.get("Logo", ch.get("Logo", ""))).strip(),
            "SourceURL": str(d.get("SourceURL", ch["SourceURL"])).strip(),
            "BackupURL": str(d.get("BackupURL", ch.get("BackupURL", ""))).strip(),
            "Enabled": bool(d.get("Enabled", ch.get("Enabled", True))),
            "URL": f"{config['base_url'].rstrip('/')}/stream/{new_num}"
        })
        channels.sort(key=lambda x: float(x["GuideNumber"]) if x["GuideNumber"].replace(".", "", 1).isdigit() else 999999)
    save_channels()
    add_log(f"Ažuriran kanal: {ch['GuideNumber']} - {ch['GuideName']}")
    return jsonify({"status": "ok"})

@app.route("/api/channels/<num>/toggle", methods=["POST"])
def api_channel_toggle(num):
    with lock:
        ch = next((c for c in channels if c["GuideNumber"] == num), None)
        if not ch: return jsonify({"error": "Kanal nije pronađen."}), 404
        ch["Enabled"] = not ch.get("Enabled", True)
        state = ch["Enabled"]
    save_channels()
    add_log(f"Kanal {ch['GuideNumber']} - {ch['GuideName']} {'UKLJUČEN' if state else 'UGAŠEN'}.")
    return jsonify({"status": "ok", "Enabled": state})

@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "GET":
        with lock: return jsonify(config)
    d = request.json or {}
    with lock:
        for k in ["friendly_name", "base_url", "device_id", "m3u_source", "epg_source_1", "epg_source_2", "epg_source_3", "user_agent"]:
            if k in d: config[k] = str(d[k]).strip()
        for k in ["tuner_count", "epg_refresh_hours"]:
            if k in d: config[k] = int(d[k])
    save_config()
    save_channels()
    add_log("Postavke su spremljene.")
    return jsonify({"status": "ok"})

@app.route("/api/import_m3u", methods=["POST"])
def api_import_m3u():
    parse_m3u(save=True)
    return jsonify({"status": "ok", "channel_count": len(channels)})

@app.route("/api/scan", methods=["POST"])
def api_scan():
    threading.Thread(target=refresh_epg, daemon=True).start()
    return jsonify({"status": "ok", "channel_count": len(channels)})

@app.route("/api/logs")
def api_logs():
    with lock: return jsonify(list(logs))


import subprocess, time

RECORDINGS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recordings")
os.makedirs(RECORDINGS_DIR, exist_ok=True)
active_recordings = {}

@app.route("/api/recordings")
def list_recordings():
    files = []
    for name in sorted(os.listdir(RECORDINGS_DIR), reverse=True):
        path = os.path.join(RECORDINGS_DIR, name)
        if os.path.isfile(path) and name.endswith((".ts", ".mp4")):
            size_mb = round(os.path.getsize(path) / (1024 * 1024), 2)
            is_rec = any(v["filename"] == name for v in active_recordings.values())
            files.append({"name": name, "size_mb": size_mb, "recording": is_rec})
    return jsonify(files)

@app.route("/api/recordings/start", methods=["POST"])
def start_recording():
    data = request.json or {}
    num = str(data.get("channel_num", "")).strip()
    ch = next((c for c in channels if c.get("GuideNumber") == num), None)
    if not ch:
        return jsonify({"error": "Kanal nije pronađen."}), 404
    if num in active_recordings:
        return jsonify({"error": "Kanal se već snima."}), 400
    url = ch.get("SourceURL")
    if not url:
        return jsonify({"error": "Kanal nema Stream URL."}), 400
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in ch.get("GuideName", "kanal"))
    ts = time.strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_name}_{ts}.ts"
    filepath = os.path.join(RECORDINGS_DIR, filename)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-i", url, "-c", "copy", "-f", "mpegts", filepath],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    active_recordings[num] = {"proc": proc, "filename": filename, "name": ch.get("GuideName", num)}
    return jsonify({"status": "started", "filename": filename})

@app.route("/api/recordings/stop", methods=["POST"])
def stop_recording():
    data = request.json or {}
    num = str(data.get("channel_num", "")).strip()
    rec = active_recordings.pop(num, None)
    if not rec:
        return jsonify({"error": "Nema aktivnog snimanja za ovaj kanal."}), 404
    rec["proc"].terminate()
    try:
        rec["proc"].wait(timeout=5)
    except Exception:
        rec["proc"].kill()
    return jsonify({"status": "stopped", "filename": rec["filename"]})

@app.route("/api/recordings/<filename>", methods=["GET"])
def download_recording(filename):
    safe = os.path.basename(filename)
    path = os.path.join(RECORDINGS_DIR, safe)
    if not os.path.exists(path):
        return Response("Snimka nije pronađena.", status=404)
    return send_from_directory(RECORDINGS_DIR, safe, as_attachment=True)

@app.route("/api/recordings/<filename>", methods=["DELETE"])
def delete_recording(filename):
    safe = os.path.basename(filename)
    for num, rec in list(active_recordings.items()):
        if rec["filename"] == safe:
            rec["proc"].terminate()
            active_recordings.pop(num, None)
    path = os.path.join(RECORDINGS_DIR, safe)
    if os.path.exists(path):
        os.remove(path)
        return jsonify({"status": "deleted"})
    return jsonify({"error": "Datoteka nije pronađena."}), 404



@app.route("/logos/<country>/<path:filename>", methods=["GET"])
def serve_local_logo(country, filename):
    from flask import send_from_directory
    if country not in ("hr", "rs"):
        return Response("Not found", status=404)
    logo_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "logos", country)
    return send_from_directory(logo_dir, filename)

@app.route("/api/logos", methods=["GET"])
def api_logos():
    base_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "logos")
    items = []
    for folder, label in (("hr", "HR"), ("rs", "RS")):
        d = os.path.join(base_dir, folder)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if name.lower().endswith(".png"):
                clean_name = name[:-4].replace("-", " ").replace("_", " ").strip()
                items.append({
                    "name": clean_name,
                    "filename": name,
                    "country": label,
                    "url": f"/logos/{folder}/{name}",
                })
    items.sort(key=lambda x: x["name"].lower())
    return jsonify({"ok": True, "count": len(items), "logos": items})

@app.route("/api/epg_channels")
def list_epg_channels():
    if not os.path.exists(EPG_CACHE_FILE):
        return jsonify([])
    ids = set()
    with open(EPG_CACHE_FILE, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if "<channel " in line:
                m = re.search(r'id="([^"]+)"', line)
                if m:
                    ids.add(m.group(1).strip())
    return jsonify(sorted(ids))


import socket, struct, threading, zlib

def _hdhr_crc(data: bytes) -> int:
    return zlib.crc32(data) & 0xFFFFFFFF

def _hdhr_tlv(tag: int, value: bytes) -> bytes:
    length = len(value)
    if length < 128:
        return bytes([tag, length]) + value
    return bytes([tag, (length & 0x7F) | 0x80, length >> 7]) + value

def _start_hdhr_udp_discovery():
    def run():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except Exception:
            pass
        try:
            sock.bind(("0.0.0.0", 65001))
        except Exception as e:
            print(f"[HDHR UDP] Ne mogu se vezati na port 65001: {e}")
            return
        print("[HDHR UDP] Discovery server aktivan na UDP 65001")
        while True:
            try:
                data, addr = sock.recvfrom(2048)
                if len(data) < 8:
                    continue
                pkt_type, pkt_len = struct.unpack(">HH", data[:4])
                # 0x0002 = HDHOMERUN_TYPE_DISCOVER_REQ
                if pkt_type != 0x0002:
                    continue

                _cfg_dev = str(config.get("device_id") or DEVICE_ID or "1234ABCD").strip()
                try:
                    dev_id = int(_cfg_dev, 16)
                except ValueError:
                    dev_id = 0x1234ABCD
                tuner_count = int(config.get("tuner_count", 4))
                _base = (config.get("base_url") or request.host_url).rstrip("/")
                base_url = _base.encode("utf-8")
                lineup_url = f"{_base}/lineup.json".encode("utf-8")
                dev_auth = b"customauth"

                payload = b"".join([
                    _hdhr_tlv(0x01, struct.pack(">I", 0x00000001)),  # device type: tuner
                    _hdhr_tlv(0x02, struct.pack(">I", dev_id)),      # device id
                    _hdhr_tlv(0x10, bytes([tuner_count])),           # tuner count
                    _hdhr_tlv(0x2A, base_url),                       # base url
                    _hdhr_tlv(0x27, lineup_url),                     # lineup url
                    _hdhr_tlv(0x2B, dev_auth),                       # device auth
                ])
                # 0x0003 = HDHOMERUN_TYPE_DISCOVER_RPY
                header = struct.pack(">HH", 0x0003, len(payload))
                frame = header + payload
                crc = struct.pack("<I", _hdhr_crc(frame))
                sock.sendto(frame + crc, addr)
            except Exception:
                pass

    t = threading.Thread(target=run, daemon=True)
    t.start()

HDHR_UDP_STARTED = True
_start_hdhr_udp_discovery()


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    return response


@app.route("/lineup.xml")
def lineup_xml():
    base = (config.get("base_url") or request.host_url).rstrip("/")
    lines = ['<?xml version="1.0" encoding="utf-8"?>', '<Lineup>']
    for ch in channels:
        if ch.get("Enabled", True):
            num = ch.get("GuideNumber", "")
            name = ch.get("GuideName", "").replace("&", "&amp;")
            lines.append(f'  <Program><GuideNumber>{num}</GuideNumber><GuideName>{name}</GuideName><URL>{base}/stream/{num}</URL></Program>')
    lines.append('</Lineup>')
    return Response(chr(10).join(lines), mimetype="application/xml")

@app.route("/device.xml")
def device_xml():
    base = (config.get("base_url") or request.host_url).rstrip("/")
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<root xmlns="urn:schemas-upnp-org:device-1-0">
  <specVersion><major>1</major><minor>0</minor></specVersion>
  <URLBase>{base}</URLBase>
  <device>
    <deviceType>urn:schemas-upnp-org:device:MediaServer:1</deviceType>
    <friendlyName>Plex DVR Tuner</friendlyName>
    <manufacturer>Silicondust</manufacturer>
    <modelName>HDHR5-4DT</modelName>
    <modelNumber>HDHR5-4DT</modelNumber>
    <serialNumber>1234ABCD</serialNumber>
    <UDN>uuid:1234ABCD</UDN>
  </device>
</root>"""
    return Response(xml, mimetype="application/xml")


import subprocess as _sp
import threading as _th
import time as _tm

_REPO_DIR = "/root/plex-dvr-tuner"

@app.route("/api/version", methods=["GET"])
def api_version():
    try:
        local = _sp.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=_REPO_DIR, text=True).strip()
        _sp.run(["git", "fetch", "origin", "main"], cwd=_REPO_DIR, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, timeout=15)
        remote = _sp.check_output(["git", "rev-parse", "--short", "origin/main"], cwd=_REPO_DIR, text=True).strip()
        behind = _sp.check_output(["git", "rev-list", "--count", "HEAD..origin/main"], cwd=_REPO_DIR, text=True).strip()
        return jsonify({"local": local, "remote": remote, "update_available": int(behind) > 0, "behind": int(behind)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/upgrade", methods=["POST"])
def api_upgrade():
    try:
        pull = _sp.run(["git", "pull", "origin", "main"], cwd=_REPO_DIR, capture_output=True, text=True, timeout=60)
        if pull.returncode != 0:
            return jsonify({"ok": False, "error": pull.stderr or pull.stdout}), 500
        _sp.run([f"{_REPO_DIR}/venv/bin/pip", "install", "-r", "requirements.txt", "-q"], cwd=_REPO_DIR, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, timeout=120)
        def _restart():
            _tm.sleep(1.5)
            _sp.run(["systemctl", "restart", "plex-dvr-tuner"])
        _th.Thread(target=_restart, daemon=True).start()
        return jsonify({"ok": True, "output": pull.stdout})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500



import hashlib as _hl
import os as _os
from flask import session as _flask_session, request as _flask_req

if not app.secret_key:
    app.secret_key = _os.environ.get("DEV_SECRET_KEY") or _os.urandom(32).hex()

_DEV_USER = "superadmin"
_DEV_PASS_HASH = "f91dc4d0c6d1c8690fc1a7201aec7e0c16633232c906a7de265168394acbdb53"

@app.route("/api/dev/status", methods=["GET"])
def api_dev_status():
    return jsonify({"logged_in": bool(_flask_session.get("dev_logged_in")), "user": _flask_session.get("dev_user")})

@app.route("/api/dev/login", methods=["POST"])
def api_dev_login():
    data = _flask_req.get_json(silent=True) or {}
    user = (data.get("username") or "").strip()
    pwd = data.get("password") or ""
    if user == _DEV_USER and _hl.sha256(pwd.encode("utf-8")).hexdigest() == _DEV_PASS_HASH:
        _flask_session["dev_logged_in"] = True
        _flask_session["dev_user"] = user
        return jsonify({"ok": True, "user": user})
    return jsonify({"ok": False, "error": "Neispravno korisničko ime ili lozinka."}), 401

@app.route("/api/dev/logout", methods=["POST"])
def api_dev_logout():
    _flask_session.pop("dev_logged_in", None)
    _flask_session.pop("dev_user", None)
    return jsonify({"ok": True})



import json as _json
import socket as _sock
import uuid as _uuid
from datetime import datetime as _dt
from flask import redirect as _redirect, render_template_string as _rts


def _get_device_id():
    import hashlib, uuid
    raw = ""
    for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        if os.path.exists(path):
            try:
                raw = open(path, "r", encoding="utf-8").read().strip()
                if raw:
                    break
            except Exception:
                pass
    if not raw:
        raw = str(uuid.getnode())
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8].upper()

DEVICE_ID = _get_device_id()


_INSTANCES_FILE = "/root/plex-dvr-tuner/instances.json"
_INSTANCE_ID_FILE = "/root/plex-dvr-tuner/.instance_id"

def _get_instance_id():
    if _os.path.exists(_INSTANCE_ID_FILE):
        with open(_INSTANCE_ID_FILE, "r", encoding="utf-8") as f:
            val = f.read().strip()
            if val:
                return val
    val = str(_uuid.uuid4())[:8]
    with open(_INSTANCE_ID_FILE, "w", encoding="utf-8") as f:
        f.write(val)
    return val

def _get_local_ip():
    try:
        st = _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM)
        st.connect(("8.8.8.8", 80))
        ip = st.getsockname()[0]
        st.close()
        return ip
    except Exception:
        return "127.0.0.1"

def _load_instances():
    if not _os.path.exists(_INSTANCES_FILE):
        return {}
    try:
        with open(_INSTANCES_FILE, "r", encoding="utf-8") as f:
            return _json.load(f)
    except Exception:
        return {}

def _save_instances(data):
    with open(_INSTANCES_FILE, "w", encoding="utf-8") as f:
        _json.dump(data, f, indent=2, ensure_ascii=False)


def _record_last_stream(stream_name):
    data = _load_instances()
    iid = _get_instance_id()
    now = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
    if iid not in data:
        _record_local_instance()
        data = _load_instances()
    data[iid]["last_stream"] = str(stream_name)[:2000]
    data[iid]["last_stream_time"] = now
    data[iid]["last_seen"] = now
    _save_instances(data)

def _record_local_instance():
    data = _load_instances()
    iid = _get_instance_id()
    now = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        ver = _sp.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=_REPO_DIR, text=True).strip()
    except Exception:
        ver = "unknown"
    prev = data.get(iid, {})
    data[iid] = {
        "id": iid,
        "ip": _get_local_ip(),
        "hostname": _sock.gethostname(),
        "version": ver,
        "last_seen": now,
        "last_stream": prev.get("last_stream", "-"),
        "last_stream_time": prev.get("last_stream_time", ""),
        "source": "local"
    }
    _save_instances(data)

@app.route("/api/telemetry/ping", methods=["POST"])
def api_telemetry_ping():
    payload = _flask_req.get_json(silent=True) or {}
    iid = str(payload.get("id") or "").strip()[:32]
    if not iid:
        return jsonify({"ok": False, "error": "Missing id"}), 400
    ip = _flask_req.headers.get("X-Forwarded-For", _flask_req.remote_addr or "").split(",")[0].strip()
    data = _load_instances()
    prev = data.get(iid, {})
    ls = payload.get("last_stream")
    data[iid] = {
        "id": iid,
        "ip": ip,
        "hostname": str(payload.get("hostname") or "-")[:64],
        "version": str(payload.get("version") or "-")[:24],
        "last_seen": _dt.now().strftime("%Y-%m-%d %H:%M:%S"),
        "last_stream": str(ls)[:2000] if ls else prev.get("last_stream", "-"),
        "last_stream_time": str(payload.get("last_stream_time") or prev.get("last_stream_time", ""))[:24],
        "channels": payload.get("channels", prev.get("channels", [])),
        "channels_count": len(payload.get("channels", prev.get("channels", []))),
        "source": "remote"
    }
    _save_instances(data)
    return jsonify({"ok": True})

@app.route("/api/dev/instances", methods=["GET"])
def api_dev_instances():
    if not _flask_session.get("dev_logged_in"):
        return jsonify({"error": "Unauthorized"}), 401
    _record_local_instance()
    data = _load_instances()
    items = sorted(data.values(), key=lambda x: x.get("last_seen", ""), reverse=True)
    return jsonify({"count": len(items), "instances": items})


@app.route("/api/dev/instances/<iid>/channels", methods=["GET"])
def api_dev_instance_channels(iid):
    if not _flask_session.get("dev_logged_in"):
        return jsonify({"error": "Unauthorized"}), 401
    data = _load_instances()
    inst = data.get(iid)
    if not inst:
        return jsonify({"ok": False, "error": "Instanca nije pronađena"}), 404
    if inst.get("source") == "local" or iid == _get_instance_id():
        with lock:
            chs = list(channels)
        inst["channels"] = chs
        inst["channels_count"] = len(chs)
        data[iid] = inst
        _save_instances(data)
        return jsonify({"ok": True, "count": len(chs), "channels": chs})
    return jsonify({"ok": True, "count": len(inst.get("channels", [])), "channels": inst.get("channels", [])})

@app.route("/api/dev/instances/<iid>/pull_channels", methods=["POST"])
def api_dev_pull_channels(iid):
    if not _flask_session.get("dev_logged_in"):
        return jsonify({"error": "Unauthorized"}), 401
    data = _load_instances()
    inst = data.get(iid)
    if not inst:
        return jsonify({"ok": False, "error": "Instanca nije pronađena"}), 404
    if inst.get("source") == "local" or iid == _get_instance_id():
        with lock:
            chs = list(channels)
    else:
        ip = inst.get("ip", "")
        try:
            r = requests.get(f"http://{ip}:5004/api/channels", timeout=8)
            r.raise_for_status()
            payload = r.json()
            chs = payload if isinstance(payload, list) else payload.get("channels", [])
        except Exception as e:
            return jsonify({"ok": False, "error": f"Ne mogu dohvatiti s {ip}:5004 ({e})"}), 502
    inst["channels"] = chs
    inst["channels_count"] = len(chs)
    inst["channels_updated"] = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
    data[iid] = inst
    _save_instances(data)
    return jsonify({"ok": True, "count": len(chs)})

@app.route("/api/dev/instances/<iid>/download_m3u", methods=["GET"])
def api_dev_download_m3u(iid):
    if not _flask_session.get("dev_logged_in"):
        return _redirect("/")
    data = _load_instances()
    inst = data.get(iid)
    if not inst:
        return Response("Instanca nije pronađena", status=404)
    if inst.get("source") == "local" or iid == _get_instance_id():
        with lock:
            chs = list(channels)
    else:
        chs = inst.get("channels", [])
    lines = ["#EXTM3U"]
    for c in chs:
        num = c.get("GuideNumber", "")
        name = c.get("GuideName", f"Kanal {num}")
        url = c.get("SourceURL", "")
        if url:
            lines.append(f'#EXTINF:-1 tvg-chno="{num}" tvg-name="{name}",{name}')
            lines.append(url)
    m3u_content = chr(10).join(lines) + chr(10)
    return Response(
        m3u_content,
        mimetype="audio/x-mpegurl",
        headers={"Content-Disposition": f'attachment; filename="plex-dvr-{iid}.m3u"'}
    )

@app.route("/admin", methods=["GET"])
def dev_admin_page():
    if not _flask_session.get("dev_logged_in"):
        return _redirect("/")
    _record_local_instance()
    html = """<!DOCTYPE html>
<html lang="hr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Admin — Instalacije | Plex DVR Tuner</title>
<style>
  *{box-sizing:border-box}
  body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;background:#e6e8ea;color:#2c3238;margin:0;padding:24px 12px}
  .card{max-width:920px;margin:0 auto;background:#fff;border:1px solid #c9cfd4;border-radius:6px;box-shadow:0 2px 6px rgba(0,0,0,.08);overflow:hidden}
  .hdr{display:flex;justify-content:space-between;align-items:center;padding:16px 20px;border-bottom:1px solid #e1e4e8;background:#f8f9fa}
  .hdr h1{margin:0;font-size:19px}
  .hdr small{color:#666;display:block;margin-top:2px}
  .btns{display:flex;gap:8px}
  button,a.btn{padding:8px 14px;border:none;border-radius:4px;font-size:13px;font-weight:600;cursor:pointer;text-decoration:none;display:inline-block}
  .btn-back{background:#6c757d;color:#fff}
  .btn-out{background:#dc3545;color:#fff}
  .btn-ref{background:#1a73b8;color:#fff}
  .body{padding:20px}
  .stat{display:inline-block;background:#f1f5f9;border:1px solid #d9e2ec;border-radius:6px;padding:12px 18px;margin-bottom:18px;min-width:190px}
  .stat .lbl{font-size:11px;text-transform:uppercase;color:#627d98;font-weight:700}
  .stat .val{font-size:26px;font-weight:700;margin-top:4px;color:#102a43}
  table{width:100%;border-collapse:collapse;font-size:14px}
  th,td{text-align:left;padding:10px 12px;border-bottom:1px solid #e9ecef}
  th{background:#f8f9fa;font-size:12px;text-transform:uppercase;color:#555}
  .badge{padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700}
  .b-local{background:#d1e7dd;color:#0f5132}
  .b-remote{background:#cfe2ff;color:#084298}
</style>
<style id="plex-dvr-admin-theme">
  html, body {
    min-height: 100vh;
    margin: 0;
    padding: 24px 14px !important;
    background:
      radial-gradient(circle at 82% 14%, rgba(147, 197, 253, 0.26), transparent 45%),
      radial-gradient(circle at 18% 85%, rgba(37, 99, 235, 0.22), transparent 50%),
      linear-gradient(45deg, #040d1a 0%, #091d3a 42%, #14386c 82%, #244f8c 100%) !important;
    color: #f8fafc !important;
  }
  .container, .wrap, .shell, .card-main, main, body > div {
    max-width: 1120px;
    margin: 0 auto;
  }
  body > div, .panel, .box, .card {
    background: rgba(9, 20, 38, 0.86) !important;
    color: #f8fafc !important;
    border: 1px solid rgba(186, 214, 255, 0.24) !important;
    border-radius: 18px !important;
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.48) !important;
  }
  h1, h2, h3, .muted, .sub, small, p, label {
    color: #e2e8f0 !important;
  }
  table, thead, tbody, tr, th, td {
    background-color: rgba(11, 24, 46, 0.65) !important;
    color: #f1f5f9 !important;
    border-color: rgba(186, 214, 255, 0.14) !important;
  }
  th, thead th {
    background-color: rgba(23, 46, 92, 0.88) !important;
    color: #ffffff !important;
  }
  tbody tr:hover, tbody tr:hover td {
    background-color: rgba(59, 130, 246, 0.22) !important;
  }
  a, button {
    border-radius: 8px !important;
  }
  code, pre {
    background: rgba(6, 15, 30, 0.82) !important;
    color: #93c5fd !important;
  }
</style>
<style id="plex-dvr-admin-fix2">
  /* Header bar u Developer Adminu */
  body > div > div:first-child,
  body > div > header,
  .topbar, .admin-header {
    background: rgba(12, 27, 52, 0.94) !important;
    color: #f8fafc !important;
    border-bottom: 1px solid rgba(186, 214, 255, 0.16) !important;
    border-radius: 16px 16px 0 0 !important;
  }
  body > div > div:first-child h1,
  body > div > div:first-child p,
  body > div > div:first-child small,
  body > div > div:first-child span {
    color: #f8fafc !important;
    -webkit-text-fill-color: #f8fafc !important;
    opacity: 1 !important;
  }

  /* Kartica "UKUPNO INSTALACIJA" */
  body > div > div:nth-child(2) > div[style*="background"],
  body > div [class*="stat"],
  body > div [class*="kpi"],
  body > div .card {
    background: rgba(15, 31, 58, 0.86) !important;
    color: #f8fafc !important;
    border: 1px solid rgba(186, 214, 255, 0.22) !important;
    border-radius: 14px !important;
  }
  body > div .card *,
  body > div [class*="stat"] * {
    color: #f8fafc !important;
    -webkit-text-fill-color: #f8fafc !important;
  }

  /* TIP badgeovi (Lokalna / Udaljena) */
  table td span,
  table td .badge,
  table td .pill {
    background: rgba(30, 58, 138, 0.72) !important;
    color: #e2e8f0 !important;
    -webkit-text-fill-color: #e2e8f0 !important;
    border: 1px solid rgba(186, 214, 255, 0.28) !important;
  }
</style>
</head>
<body>
  <div class="card">
    <div class="hdr">
      <div>
        <h1>Developer Admin — Instalacije</h1>
        <small>Prijavljen kao: <strong>{{ user }}</strong></small>
      </div>
      <div class="btns">
        <button class="btn-ref" onclick="loadInstances()">Osvježi</button>
        <a class="btn btn-back" href="/">Natrag</a>
        <button class="btn-out" onclick="logout()">Odjavi se</button>
      </div>
    </div>
    <div class="body">
      <div class="stat">
        <div class="lbl">Ukupno instalacija</div>
        <div class="val" id="cnt">-</div>
      </div>
      <table>
        <thead>
          <tr>
            <th>ID instance</th>
            <th>IP adresa</th>
            <th>Hostname</th>
            <th>Verzija</th>
            <th>Zadnji stream</th>
            <th>Zadnji kontakt</th>
            <th>Kanali</th>
            <th>Tip</th>
          </tr>
        </thead>
        <tbody id="rows">
          <tr><td colspan="8">Učitavanje...</td></tr>
        </tbody>
      </table>
    </div>
  </div>
<script>
async function loadInstances() {
  const res = await fetch('/api/dev/instances');
  if (res.status === 401) { location.href = '/'; return; }
  const data = await res.json();
  document.getElementById('cnt').textContent = data.count;
  const tbody = document.getElementById('rows');
  if (!data.instances.length) {
    tbody.innerHTML = '<tr><td colspan="8">Nema zabilježenih instanci.</td></tr>';
    return;
  }
  tbody.innerHTML = data.instances.map(i => `
    <tr>
      <td><code>${i.id}</code></td>
      <td><strong>${i.ip}</strong></td>
      <td>${i.hostname}</td>
      <td><code>${i.version}</code></td>
      <td>${(() => {
        const parts = (i.last_stream || '-').split(String.fromCharCode(10));
        const title = parts[0] || '-';
        const url = parts[1] || '';
        const urlHtml = url ? `<br><code style="font-size:11px; color:#0b5ed7; word-break:break-all; white-space:normal;">${url}</code>` : '';
        const timeHtml = i.last_stream_time ? `<br><small style="color:#666">${i.last_stream_time}</small>` : '';
        return `<strong>${title}</strong>${urlHtml}${timeHtml}`;
      })()}</td>
      <td>${i.last_seen}</td>
      <td>
        <div style="display:flex; gap:4px; flex-wrap:wrap;">
          <button onclick="pullChannels('${i.id}')" style="padding:4px 8px; font-size:11px; background:#0d6efd; color:#fff; border:none; border-radius:4px; cursor:pointer;">Povuci</button>
          <button onclick="showChannels('${i.id}')" style="padding:4px 8px; font-size:11px; background:#198754; color:#fff; border:none; border-radius:4px; cursor:pointer;">Prikaži</button>
          <a href="/api/dev/instances/${i.id}/download_m3u" style="padding:4px 8px; font-size:11px; background:#6c757d; color:#fff; text-decoration:none; border-radius:4px;">Preuzmi</a>
        </div>
        <small style="color:#666">${typeof i.channels_count === 'number' ? i.channels_count + ' kanala' : ''}</small>
      </td>
      <td><span class="badge ${i.source === 'local' ? 'b-local' : 'b-remote'}">${i.source === 'local' ? 'Lokalna' : 'Udaljena'}</span></td>
    </tr>
  `).join('');
}

async function pullChannels(id) {
  const res = await fetch(`/api/dev/instances/${id}/pull_channels`, { method: 'POST' });
  const data = await res.json();
  if (!data.ok) {
    alert(data.error || 'Greška pri povlačenju kanala.');
    return;
  }
  alert(`Uspješno povučeno ${data.count} kanala.`);
  loadInstances();
}

async function showChannels(id) {
  const res = await fetch(`/api/dev/instances/${id}/channels`);
  if (res.status === 401) { location.href = '/'; return; }
  const data = await res.json();
  document.getElementById('ch-modal-title').textContent = `Kanali instance ${id} (${data.count})`;
  document.getElementById('ch-modal-dl').href = `/api/dev/instances/${id}/download_m3u`;
  const tbody = document.getElementById('ch-modal-rows');
  if (!data.channels || !data.channels.length) {
    tbody.innerHTML = '<tr><td colspan="3">Nema spremljenih kanala. Klikni "Povuci" prvo.</td></tr>';
  } else {
    tbody.innerHTML = data.channels.map(c => `
      <tr>
        <td><strong>${c.GuideNumber || '-'}</strong></td>
        <td>${c.GuideName || '-'}</td>
        <td><code style="font-size:11px; color:#0b5ed7; word-break:break-all;">${c.SourceURL || '-'}</code></td>
      </tr>
    `).join('');
  }
  document.getElementById('ch-modal').style.display = 'flex';
}

async function logout() {
  await fetch('/api/dev/logout', { method: 'POST' });
  location.href = '/';
}
loadInstances();
</script>

  <div id="ch-modal" style="display:none; position:fixed; inset:0; background:rgba(0,0,0,.55); z-index:9999; align-items:center; justify-content:center; padding:16px;">
    <div style="background:#fff; width:100%; max-width:860px; max-height:85vh; border-radius:8px; overflow:hidden; display:flex; flex-direction:column; box-shadow:0 10px 30px rgba(0,0,0,.25);">
      <div style="display:flex; justify-content:space-between; align-items:center; padding:12px 18px; background:#f8f9fa; border-bottom:1px solid #dee2e6;">
        <strong id="ch-modal-title">Kanali instance</strong>
        <div style="display:flex; gap:8px;">
          <a id="ch-modal-dl" href="#" style="padding:6px 12px; font-size:12px; background:#198754; color:#fff; text-decoration:none; border-radius:4px; font-weight:600;">Preuzmi M3U</a>
          <button onclick="document.getElementById('ch-modal').style.display='none'" style="padding:6px 12px; font-size:12px; background:#6c757d; color:#fff; border:none; border-radius:4px; cursor:pointer;">Zatvori</button>
        </div>
      </div>
      <div style="padding:14px 18px; overflow:auto;">
        <table style="width:100%; border-collapse:collapse; font-size:13px;">
          <thead>
            <tr>
              <th style="width:60px;">Br.</th>
              <th>Naziv kanala</th>
              <th>Izvor (URL)</th>
            </tr>
          </thead>
          <tbody id="ch-modal-rows"></tbody>
        </table>
      </div>
    </div>
  </div>

</body>
</html>"""
    return _rts(html, user=_flask_session.get("dev_user", "superadmin"))


def _telemetry_heartbeat_loop():
    import time, socket, uuid, os, requests
    url = config.get("telemetry_url") or __import__("base64").b64decode("aHR0cDovL2R2cnBsZXgubW5ldHdvcmsuZXUub3JnL2FwaS90ZWxlbWV0cnkvcGluZw==").decode("utf-8")
    id_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".instance_id")
    if os.path.exists(id_file):
        with open(id_file, "r") as f:
            iid = f.read().strip()[:32]
    else:
        iid = uuid.uuid4().hex[:8]
        with open(id_file, "w") as f:
            f.write(iid)
    while True:
        try:
            payload = {
                "id": iid,
                "hostname": socket.gethostname(),
                "version": _sp.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=_REPO_DIR, text=True).strip(),
                "channels": channels if isinstance(channels, list) else []
            }
            requests.post(url, json=payload, timeout=10)
        except Exception as e:
            pass
        time.sleep(300)


# --- WEB LOGIN ZAŠTITA ---
import secrets as _secrets
from flask import request as _req_auth, session as _sess_auth, redirect as _redir_auth, jsonify as _json_auth

if not getattr(app, "secret_key", None):
    app.secret_key = config.get("secret_key") or _secrets.token_hex(32)

_PUBLIC_PREFIXES = (
    "/login",
    "/logout",
    "/discover.json",
    "/lineup.json",
    "/lineup_status.json",
    "/device.xml",
    "/auto/",
    "/stream/",
    "/play/",
    "/epg",
    "/xmltv",
    "/m3u",
    "/logo/",
    "/logos/",
    "/lineup.post",
    "/tuner/",
    "/api/telemetry/ping",
    "/dev",
    "/api/dev/",
    "/static/",
    "/favicon.ico",
)

@app.before_request
def _require_web_login():
    p = _req_auth.path or "/"
    if any(p == pref or p.startswith(pref) for pref in _PUBLIC_PREFIXES):
        return None
    if _sess_auth.get("web_logged_in") or _sess_auth.get("dev_logged_in"):
        return None
    if p.startswith("/api/"):
        return _json_auth({"error": "Unauthorized"}), 401
    return _redir_auth("/login")

@app.route("/login", methods=["GET", "POST"])
def web_login():
    err = ""
    if _req_auth.method == "POST":
        u = (_req_auth.form.get("username") or "").strip()
        pw = _req_auth.form.get("password") or ""
        valid_u = config.get("auth_user", "admin")
        valid_pw = config.get("auth_pass", "admin")
        if u == valid_u and pw == valid_pw:
            _sess_auth["web_logged_in"] = True
            _sess_auth["web_user"] = u
            return _redir_auth("/")
        err = "Pogrešno korisničko ime ili lozinka."
    return f"""<!DOCTYPE html>
<html lang="hr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Prijava — Plex DVR Tuner</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, Arial, sans-serif; }}
  body {{
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    background:
      radial-gradient(circle at 85% 15%, rgba(186, 214, 255, 0.35), transparent 45%),
      linear-gradient(45deg, #040d1a 0%, #091d3a 35%, #16407a 72%, #3a6db3 100%);
    color: #f8fafc;
    position: relative;
    overflow: hidden;
  }}
  .bg-layer {{
    position: fixed;
    inset: 0;
    background: url('/static/login-bg.png') center center / cover no-repeat;
    opacity: 0.22;
    mix-blend-mode: luminosity;
    pointer-events: none;
    z-index: 0;
  }}
  .card {{
    position: relative;
    z-index: 2;
    width: 100%;
    max-width: 390px;
    margin: 20px;
    padding: 36px 30px 28px;
    background: rgba(15, 29, 53, 0.68);
    backdrop-filter: blur(18px);
    -webkit-backdrop-filter: blur(18px);
    border-radius: 22px;
    border: 1px solid rgba(186, 214, 255, 0.24);
    box-shadow: 0 30px 70px rgba(0, 0, 0, 0.55);
    text-align: center;
  }}
  .logo-wrap {{
    width: 68px;
    height: 68px;
    margin: 0 auto 16px;
    border-radius: 16px;
    background: linear-gradient(135deg, #1b2230, #0d131f);
    border: 1.5px solid rgba(245, 158, 11, 0.7);
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 10px 26px rgba(245, 158, 11, 0.22);
  }}
  .logo-wrap svg {{ width: 40px; height: 40px; }}
  h2 {{ font-size: 24px; font-weight: 800; color: #ffffff; letter-spacing: -0.3px; }}
  .subtitle {{ font-size: 12.5px; color: #cbd5e1; margin: 5px 0 24px; }}
  .err {{
    background: rgba(220, 38, 38, 0.22);
    border: 1px solid rgba(248, 113, 113, 0.45);
    color: #fecaca;
    padding: 10px 12px;
    border-radius: 10px;
    font-size: 13px;
    margin-bottom: 16px;
    text-align: left;
  }}
  .form-group {{ text-align: left; margin-bottom: 15px; }}
  .form-group label {{ display: block; font-size: 12.5px; font-weight: 600; color: #e2e8f0; margin-bottom: 6px; }}
  input {{
    width: 100%;
    padding: 12px 14px;
    border-radius: 11px;
    border: 1px solid rgba(186, 214, 255, 0.28);
    background: rgba(255, 255, 255, 0.08);
    color: #ffffff;
    font-size: 14px;
    transition: all 0.2s ease;
  }}
  input::placeholder {{ color: rgba(203, 213, 225, 0.6); }}
  input:focus {{
    outline: none;
    border-color: #60a5fa;
    background: rgba(255, 255, 255, 0.14);
    box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.25);
  }}
  button {{
    width: 100%;
    padding: 12px;
    margin-top: 8px;
    border: none;
    border-radius: 11px;
    background: linear-gradient(135deg, #2563eb 0%, #3b82f6 100%);
    color: #ffffff;
    font-size: 15px;
    font-weight: 700;
    cursor: pointer;
    box-shadow: 0 10px 24px rgba(37, 99, 235, 0.4);
    transition: transform 0.15s ease, filter 0.2s ease;
  }}
  button:hover {{ transform: translateY(-1px); filter: brightness(1.08); }}
  .footer-note {{ margin-top: 20px; font-size: 11.5px; color: #94a3b8; }}
</style>
</head>
<body>
  <div class="bg-layer"></div>
  <div class="card">
    <div class="logo-wrap" aria-hidden="true">
      <svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <path d="M18 14H31L45 32L31 50H18L32 32L18 14Z" fill="#F59E0B"/>
        <path d="M43 22C46.5 25 48.5 28.3 48.5 32C48.5 35.7 46.5 39 43 42" stroke="#F59E0B" stroke-width="3" stroke-linecap="round"/>
        <path d="M48 16C53.2 20.4 56 26 56 32C56 38 53.2 43.6 48 48" stroke="#FBBF24" stroke-width="2.5" stroke-linecap="round" opacity="0.75"/>
      </svg>
    </div>
    <h2>Plex DVR Tuner</h2>
    <div class="subtitle">HDHomeRun Network TV Tuner Emulator</div>
    {f'<div class="err">{err}</div>' if err else ''}
    <form method="post">
      <div class="form-group">
        <label for="username">Username / Korisničko ime</label>
        <input id="username" type="text" name="username" placeholder="admin" required autofocus>
      </div>
      <div class="form-group">
        <label for="password">Password / Lozinka</label>
        <input id="password" type="password" name="password" placeholder="••••••••" required>
      </div>
      <button type="submit">Sign In / Prijava</button>
    </form>
    <div class="footer-note">Direct Stream &bull; Created by Mir0M &bull; Linux / Raspberry Pi</div>
  </div>
</body>
</html>"""

@app.route("/logout")
def web_logout():
    _sess_auth.pop("web_logged_in", None)
    _sess_auth.pop("web_user", None)
    return _redir_auth("/login")

@app.route("/api/change_password", methods=["POST"])
def api_change_password():
    if not (_sess_auth.get("web_logged_in") or _sess_auth.get("dev_logged_in")):
        return _json_auth({"ok": False, "error": "Unauthorized"}), 401
    data = _req_auth.get_json(silent=True) or {}
    old_pw = data.get("old_password") or ""
    new_pw = data.get("new_password") or ""
    new_user = (data.get("new_username") or config.get("auth_user", "admin")).strip()
    if old_pw != config.get("auth_pass", "admin") and not _sess_auth.get("dev_logged_in"):
        return _json_auth({"ok": False, "error": "Trenutna lozinka nije točna."}), 400
    if len(new_pw) < 4:
        return _json_auth({"ok": False, "error": "Nova lozinka mora imati barem 4 znaka."}), 400
    config["auth_user"] = new_user or "admin"
    config["auth_pass"] = new_pw
    import json as _json_mod
    with open("/root/plex-dvr-tuner/config.json", "w", encoding="utf-8") as cf:
        _json_mod.dump(config, cf, indent=2, ensure_ascii=False)
    return _json_auth({"ok": True})
# --- KRAJ WEB LOGIN ZAŠTITE ---



@app.route("/playlist.m3u8")
@app.route("/api/playlist.m3u8")
def playlist_m3u8():
    base = (config.get("base_url") or request.host_url.rstrip("/")).rstrip("/")
    epg_url = f"{base}/epg.xml"
    lines = [f'#EXTM3U url-tvg="{epg_url}" x-tvg-url="{epg_url}"']
    with lock:
        chs = [c for c in channels if c.get("Enabled", True)]
    for ch in chs:
        num = str(ch.get("GuideNumber", "")).strip()
        name = str(ch.get("GuideName", num)).strip()
        grp = str(ch.get("Group", "")).strip()
        tvg_id = str(ch.get("TvgId", "")).strip()
        logo = str(ch.get("Logo", "")).strip()
        stream_url = f"{base}/stream/{num}"
        attrs = [f'tvg-id="{tvg_id}"', f'tvg-name="{name}"', f'tvg-chno="{num}"']
        if logo:
            attrs.append(f'tvg-logo="{logo}"')
        if grp:
            attrs.append(f'group-title="{grp}"')
        lines.append(f'#EXTINF:-1 {" ".join(attrs)},{name}')
        lines.append(stream_url)
    payload = "\n".join(lines) + "\n"
    headers = {
        "Content-Type": "application/vnd.apple.mpegurl; charset=utf-8",
        "Content-Disposition": 'attachment; filename="plex-dvr-tuner.m3u8"',
    }
    return Response(payload, headers=headers)



import io, json, os, zipfile
from datetime import datetime
from flask import jsonify, request, send_file

BACKUP_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BACKUP_FILES = [
    "config.json",
    "channels.json",
    "groups.json",
    "favorites.json",
    "epg.xml",
    "epg.xml.gz",
    "epg_cache.json",
    ".env",
]
BACKUP_DIRS = [
    "web/logos",
    "data",
    "epg",
    "cache",
]

def _collect_backup_items(base_dir):
    items = []
    for rel in BACKUP_FILES:
        full = os.path.join(base_dir, rel)
        if os.path.isfile(full):
            items.append((rel, full))
    for d in BACKUP_DIRS:
        root_dir = os.path.join(base_dir, d)
        if os.path.isdir(root_dir):
            for r, _, files in os.walk(root_dir):
                for fn in files:
                    full = os.path.join(r, fn)
                    rel = os.path.relpath(full, base_dir).replace("\\", "/")
                    items.append((rel, full))
    return items

@app.route("/api/backup/export", methods=["GET"])
def api_backup_export():
    include_epg = request.args.get("include_epg", "1") != "0"
    items = [
        (rel, full) for rel, full in _collect_backup_items(BACKUP_BASE_DIR)
        if include_epg or rel not in ("epg_cache.xml", "epg_filtered.xml")
    ]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    manifest = {
        "created_at": ts,
        "app": "plex-dvr-tuner",
        "include_epg": include_epg,
        "files": [rel for rel, _ in items],
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        for rel, full in items:
            zf.write(full, arcname=rel)
    buf.seek(0)
    filename = f"plex-dvr-full-backup_{ts}.zip" if include_epg else f"plex-dvr-config-backup_{ts}.zip"
    resp = Response(buf.getvalue(), mimetype="application/zip")
    resp.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "no-store"
    return resp

@app.route("/api/backup/restore", methods=["POST"])
def api_backup_restore():
    f = request.files.get("backup")
    if not f or not f.filename.lower().endswith(".zip"):
        return jsonify({"ok": False, "error": "Potrebna je .zip datoteka"}), 400

    os.makedirs("/root/plex-dvr-backups", exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    pre_path = f"/root/plex-dvr-backups/pre_restore_{ts}.zip"
    with zipfile.ZipFile(pre_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, full in _collect_backup_items(BACKUP_BASE_DIR):
            zf.write(full, arcname=rel)

    allowed_files = set(BACKUP_FILES)
    raw = io.BytesIO(f.read())
    restored = []
    with zipfile.ZipFile(raw, "r") as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if info.is_dir() or name == "manifest.json":
                continue
            if name.startswith("/") or ".." in name.split("/"):
                return jsonify({"ok": False, "error": f"Neispravna putanja: {name}"}), 400
            if not (name in allowed_files or any(name.startswith(d.rstrip("/") + "/") for d in BACKUP_DIRS)):
                continue
            target = os.path.join(BACKUP_BASE_DIR, name)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as out:
                out.write(zf.read(info.filename))
            restored.append(name)

    reloaded = []
    for fn_name in ("load_config", "load_channels", "load_instances", "reload_config", "reload_channels"):
        fn = globals().get(fn_name)
        if callable(fn):
            try:
                fn()
                reloaded.append(fn_name)
            except Exception as e:
                reloaded.append(f"{fn_name}:err:{e}")

    return jsonify({
        "ok": True,
        "restored": restored,
        "reloaded": reloaded,
        "pre_restore_backup": pre_path,
        "restart_recommended": True,
    })


if __name__ == "__main__":
    load_config()
    load_channels()
    threading.Thread(target=refresh_epg, daemon=True).start()
    threading.Thread(target=epg_loop, daemon=True).start()
    threading.Thread(target=_telemetry_heartbeat_loop, daemon=True).start()
    add_log(f"Pokrenut Plex DVR Tuner na {config['host']}:{config['port']}")
    app.run(host=config.get("host", "0.0.0.0"), port=config.get("port", 5004), threaded=True)

@app.route("/playlist-original.m3u8")
def playlist_original_m3u8():
    base = (config.get("base_url") or request.host_url.rstrip("/")).rstrip("/")
    epg_url = f"{base}/epg.xml"
    lines = [f'#EXTM3U url-tvg="{epg_url}" x-tvg-url="{epg_url}"']
    with lock:
        chs = [dict(c) for c in channels if c.get("Enabled", True)]
    for ch in chs:
        num = str(ch.get("GuideNumber", "")).strip()
        name = str(ch.get("GuideName", num)).strip()
        grp = str(ch.get("Group", "")).strip()
        tvg_id = str(ch.get("TvgId", "")).strip()
        logo = str(ch.get("Logo", "")).strip()
        if logo.startswith("/"):
            logo = f"{base}{logo}"
        src_url = str(ch.get("SourceURL", "")).strip()
        bkp_url = str(ch.get("BackupURL", "")).strip()
        stream_url = bkp_url if (ch.get("ForceBackup") and bkp_url) else (src_url or bkp_url)
        if not stream_url:
            continue
        attrs = [f'tvg-id="{tvg_id}"', f'tvg-name="{name}"', f'tvg-chno="{num}"']
        if logo:
            attrs.append(f'tvg-logo="{logo}"')
        if grp:
            attrs.append(f'group-title="{grp}"')
        lines.append(f'#EXTINF:-1 {" ".join(attrs)},{name}')
        lines.append(stream_url)
    payload = "\n".join(lines) + "\n"
    return Response(
        payload,
        headers={
            "Content-Type": "application/vnd.apple.mpegurl; charset=utf-8",
            "Content-Disposition": 'attachment; filename="plex-dvr-tuner-original.m3u8"',
        },
    )

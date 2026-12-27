

<img width="2048" height="2048" alt="Gemini_Generated_Image_3dcff10be0edaaf1" src="https://github.com/user-attachments/assets/0d2cf59f-2ea4-40e7-ab70-deb8bdcf4a58" />
<img width="1439" height="654" alt="Slika zaslona 2026-12-26 u 14 58 35" src="https://github.com/user-attachments/assets/11bafa3b-c2d2-4098-bd5f-2b2016dcb483" />
# Plex DVR Tuner

🇭🇷 Hrvatski
Lagani Python/Flask emulator HDHomeRun mrežnog tunera namijenjen za Plex Live TV & DVR (kao i Jellyfin, Emby i VLC). Pretvara IPTV kanale u standardni mrežni tuner, filtrira velike XMLTV EPG datoteke, čisti pokvarene i duple logotipe kanala te nudi web sučelje za upravljanje kanalima.
http://IP-ADRESA-PANELA:5004
login: admin/admin

🇬🇧 English
Lightweight Python/Flask emulator of an HDHomeRun network tuner designed for Plex Live TV & DVR (as well as Jellyfin, Emby, and VLC). It converts IPTV channels into a standard network tuner, filters large XMLTV EPG files, cleans up broken and duplicate channel logos, and provides a web interface for channel management.
http://PANEL-IP-ADDRESS:5004
login: admin/admin
## Značajke / Features

🇭🇷 Hrvatski
Plex DVR Tuner je lagana samoostana web aplikacija (napisana u Pythonu/Flasku) koja emulira mrežni TV tuner HDHomeRun (model HDHR5-4DT) i omogućuje izravno povezivanje IPTV/M3U izvora s Plex Live TV & DVR sustavom putem Direct Streama (bez transkodinga).
Što program radi
Emulacija tunera za Plex: Generira standardne adrese potrebne za Plex (adresa tunera, Lineup JSON i XMLTV EPG) i upravlja aktivnim prijenosima s prikazom zauzetih tunera, izvora, klijenta i vremena pokretanja.
Upravljanje kanalima: Podržava uvoz kanala iz M3U lista (URL ili lokalna datoteka), ručno dodavanje/uređivanje/brisanje, grupiranje kanala, pretraživanje baze logotipa (s filterima za HR i RS) te podršku za primarni i rezervni (backup) stream URL.
EPG (TV vodič): Povezuje do tri različita XMLTV EPG izvora, nudi mapiranje TVG ID oznaka s automatskim prijedlozima i automatsko periodično osvježavanje (kao i ručno jednim klikom na Osvježi EPG).
Dvojezično web sučelje (HR/EN): U zaglavlju ima prekidač sa zastavicama koji cijelo sučelje (uključujući tabove Status, Kanali, Postavke i EPG, Dnevnik, Plex DVR i Info) prebacuje između hrvatskog i engleskog jezika te pamti izbor u pregledniku.

🇬🇧 English
Plex DVR Tuner is a lightweight self-hosted web application (written in Python/Flask) that emulates an HDHomeRun (model HDHR5-4DT) network TV tuner and lets you connect IPTV/M3U sources directly to Plex Live TV & DVR via Direct Stream (no transcoding).
What the program does
Plex Tuner Emulation: Generates the standard endpoints required by Plex (tuner address, Lineup JSON, and XMLTV EPG) and manages active streams by displaying busy tuners, sources, clients, and start times.
Channel Management: Supports importing channels from M3U playlists (URL or local file), manual add/edit/delete, channel grouping, searching the logo database (with HR and RS filters), and primary and backup stream URL support.
EPG (TV Guide): Connects up to three different XMLTV EPG sources, provides TVG ID mapping with autocomplete suggestions, and handles scheduled automatic refreshes (as well as one-click manual refresh via Refresh EPG).
Bilingual Web Interface (HR/EN): Features a header toggle with flags that switches the entire interface (including the Status, Channels, Settings & EPG, Log, Plex DVR, and Info tabs) between Croatian and English and remembers the selection in the browser.

## Instalacija korak po korak

### 1. Priprema sustava (Ubuntu 22.04 / 24.04), Kloniranje repozitorija, Virtualno okruženje i paketi, Početna konfiguracija kanala
```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip git curl
cd /root && git clone https://github.com/miropu/plex-dvr-tuner.git && cd plex-dvr-tuner
python3 -m venv venv && source venv/bin/activate && pip install --upgrade pip && pip install -r requirements.txt
cp channels.example.json channels.json

SERVER_IP=$(hostname -I | awk '{print $1}')
cat << EOF > config.json
{
  "friendly_name": "Plex DVR Tuner",
  "tuner_count": 100,
  "base_url": "http://${SERVER_IP}:5004",
  "host": "0.0.0.0",
  "port": 5004
}
EOF
```
    



### 2. Automatsko pokretanje (systemd servis)


```bash
cat << 'EOF' > /etc/systemd/system/plex-dvr-tuner.service
[Unit]
Description=Plex DVR Tuner (HDHomeRun Emulator)
After=network.target

[Service]
Type=simple
WorkingDirectory=/root/plex-dvr-tuner
ExecStart=/root/plex-dvr-tuner/venv/bin/python /root/plex-dvr-tuner/app.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now plex-dvr-tuner
systemctl status plex-dvr-tuner --no-pager

SERVER_IP=$(hostname -I | awk '{print $1}')
echo ""
echo "======================================"
echo "  Plex DVR Tuner je uspjesno pokrenut!"
echo "  Web sucelje : http://${SERVER_IP}:5004"
echo "  Plex/DVR URL: http://${SERVER_IP}:5004/discover.json"
echo "======================================"
```
### 3. Firewall (ako koristiš UFW)

    sudo ufw allow 5004/tcp && sudo ufw allow 65001/udp && sudo ufw reload

### 4. Brza provjera

- Status servisa: `systemctl is-active plex-dvr-tuner`
- UDP port 65001: `ss -lunp | grep 65001`
- JSON i XML rute: `curl -s [http://127.0.0.1:5004/discover.json](http://127.0.0.1:5004/discover.json)` i `curl -s [http://127.0.0.1:5004/lineup.xml](http://127.0.0.1:5004/lineup.xml)`

### 5. Povezivanje s Plexom


1. Otvori **Settings → Live TV & DVR → Set Up Plex DVR** (`http://<IP_SERVERA>:5004`).
2. Za EPG unesi: `http://<IP_SERVERA>:5004/epg.xml`.
3. Upari kanale s `TVG ID`-jevima, spremi i pokreni **Refresh Guide**.

## Održavanje

- **Logovi uživo:** `journalctl -u plex-dvr-tuner -f`
- **Restart:** `sudo systemctl restart plex-dvr-tuner`
- **Ažuriranje:** `cd /root/plex-dvr-tuner && git pull origin main && sudo systemctl restart plex-dvr-tuner`

## Napomene / Notes

🇭🇷 Hrvatski
Službena HDHomeRun aplikacija: Prepoznaje uređaj putem UDP discoveryja, ali reprodukcija ne radi jer traži SiliconDust cloud DeviceAuth i njihov vlasnički TCP protokol. Koristi Plex, Jellyfin, Emby ili VLC.
Privatnost: channels.json, channels.m3u, config.json, epg_cache.xml, epg_filtered.xml i venv/ su isključeni putem .gitignore.

🇬🇧 English
Official HDHomeRun app: Detects the device via UDP discovery, but playback does not work because it requires SiliconDust cloud DeviceAuth and their proprietary TCP protocol. Use Plex, Jellyfin, Emby, or VLC.
Privacy: channels.json, channels.m3u, config.json, epg_cache.xml, epg_filtered.xml, and venv/ are excluded via .gitignore.

## Autorska prava i uvjeti korištenja / Copyright and Terms of Use

🇭🇷 Hrvatski
© 2026 Miro. Sva prava pridržana.
Ovaj softver i prateća dokumentacija zaštićeni su autorskim pravima. Njegovo korištenje podliježe sljedećim uvjetima:
Isključivo nekomercijalna upotreba: Projekt je namijenjen isključivo za osobnu, edukativnu i nekomercijalnu upotrebu. Komercijalno korištenje, prodaja, iznajmljivanje ili ugrađivanje ovog softvera u plaćene usluge bez izričitog pisanog odobrenja autora je zabranjeno.
Zabrana neovlaštene distribucije streamova: Ovaj alat je isključivo mrežni emulator (poslužitelj sučelja) i ne sadrži niti isporučuje bilo kakav medijski sadržaj, IPTV liste ili streamove. Strogo je zabranjeno korištenje ovog softvera za neovlašteno distribuiranje, reemitiranje, dijeljenje ili javno prikazivanje zaštićenih online streamova i sadržaja trećih strana.
Odgovornost korisnika: Korisnik je isključivo odgovoran za zakonitost izvora koje povezuje sa sustavom te za poštivanje autorskih prava i važećih propisa u svojoj nadležnosti. Autor ne snosi nikakvu odgovornost za eventualnu zloupotrebu softvera.
Bez jamstva: Softver se ustupa u stanju „kakav jest” (as is), bez ikakvih izričitih ili prešutnih jamstava.

🇬🇧 English
© 2026 Miro. All rights reserved.
This software and accompanying documentation are protected by copyright. Its use is subject to the following terms:
Strictly non-commercial use: This project is intended strictly for personal, educational, and non-commercial use. Commercial use, sale, rental, or integration of this software into paid services without the author's express written permission is prohibited.
Prohibition of unauthorized stream distribution: This tool is strictly a network emulator (interface server) and does not contain or provide any media content, IPTV lists, or streams. The use of this software for unauthorized distribution, retransmission, sharing, or public display of protected online streams and third-party content is strictly prohibited.
User responsibility: The user is solely responsible for the legality of the sources connected to the system and for complying with copyright laws and applicable regulations in their jurisdiction. The author assumes no liability for any misuse of the software.
No warranty: The software is provided "as is", without warranty of any kind, express or implied.

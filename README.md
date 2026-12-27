

<img width="2048" height="2048" alt="Gemini_Generated_Image_3dcff10be0edaaf1" src="https://github.com/user-attachments/assets/0d2cf59f-2ea4-40e7-ab70-deb8bdcf4a58" />
<img width="1439" height="654" alt="Slika zaslona 2026-12-26 u 14 58 35" src="https://github.com/user-attachments/assets/11bafa3b-c2d2-4098-bd5f-2b2016dcb483" />
# Plex DVR Tuner

Lagani Python/Flask emulator HDHomeRun mrežnog tunera namijenjen za **Plex Live TV & DVR** (kao i Jellyfin, Emby i VLC). Pretvara IPTV kanale u standardni mrežni tuner, filtrira velike XMLTV EPG datoteke, čisti pokvarene i duple logotipe kanala te nudi web sučelje za upravljanje kanalima.

http://IP-ADRESA-PANELA:5004

## Značajke

- **HDHomeRun emulacija:** Rute `/discover.json`, `/lineup.json`, `/lineup_status.json`, `/lineup.xml` i `/device.xml` s uključenim CORS zaglavljima.
- **Automatsko pronalaženje na mreži:** Ugrađeni UDP discovery server na portu `65001` omogućuje Plexu da sam prepozna tuner na lokalnoj mreži.
- **Optimizirano filtriranje EPG-a:** Pretvara veliki izvorni `epg_cache.xml` u lagani `epg_filtered.xml` na ruti `/epg.xml`.
- **Popravak logotipa (`<icon>`):** Uklanja duple `<icon>` oznake, ispravlja pokvarene A1.hr URL-ove (`[https://www.a1.hr/rasporedhttps://](https://www.a1.hr/rasporedhttps://)...`) i ubacuje vlastite logotipe definirane u `channels.json`.
- **Web sučelje:** Dodavanje, uređivanje, uključivanje/isključivanje kanala, unos custom logotipa i pretraživi padajući izbornik (`<datalist>`) za odabir `TVG ID`-a iz EPG-a.

## Instalacija korak po korak

### 1. Priprema sustava (Ubuntu 22.04 / 24.04), Kloniranje repozitorija, Virtualno okruženje i paketi, Početna konfiguracija kanala
```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip git curl
cd /root && git clone [https://github.com/miropu/plex-dvr-tuner.git](https://github.com/miropu/plex-dvr-tuner.git) && cd plex-dvr-tuner
python3 -m venv venv && source venv/bin/activate && pip install --upgrade pip && pip install -r requirements.txt
cp channels.example.json channels.json
cat << 'EOF' > config.json
{
  "friendly_name": "Plex DVR Tuner",
  "tuner_count": 100
}
EOF
```
    

### 2. Prvo ručno pokretanje i provjera

    source venv/bin/activate && python app.py

Otvori `http://<IP_SERVERA>:5004` u pregledniku, pa zaustavi s `Ctrl + C`.

### 3. Automatsko pokretanje (systemd servis)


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
### 4. Firewall (ako koristiš UFW)

    sudo ufw allow 5004/tcp && sudo ufw allow 65001/udp && sudo ufw reload

### 5. Brza provjera

- Status servisa: `systemctl is-active plex-dvr-tuner`
- UDP port 65001: `ss -lunp | grep 65001`
- JSON i XML rute: `curl -s [http://127.0.0.1:5004/discover.json](http://127.0.0.1:5004/discover.json)` i `curl -s [http://127.0.0.1:5004/lineup.xml](http://127.0.0.1:5004/lineup.xml)`

### 6. Povezivanje s Plexom

1. Otvori **Settings → Live TV & DVR → Set Up Plex DVR** (`http://<IP_SERVERA>:5004`).
2. Za EPG unesi: `http://<IP_SERVERA>:5004/epg.xml`.
3. Upari kanale s `TVG ID`-jevima, spremi i pokreni **Refresh Guide**.

## Održavanje

- **Logovi uživo:** `journalctl -u plex-dvr-tuner -f`
- **Restart:** `sudo systemctl restart plex-dvr-tuner`
- **Ažuriranje:** `cd /root/plex-dvr-tuner && git pull origin main && sudo systemctl restart plex-dvr-tuner`

## Napomene

- **Službena HDHomeRun aplikacija:** Prepoznaje uređaj putem UDP discoveryja, ali reprodukcija ne radi jer traži SiliconDust cloud `DeviceAuth` i njihov vlasnički TCP protokol. Koristi **Plex**, **Jellyfin**, **Emby** ili **VLC**.
- **Privatnost:** `channels.json`, `channels.m3u`, `config.json`, `epg_cache.xml`, `epg_filtered.xml` i `venv/` su isključeni putem `.gitignore`.

## Autorska prava i uvjeti korištenja

© 2026 **Miro**. Sva prava pridržana.

Ovaj softver i prateća dokumentacija zaštićeni su autorskim pravima. Njegovo korištenje podliježe sljedećim uvjetima:

- **Isključivo nekomercijalna upotreba:** Projekt je namijenjen isključivo za osobnu, edukativnu i nekomercijalnu upotrebu. Komercijalno korištenje, prodaja, iznajmljivanje ili ugrađivanje ovog softvera u plaćene usluge bez izričitog pisanog odobrenja autora je zabranjeno.
- **Zabrana neovlaštene distribucije streamova:** Ovaj alat je isključivo mrežni emulator (poslužitelj sučelja) i **ne sadrži niti isporučuje** bilo kakav medijski sadržaj, IPTV liste ili streamove. Strogo je zabranjeno korištenje ovog softvera za neovlašteno distribuiranje, reemitiranje, dijeljenje ili javno prikazivanje zaštićenih online streamova i sadržaja trećih strana.
- **Odgovornost korisnika:** Korisnik je isključivo odgovoran za zakonitost izvora koje povezuje sa sustavom te za poštivanje autorskih prava i važećih propisa u svojoj nadležnosti. Autor ne snosi nikakvu odgovornost za eventualnu zloupotrebu softvera.
- **Bez jamstva:** Softver se ustupa u stanju „kakav jest” (*as is*), bez ikakvih izričitih ili prešutnih jamstava.

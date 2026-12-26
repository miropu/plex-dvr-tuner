# Plex DVR Tuner

Lagani Python/Flask emulator HDHomeRun mrežnog tunera namijenjen za **Plex Live TV & DVR** (kao i Jellyfin, Emby i VLC). Pretvara IPTV kanale u standardni mrežni tuner, filtrira velike XMLTV EPG datoteke, čisti pokvarene i duple logotipe kanala te nudi web sučelje za upravljanje kanalima.

## Značajke

- **HDHomeRun emulacija:** Dostupne rute `/discover.json`, `/lineup.json`, `/lineup_status.json`, `/lineup.xml` i `/device.xml` s uključenim CORS zaglavljima.
- **Automatsko pronalaženje na mreži:** Ugrađeni UDP discovery server na portu `65001` omogućuje Plexu da sam prepozna tuner na lokalnoj mreži.
- **Optimizirano filtriranje EPG-a:** Pretvara veliki izvorni `epg_cache.xml` u brzi i lagani `epg_filtered.xml` na ruti `/epg.xml`.
- **Popravak logotipa (`<icon>`):** Uklanja duple `<icon>` oznake, ispravlja pokvarene A1.hr URL-ove (`https://www.a1.hr/rasporedhttps://...`) i ubacuje vlastite logotipe definirane u `channels.json`.
- **Web sučelje:** Dodavanje, uređivanje, uključivanje/isključivanje kanala, unos custom logotipa i pretraživi padajući izbornik (`<datalist>`) za odabir `TVG ID`-a iz EPG-a.

---

## Preduvjeti

- **OS:** Ubuntu Linux 22.04 ili 24.04 (preporučeno)
- **Softver:** `python3`, `python3-venv`, `python3-pip`, `git`, `curl`
- **Mreža:** Otvoreni portovi `5004/tcp` (HTTP API i stream) i `65001/udp` (UDP discovery)

Instalacija sistemskih paketa (ako već nisu instalirani):

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git curl

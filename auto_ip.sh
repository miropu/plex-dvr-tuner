#!/bin/bash
IP=$(hostname -I | awk '{print $1}')
if [ -z "$IP" ]; then
    echo "Greška: Nije moguće otkriti IP adresu."
    exit 1
fi
sed -i -E "s|\"base_url\": \"http://[^:]+:([0-9]+)\"|\"base_url\": \"http://${IP}:\1\"|g" /root/plex-dvr-tuner/config.json
if [ -f /root/plex-dvr-tuner/channels.json ]; then
    sed -i -E "s|http://[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+:([0-9]+)/stream/|http://${IP}:\1/stream/|g" /root/plex-dvr-tuner/channels.json
fi
echo "IP adresa automatski postavljena na: $IP"

#!/bin/bash
# Sends the IP address of this Raspberry Pi to ntfy.sh when it changes, so it can be found in
# networks without mDNS (hostname.local). Subscribe to https://ntfy.sh/<topic> in the browser or
# in the ntfy app. The topic is stored in /etc/mosp/ntfy-topic (written on the first boot by the
# vendor-data of provisioning/prepare_sd.py, or by provisioning/steps/s30_config.py) - it is not in
# the public repository: everybody who knows it can read the messages.
#
# Installed as /usr/local/bin/mosp-notify-ip, run by cron (/etc/cron.d/mosp-notify-ip).
TOPIC=$(head -n 1 /etc/mosp/ntfy-topic 2>/dev/null)
IP=$(hostname -I | awk '{print $1}')
LAST=/tmp/mosp-last-ip   # /tmp is cleared at boot, so the address is sent once after every boot

[ -z "$TOPIC" ] && exit 0   # no topic configured -> nothing to do
[ -z "$IP" ] && exit 0      # no IP address yet -> nothing to do

if [ "$IP" != "$(cat "$LAST" 2>/dev/null)" ]; then
  curl -s --max-time 20 -H "Title: $(hostname)" -d "Neue IP: $IP" "https://ntfy.sh/$TOPIC" >/dev/null \
    && echo "$IP" > "$LAST"
fi

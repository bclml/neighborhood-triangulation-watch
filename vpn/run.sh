#!/bin/bash
# Watches the tracker-generated WireGuard config and applies changes.
#
#   * "# disabled" in the file (or no file)  -> interface down
#   * interface down + config present        -> wg-quick up
#   * config changed, same address/port      -> wg syncconf (no tunnel drops)
#   * address or port changed                -> full restart of the interface
#
# Every few seconds it also writes `wg show wg0 dump` to status.txt, which
# the dashboard reads to show node handshakes.
set -u
CONF=/data/wireguard/wg0.conf
STATUS=/data/wireguard/status.txt
LAST_HASH=""
LAST_IFACE=""

iface_part() { grep -E '^(Address|ListenPort)' "$CONF" 2>/dev/null | sort; }

while true; do
  if [[ ! -f "$CONF" ]] || grep -q '^# disabled' "$CONF"; then
    if ip link show wg0 >/dev/null 2>&1; then
      echo "VPN disabled: bringing wg0 down"
      wg-quick down "$CONF" 2>/dev/null || ip link del wg0
    fi
    LAST_HASH=""
    rm -f "$STATUS"
  else
    HASH=$(sha256sum "$CONF" | cut -d' ' -f1)
    IFACE=$(iface_part)
    if ! ip link show wg0 >/dev/null 2>&1; then
      echo "Bringing wg0 up"
      wg-quick up "$CONF" && LAST_HASH=$HASH && LAST_IFACE=$IFACE
    elif [[ "$HASH" != "$LAST_HASH" ]]; then
      if [[ "$IFACE" != "$LAST_IFACE" && -n "$LAST_IFACE" ]]; then
        echo "Address/port changed: restarting wg0"
        wg-quick down "$CONF" 2>/dev/null || ip link del wg0
        wg-quick up "$CONF"
      else
        echo "Peers changed: syncing"
        wg syncconf wg0 <(wg-quick strip "$CONF")
      fi
      LAST_HASH=$HASH
      LAST_IFACE=$IFACE
    fi
    wg show wg0 dump > "$STATUS.part" 2>/dev/null && mv "$STATUS.part" "$STATUS"
  fi
  sleep 5
done

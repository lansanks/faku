#!/bin/sh
# Bench control for the RDK X5 UART<->BLE bridge. No motor access.
# Usage: ./run_bench.sh start|stop|status
set -eu
UNIT=innox-link-encoder-live
DIR=$(cd "$(dirname "$0")" && pwd)
MAP="$DIR/tile_map.json"
[ -f "$MAP" ] || MAP="$DIR/innox-240-design-compact/tile_map.json"

status() {
    systemctl is-active "$UNIT" 2>/dev/null || true
    sudo -n fuser /dev/ttyS1 2>/dev/null || echo "UART free"
    busctl get-property org.bluez /org/bluez/hci0 org.bluez.LEAdvertisingManager1 ActiveInstances 2>/dev/null || true
}

case "${1:-status}" in
start|start-noble)
    EXTRA=""
    [ "$1" = start-noble ] && EXTRA="--no-ble"
    if systemctl is-active --quiet "$UNIT"; then echo "already running"; exit 0; fi
    if sudo -n fuser /dev/ttyS1 >/dev/null 2>&1; then echo "UART busy"; exit 9; fi
    cd "$DIR"
    sudo -n systemd-run --unit="$UNIT" --uid=sunrise --property=RuntimeMaxSec=90min \
        --working-directory="$DIR" /usr/bin/python3 -B "$DIR/uart_ble_bridge.py" \
        $EXTRA --write-display --selector-input \
        --tile-map "$MAP"
    sleep 4
    sudo -n journalctl -u "$UNIT" -o cat -n 4 --no-pager
    ;;
stop)
    sudo -n systemctl stop "$UNIT" 2>/dev/null || true
    echo stopped
    ;;
status) status ;;
*) echo "usage: $0 start|start-noble|stop|status" >&2; exit 2 ;;
esac

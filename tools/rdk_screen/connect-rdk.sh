#!/usr/bin/env bash
set -euo pipefail

rdk_iface=${RDK_IFACE:-enp2s0}
rdk_cidr=192.168.127.20/24
rdk_source=${rdk_cidr%/*}
rdk_board=192.168.127.10

fail() {
    printf 'RDK X5：%s\n' "$*" >&2
    exit 1
}

if [[ ${1:-} == --help || ${1:-} == -h ]]; then
    printf '用法：%s [--ip-only]\n' "${0##*/}"
    printf '给电脑的 %s 临时补 %s，并登录 sunrise@%s。\n' "$rdk_iface" "$rdk_cidr" "$rdk_board"
    printf '  --ip-only  只配置并检查直连地址，不启动 SSH。\n'
    printf '  RDK_IFACE  换电脑时可用此环境变量指定有线网口。\n'
    exit 0
fi
if (( $# > 1 )) || [[ $# == 1 && $1 != --ip-only ]]; then
    fail "参数不正确，用 --help 查看用法。"
fi

for rdk_cmd in nmcli ip awk ssh; do
    command -v "$rdk_cmd" >/dev/null || fail "找不到 $rdk_cmd。"
done
[[ $(LC_ALL=C nmcli -g GENERAL.TYPE device show "$rdk_iface") == ethernet ]] ||
    fail "$rdk_iface 不是可用的有线网口。可用 nmcli device status 查看网口名。"
[[ $(LC_ALL=C nmcli -g WIRED-PROPERTIES.CARRIER device show "$rdk_iface") == on ]] ||
    fail "$rdk_iface 未检测到网线链路。请检查网线和板子电源。"

# 只追加到活动连接，不覆盖已有地址，不改保存的连接配置。
if ! ip -o -4 address show dev "$rdk_iface" |
    awk -v cidr="$rdk_cidr" '$4 == cidr { found = 1 } END { exit !found }'; then
    printf '在 %s 上临时添加 %s…\n' "$rdk_iface" "$rdk_cidr"
    nmcli --ask --wait 8 device modify "$rdk_iface" +ipv4.addresses "$rdk_cidr" ||
        fail "无法添加地址，请确认 $rdk_iface 已由 NetworkManager 连接。"
fi

rdk_route=$(ip -4 route get "$rdk_board" from "$rdk_source") ||
    fail "查不到从 $rdk_source 到板子的路由。"
[[ " $rdk_route " == *" dev $rdk_iface "* && " $rdk_route " != *" via "* ]] ||
    fail "到 $rdk_board 的路由没有走 $rdk_iface 直连，请检查是否存在重复网段。"
printf '直连已就绪：%s (%s) → %s\n' "$rdk_iface" "$rdk_source" "$rdk_board"
[[ ${1:-} == --ip-only ]] && exit 0

exec ssh -4 -b "$rdk_source" -o ConnectTimeout=8 -o ConnectionAttempts=1 \
    -o ProxyCommand=none -o ControlPath=none -o StrictHostKeyChecking=ask \
    "sunrise@$rdk_board"

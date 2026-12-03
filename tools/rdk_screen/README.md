# 旋钮屏 ↔ RDK X5 联调桥

旋钮屏（LT268B，240×240）通过 UART 接 RDK X5，板端持有唯一状态，并可选地把状态发给手机。
**本目录是屏幕联调用的板端程序**，协议与 `fitness-deck/board/fitness_board.py` 保持一致并向后兼容；
原桥接程序 `uart_ble_bridge.py` 和 `run_bench.sh` 不涉及电机，不打开 RS485。物理旋钮控制电机请使用单独入口，二者不能同时占用屏幕串口。

## 旋钮线性力矩（独立台架程序）

仅限已固定、防护、无绳空载的 M0701A111 单电机台架（ID 1），旁边备好硬断电。使用仓库匹配的轻量版屏幕固件。此入口不启用 BLE，手机和模拟状态不能请求出力。旋钮 0–50 档，每格显示数值增加 0.1，对应目标增加 **0.008 N·m**；满档 0.400 N·m。屏幕原有 kg 标签不代表测得的拉力，也不是 N 到 N·m 的物理换算。显示值与驱动的目标均不是轴矩实测值。

从仓库运行用 `python3 tools/rdk_screen/knob_torque.py`；独立部署则把 `knob_torque.py`、`bridge_state.py`、`tile_map.json` 与 `rdk-x5-m0701a/` 下的 `constant_torque.py`、`m0701a.py` 放同一目录（系统 Python 需有 `serial`）。默认屏幕 `/dev/ttyS1`，RS485 `/dev/ttyUSB0`。先停止占用这两个端口的旧桥接、手机调试或恒力矩程序。

```sh
# 板上前台运行；先预演（可断开电机电源）
/usr/bin/python3 -u ~/pinx-knob-torque/knob_torque.py
# 退出预演、确认台架与独立断电就绪后，才运行真实模式
/usr/bin/python3 -u ~/pinx-knob-torque/knob_torque.py --confirm-bench
```

启动从零档开始；待屏上显示零并静置半秒，双击旋钮开始。顺时针增加，逆时针减小。再次双击或 Ctrl+C 结束并尝试置零；单次最长 60 秒。有效编码器应答中断约 250 ms、转动跨档过大或驱动异常会结束本次会话。请缓慢逐格旋转：16 档循环索引不是绝对编码器，无法无歧义还原高速转动。重启不会恢复旧给定。断线、驱动器或板端故障时软件不能保证实际卸力，请立即硬断电，不要把按钮当作急停。

旋钮力矩程序每约 40 ms 查询一次，漏一帧不阻塞后续查询。待确认时可等屏幕恢复最多 5 秒；间隔达到 250 ms 后收到新应答，将重新从零档建立基准。已解锁时仍严格执行 250 ms 通信超时，停止后不会自动恢复。

## 快速开始（板端）

```bash
scp uart_ble_bridge.py bridge_state.py ble_support.py run_bench.sh \
    sunrise@192.168.127.10:~/innox-link-encoder/
ssh sunrise@192.168.127.10 'chmod +x ~/innox-link-encoder/run_bench.sh && ~/innox-link-encoder/run_bench.sh start'
```

`run_bench.sh` 支持 `start`（含蓝牙）、`start-noble`（纯屏控，不开蓝牙）、`stop`、`status`。
默认参数需要屏端工程 `innox-240-design-compact` 生成的 `tile_map.json`（见下）。

## 两条链路

| 链路 | 参数 | 内容 |
| --- | --- | --- |
| 屏 ↔ 板 | `57600 8N1`，`AA BB` 帧头，CRC16/MODBUS | 板写 `0x2052` 起 10 个字（当前值、模式、设定、7 块刻度）；屏回旋钮 16 档索引 `0x205C` 和双击 `0x2051` |
| 板 ↔ 手机 | BLE，广播名 `FitDeck`，`af619001…` | 兼容 PINX App：`[3,3,阻力×10,0,seq]` 预设；`[ver,dir,from,to,seq]` 卡片仅记录 |

调试用状态通道：服务 `70a20001…`，特征 `70a20002…`（read + notify），ASCII `S,seq,mode,target,current,assist,online`。
详见 [INTERFACE_ONE_PAGER.md](INTERFACE_ONE_PAGER.md)。

## 屏端工程

`make_design_screen.py` 按 `docs/design/knob` 生成 240×240 资源，`make_compact_screen.py` 再把刻度拆成
可复用图块（镜像从 7.06 MB 降到 2.46 MB）。生成后用厂商 UI Editor 打开工程编译，只更新外部 Flash。

生成的图片、`11.uiprj` 和 `UartTFT-II_Flash.bin` 不入库（体积大、且需厂商工具编译），按脚本重新生成即可。
编码器 16 项的配置方法见 [ENCODER_INPUT.md](ENCODER_INPUT.md)。

## 测试

```bash
python3 -B -m unittest -v      # 板端协议与资源合成
node --test test_phone_snapshot.mjs   # 手机端解析与订阅顺序
```

## 已验证 / 未验证

- 已验证：真屏显示刷新、旋钮逐格 0.1 kg 调档、双击切模式、板端重启与屏幕断电重插后自动恢复、
  蓝牙断开不影响屏幕链路、广播名与服务 UUID 可被扫描。
- 未验证：手机 App 端到端写入（需要手机）、电机与 RS485（本轮不接）。

# 旋钮屏 ↔ RDK X5 联调桥

旋钮屏（LT268B，240×240）通过 UART 接 RDK X5，板端持有唯一状态，并可选地把状态发给手机。
**本目录是屏幕联调用的板端程序**，协议与 `fitness-deck/board/fitness_board.py` 保持一致并向后兼容；
原桥接程序 `uart_ble_bridge.py` 和 `run_bench.sh` 不涉及电机，不打开 RS485。物理旋钮控制电机请使用单独入口，二者不能同时占用屏幕串口。

## 旋钮线性力矩（独立台架程序）

仅限已固定、防护、无绳空载的 M0701A111 单电机台架（ID 1），旁边备好硬断电。使用仓库匹配的轻量版屏幕固件。此入口不启用 BLE，手机和模拟状态不能请求出力。旋钮 0–50 档，每格显示数值增加 0.1，对应目标增加 **0.008 N·m**；满档 0.400 N·m。屏幕原有 kg 标签不代表测得的拉力，也不是 N 到 N·m 的物理换算。显示值与驱动的目标均不是轴矩实测值。

从仓库运行用 `python3 tools/rdk_screen/knob_torque.py`；独立部署则把 `knob_torque.py`、`period_assist.py`、`bridge_state.py`、`tile_map.json` 与 `rdk-x5-m0701a/` 下的 `constant_torque.py`、`m0701a.py` 放同一目录（系统 Python 需有 `serial`）。默认屏幕 `/dev/ttyS1`，RS485 `/dev/ttyUSB0`。先停止占用这两个端口的旧桥接、手机调试或恒力矩程序。

```sh
# 板上前台运行；先预演（可断开电机电源）
/usr/bin/python3 -u ~/pinx-knob-torque/knob_torque.py
# 退出预演、确认台架与独立断电就绪后，才运行真实模式
/usr/bin/python3 -u ~/pinx-knob-torque/knob_torque.py --confirm-bench
```

收到首个有效索引后自动归零、进入恒定阻力模式，不需双击解锁，不恢复上次力矩。缓慢逐格旋转即可调节；双击只切换「恒定阻力 / 周期助力」，保持设定档位。**双击不停止电机。** 调回 0 档请求零力矩；Ctrl+C 结束并尝试置零。初次对零后单次最长 60 秒。旋转跨档过大、驱动故障也会中止。断线、驱动器或板端故障时软件不能保证实际卸力，异常立即硬断电。

每约 40 ms 查询一次旋钮，启动等待首个有效索引最多 5 秒。对零后连续 250 ms 无有效索引就结束；迟到的应答不能恢复出力。真实助力模式非零档连续 0.5 秒拿不到可用的电机角度采样，也会中止并尝试置零。

### 周期助力如何决定减阻

1. 用电机驱动反馈中的单圈角度展开位置，用局部极值检测换向（反向移动约 5.6° 才确认）。从一个峰到下一个峰算一次完整收放，不要求两端位置固定。无法排除跨过半圈的采样间隔不拼接。只有完整周期结束才更新减阻；中途停住不算一个新周期，这不是防卡滞保护。
2. 最初 5 个完整周期按正常节奏建立参考，不减阻。此后对比本次节奏 `f=1/T` 与本轮全部未触发减阻的历史节奏。另记录平滑周期 `T平滑=0.2×上次平滑周期+0.8×本次周期`，不将平滑后的异常值混入基线。
3. `z=(历史节奏中位数-f)/max(1.4826×历史绝对中位差, 0.05×历史节奏中位数)`。仅当 `f` 低于历史平均节奏且 `z>3` 时减阻；从 `z=3` 的 0% 到 `z=6` 的 50% 线性变化，再慢也不超过 50%。连续慢侧异常始终用第一次异常之前的样本；正常或快动作恢复零减阻并加入历史。阈值是台架默认值，未经负载标定。
4. 下一个周期按 `设定力矩×(1−减阻比例)` 请求同向阻力，从不反转助推。切模式或回零清除学习记录。SSH 每周期输出原始/平滑周期、慢侧分数、减阻比例与基线样本数；屏幕显示的是给定，不是实测力矩。无电机预演没有编码器轨迹，因此不会自行产生周期或减阻。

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

# 训练卡 · FitDeck

新版安卓安装包是 [`dist/PINX-1.9.apk`](dist/PINX-1.9.apk)。连接
[旋钮和手机共用的台架程序](../tools/rdk_screen/README.md#一条命令启动旋钮--手机)后，首页刻度和调试页都自动跟随旋钮。
首页 **0.0–5.0 刻度**对应调试页 **0.000–0.400 N·m**，每 **0.1 刻度**对应一档（**0.008 N·m**）。
刻度不是实测 kg；首页和调试页都可点「启用手机调节」以和旋钮双向调档。连接不会发送本机旧值。
原有 1.7 共享台架板端仍可调档；手机断开后不能继续调节，离线模拟预设也不会写给台架。
连接原 1.5/1.6 板端时，仍保留下面的独立台架调试方式；双端同步和独立调试不应同时启动。

要在「调试模式」看最近 8 秒的实测轴位置（°）和有方向的转速（rpm），需要 1.9 APK 与 1.9 或更新的双端同步板端。
推荐使用 [`1.9.3 双端同步板端包`](dist/PINX-1.9.3-knob-phone-board.tar.gz)：旋钮 UART 采用尽力收发，
开机没有旋钮回包也可连接手机，掉线不影响手机调档和续租。曲线与目标力矩独立，0 档也可查看，无需先启用手机调节。
只加 `--with-phone` 的预演不连接电机，仍可调档但不画实测曲线。
换手机或怀疑旧配对冲突时，可在停机后[清除旧手机绑定](../tools/rdk_screen/README.md#193停机后清除旧手机绑定)。

## 无参数启动（1.5）

仅用于已固定、有防护罩的无绳空载单电机台架，不能用于人体训练。准备独立硬断电。手机显示的是**目标电磁转矩**，不是实测轴矩或绳端拉力。先停止旧 BLE 程序和单独运行的 `constant_torque.py`，二者不能同时占用串口。

首次部署时，在电脑上执行（不替换原来的独立恒力矩脚本）：

```bash
cd /home/linkchen/桌面/faku
ssh sunrise@192.168.127.10 'mkdir -p ~/pinx-bench-1.5'
scp fitness-deck/board/{fitness_board,motor_session,phone_owner}.py rdk-x5-m0701a/{constant_torque,m0701a}.py sunrise@192.168.127.10:~/pinx-bench-1.5/
```

在板上的 SSH 终端运行：

```bash
/usr/bin/python3 -u ~/pinx-bench-1.5/fitness_board.py
```

在 PINX 点「连接设备」选 FitDeck，就能翻页；不用查地址或打开系统蓝牙设置。首次点「调试模式」→「开始调试」→「确认开始」时，如果手机未配对，请在手机系统弹窗输入 SSH 终端显示的六位配对码。这一步不会启动电机；等终端提示“调试手机绑定成功”，再核对目标并重新点开始。以后板子会记住手机。若以前在系统设置配对过、但板上尚未绑定，请先在两端取消旧配对，再从 App 发起首次绑定。

启动服务、连接和翻页都不驱动电机。首次实际调试建议选 **0.00** 验证流程。运行时滑条按 **0.01 N·m** 步进、范围 **0–0.65 N·m**；增加沿用原有缓升，降低不排队。0.00 请求零力矩，并不会结束会话；要结束用「停止并置零」。启动/更新被板端接受不等于电机实际已产生该力矩。

板端在断连、退出、约 1 秒没有续租或单次满 60 秒后停止续发给定并尝试置零。停止可能等待在途串口调用；程序、板子、串口或供电异常时**软件不能保证卸力**。故障或未确认置零，应直接切断电机独立电源，检查后才重启服务。禁止无人看管，禁止用手机按钮代替硬急停。只想提供翻页服务，可加 `--cards-only`。

## 板端启动

目标板是本项目的 RDK X5，目录记录为 RDK OS 3.5.0（Ubuntu 22.04.5）。有线 SSH 为 `sunrise@192.168.127.10`，电脑 `enp2s0` 的直连地址为 `192.168.127.20/24`。板端需要 BlueZ 及可用的 BLE 外设广播，启动程序会检查；不要把网线连通当成蓝牙已就绪。

先在板端旧程序的终端按 Ctrl+C，按上面的方式部署整包，然后登录：

```bash
ssh sunrise@192.168.127.10
```

在 SSH 终端（Debian / Ubuntu / Armbian；若蓝牙已开启、依赖已装，可直接执行最后一行）：

```bash
sudo apt install bluez python3-dbus python3-gi
sudo systemctl start bluetooth
bluetoothctl list
sudo bluetoothctl power on
/usr/bin/python3 -u ~/pinx-bench-1.5/fitness_board.py
```

保持终端打开，等到 `FitDeck 就绪`。多个适配器可指定 `--adapter hci1`。停止用 Ctrl+C。程序不修改蓝牙名称。始终用相同板端用户运行，以便使用同一份手机绑定记录。

## 手机使用

1. 将 APK 复制到安卓手机，用文件管理器安装；如果系统提示，需要允许此次安装来源。支持 Android 6.0+，要求 BLE。
2. 手机打开蓝牙。启动「PINX」→「连接设备」→ 授予附近设备权限 → 选择列表中的 FitDeck。Android 6–11 的扫描使用位置权限；若搜不到，请同时开启系统定位。无需在系统设置里预先配对。界面使用现代 Android System WebView，旧手机请先更新 WebView。
3. 等到「RDK X5 · 已连接」，在照片上左滑或右滑。左滑下一张，右滑上一张，首尾循环。下方箭头等效。SSH 当前终端每次切换打印一行，例如：

```text
[2026-12-03T11:35:07.012+08:00] dev_XX_XX_XX_XX_XX_XX  #001 左滑  01 高位下拉 → 02 坐姿划船
```

仅连接后发生的切换会发送，首屏和未达到阈值的拖动不发送。翻页服务不要求配对，也不驱动电机；真实电机调试使用另外的、要求加密及已配对身份的特征。

## 常见问题

- `bluetoothctl list` 为空：系统还没识别到蓝牙控制器；检查板卡型号、驱动、固件、`rfkill list`，或使用支持 Linux 和 BLE 外设模式的 USB 蓝牙适配器。仅有网线不会提供蓝牙。
- 广播注册报错：检查是否已经在另一个终端运行了本程序，以及 `bluetoothctl show` 是否有可用的广播实例。
- 能看照片但没有日志：先确认手机显示「已连接 FitDeck」，再切换一次；核对选择的是当前板子，且原 SSH 终端还在运行程序。手机端离线浏览属于正常行为。

## 构建与验证

Android Studio 打开 `android/`（AGP 8.5.2、Gradle 8.7、JDK 17、SDK 34），或使用如下独立构建方式（JDK 11、Android SDK 和 zip）：

```bash
ANDROID_JAR="$ANDROID_HOME/platforms/android-35/android.jar" \
BUILD_TOOLS="$ANDROID_HOME/build-tools/34.0.0" bash tools/build-apk.sh
python3 -m unittest discover -s board -v
python3 tools/check-pinx.py  # 验证新版 APK 内页面，需 Playwright + Chromium
```

独立构建会生成本地测试签名 `.local-signing/debug.jks`，请勿公开或用于生产发布。独立构建和 Android Studio 的默认调试签名不同，更换构建方式时可能需要卸载旧版。

## 旧版 1.1 照片来源

三张 Pexels 摄影作品（[许可说明](https://www.pexels.com/license/)），按原图内容命名：

- [杠铃硬拉 · 841130](https://www.pexels.com/photo/841130/)
- [战绳训练 · 1552242](https://www.pexels.com/photo/1552242/)
- [杠铃上举 · 2261485](https://www.pexels.com/photo/2261485/)

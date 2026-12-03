"""一个板端进程只允许一个已授权手机控制单电机台架。"""
import threading
import time
from pathlib import Path

import constant_torque as motor


class MotorSession:
    LEASE = 1.0
    LIMIT = 60.0

    def __init__(self, port, log):
        self.port, self.log = Path(port), log
        self.lock = threading.Lock()
        self.thread = self.token = None
        self.stop_requested = threading.Event()
        self.stop_requested.set()
        self.target = 0
        self.until = self.limit = 0
        self.fault = None

    def expired(self):
        return self.stop_requested.is_set() or time.monotonic() >= min(self.until, self.limit)

    def stopping(self):
        with self.lock:
            if self.expired():
                self.stop_requested.set()
            return self.stop_requested.is_set()

    def demand(self):
        with self.lock:
            return 0 if self.expired() else self.target / 100

    def worker(self):
        try:
            with motor.m.serial_port(self.port) as fd:
                motor.run(fd, self.stopping, live_target=self.demand)
            self.log("台架会话结束；检查电机已卸力后再靠近。")
        except Exception as exc:
            with self.lock:
                self.fault = str(exc)
            self.log(f"台架故障锁定：{exc}；请切断电机电源，检查后重启板端程序。")
        finally:
            self.stop_requested.set()

    def halt(self, wait=True):
        self.stop_requested.set()
        t = self.thread
        if wait and t:
            t.join(3)
            if t.is_alive() or self.fault:
                raise ValueError("无法确认置零，请立即切断电机电源")

    def command(self, packet):
        if len(packet) != 11 or packet[0] != 0x44:
            raise ValueError("调试包格式错误")
        op, value, token = packet[1], packet[2], packet[3:]
        if op not in (1, 2, 3) or value > 65 or (op == 3 and value):
            raise ValueError("无效命令或力矩")
        with self.lock:
            if self.fault:
                raise ValueError("台架故障锁定")
            if op == 1:
                if token == self.token or (self.thread and self.thread.is_alive()):
                    raise ValueError("重复启动或上一会话仍在退出")
                self.token, self.target = token, value
                now = time.monotonic()
                self.until, self.limit = now + self.LEASE, now + self.LIMIT
                self.stop_requested.clear()
                self.thread = threading.Thread(target=self.worker, name="pinx-motor")
                self.thread.start()
                self.log(f"开始台架调试：目标 {value / 100:.2f} N·m")
                return
            if token != self.token:
                raise ValueError("调试会话不匹配")
            if op == 2:
                if self.expired():
                    self.stop_requested.set()
                    raise ValueError("会话已过期，不能自动恢复")
                self.target, self.until = value, time.monotonic() + self.LEASE
                return
        self.halt()

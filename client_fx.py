"""
本機特效與音效：依主機送來的事件產生火花、彈道、震動、受傷紅光。
"""
import math
import random

from config import STEP_JITTER, STEP_HOLD, STEP_FADE


class FX:
    """本機特效與音效，由事件驅動。"""

    def __init__(self, sounds):
        self.sounds = sounds
        self.parts, self.tracers = [], []
        self.steps = {}  # 腳步提示：uid → [顯示x, 顯示y, 目標x, 目標y, 隊伍, 距離上一步幾秒]
        self.cash = []
        self.shake = self.hurt = self.hitmark = 0.0
        self.flash_peak = 0.0  # 這次被閃的最長秒數（決定全白多久）
        self.snap = None  # 被閃那一刻的畫面（殘影）

    def play(self, name, x=None, y=None, listener=None):
        s = self.sounds.get(name)
        if not s:
            return
        ch = s.play()
        if ch and x is not None and listener:
            d = math.hypot(x - listener[0], y - listener[1])
            ch.set_volume(max(0.08, 1 - d / 1700))

    def spark(self, x, y, col, spd, life, size, n=1):
        for _ in range(n):
            a, s = random.uniform(0, math.tau), random.uniform(spd * 0.3, spd)
            self.parts.append([x, y, math.cos(a) * s, math.sin(a) * s, life, life, col, size])

    def process(self, evs, me, listener):
        for e in evs:
            k = e[0]
            if k == "shot":
                self.parts.append([e[1], e[2], 0, 0, 0.05, 0.05, (255, 230, 140), 9])
                self.play(e[3], e[1], e[2], listener)
            elif k == "fs":  # 腳步：每個敵人一個提示，有新的一步就保持全亮、目標位置更新（加隨機偏移）
                j = STEP_JITTER
                tx, ty = e[1] + random.uniform(-j, j), e[2] + random.uniform(-j, j)
                st = self.steps.get(e[3])
                if st:
                    st[2], st[3], st[4], st[5] = tx, ty, e[4], 0.0
                else:
                    self.steps[e[3]] = [tx, ty, tx, ty, e[4], 0.0]
            elif k == "cash" and e[1] == me:  # 拿到 / 被扣錢：[金額, 原因, 剩餘秒數]
                self.cash.append([e[2], e[3], 3.0])
            elif k == "tr":
                self.tracers.append([e[1], e[2], e[3], e[4], 0.07])
            elif k == "blood":
                self.spark(e[1], e[2], (190, 20, 20), 160, 0.4, 4, 5)
            elif k == "wall":
                self.spark(e[1], e[2], (255, 220, 120), 150, 0.2, 3, 3)
            elif k == "death":
                self.spark(e[1], e[2], (150, 15, 15), 200, 0.7, 5, 18)
            elif k == "fizz":
                self.spark(e[1], e[2], (170, 170, 170), 90, 0.6, 7, 12)
            elif k == "boom":
                x, y = e[1], e[2]
                for _ in range(45):
                    self.spark(x, y, random.choice([(255, 180, 60), (255, 230, 120), (90, 80, 70)]), 420, 0.6, 8)
                self.parts.append([x, y, 0, 0, 0.12, 0.12, (255, 240, 200), 70])
                if listener:
                    d = math.hypot(listener[0] - x, listener[1] - y)
                    self.shake = max(self.shake, 16 * max(0.0, 1 - d / 700))
                self.play("boom", x, y, listener)
            elif k == "flash":
                x, y = e[1], e[2]
                for _ in range(30):
                    self.spark(x, y, random.choice([(255, 255, 255), (230, 240, 255)]), 520, 0.3, 6)
                self.parts.append([x, y, 0, 0, 0.18, 0.18, (255, 255, 255), 110])
                self.play("flash", x, y, listener)
            elif k == "flashed" and e[1] == me:
                s = self.sounds.get("ring")
                if s:
                    ch = s.play()
                    if ch:
                        ch.set_volume(0.25 + 0.75 * e[2])
            elif k == "snd":
                self.play(e[1], e[2], e[3], listener)
            elif k == "click" and e[1] == me:
                self.play("click")
            elif k == "hurt" and e[1] == me:
                self.hurt = min(1.0, self.hurt + e[2] / 60)
                if e[2] > 5:
                    self.shake = max(self.shake, 4)
            elif k == "hm" and e[1] == me:
                self.hitmark = 0.2
                self.play("hit")

    def update(self, dt, fires):
        for f in fires:
            if random.random() < dt * 25 and f.points:
                px, py, _ = random.choice(f.points)
                self.parts.append([px, py, random.uniform(-15, 15), -random.uniform(20, 60), 0.6, 0.6, (90, 80, 75), 9])
        for p in self.parts:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[2] *= 0.9
            p[3] *= 0.9
            p[4] -= dt
        self.parts = [p for p in self.parts if p[4] > 0][-1500:]
        for c in self.cash:
            c[2] -= dt
        self.cash = [c for c in self.cash if c[2] > 0]
        for uid in list(self.steps):
            st = self.steps[uid]
            st[5] += dt
            k = min(1.0, dt * 5)  # 顯示位置平滑地跟著目標，不會跳
            st[0] += (st[2] - st[0]) * k
            st[1] += (st[3] - st[1]) * k
            if st[5] > STEP_HOLD + STEP_FADE:
                del self.steps[uid]
        for t in self.tracers:
            t[4] -= dt
        self.tracers = [t for t in self.tracers if t[4] > 0]
        self.shake = max(0.0, self.shake - dt * 30)
        self.hurt = max(0.0, self.hurt - dt * 1.5)
        self.hitmark = max(0.0, self.hitmark - dt)

    def reset(self):
        self.parts, self.tracers = [], []
        self.steps = {}  # 腳步提示：uid → [顯示x, 顯示y, 目標x, 目標y, 隊伍, 距離上一步幾秒]
        self.cash = []
        self.flash_peak, self.snap = 0.0, None
        self.shake = self.hurt = self.hitmark = 0.0

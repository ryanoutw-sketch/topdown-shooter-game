"""
主機端的遊戲邏輯（只在主機執行，是唯一的「真相」）：
回合流程、開槍判定、傷害、投擲物、回血、玩家輸入處理，以及每幀送給雙方的快照。
NPC 的行為在 bots.py。
"""
import math
import random

from bots import BotMixin
from economy import EconomyMixin
from config import (DIFFS, COOP_BOT, BOT_SETTLE, ROUND_TIME, WIN_ROUNDS, HALF_ROUNDS, BOT_NAMES, NADES, SLOTS,
                    WEAPONS, R, TILE, STEP_DIST, FLASH_FUSE, HE_FUSE, COOK_NADES, NADE_DECEL, NADE_BOUNCE, FLASH_RAD, FLASH_MAX, REGEN_DELAY, REGEN_RATE, GAME_VERSION, FREEZE_TIME, SLOWMO_TIME, SLOWMO_SCALE, END_TIME, PICKUP_R, PRIMARIES)
from grid import MapGrid, Smoke, Fire
from map_data import MAPS
from units import Unit, Nade, GroundGun
from utils import tile_center, ang_diff


class Game(EconomyMixin, BotMixin, MapGrid):
    def __init__(self):
        super().__init__()
        self.mode, self.diff = "coop", 2
        self.names = ["P1", "P2"]
        self.humans = [0]
        self.state = "lobby"
        self.notice = ""
        self.reset_match()

    @property
    def D(self):
        d = dict(DIFFS[self.diff])
        if self.mode == "coop":
            d["react"] = tuple(r * COOP_BOT["react"] for r in d["react"])
            d["err"] += COOP_BOT["err"]
            d["turn"] *= COOP_BOT["turn"]
        return d

    def reset_match(self):
        self.score = [0, 0]          # 合作: [CT, NPC]；對戰: [P1, P2]
        self.stats = [[0, 0, 0, 0], [0, 0, 0, 0]]  # 每位玩家 [擊殺, 陣亡, 造成傷害, 承受傷害]
        self.round = 0
        self.picks = {}
        self.units, self.nades, self.smokes, self.fires, self.feed = [], [], [], [], []
        self.fire_tiles = set()
        self.events = []
        self.timer, self.end_t, self.rw, self.reason = ROUND_TIME, 0.0, None, ""
        self.freeze = self.slow = 0.0   # 回合開始凍結時間、回合結束慢動作（剩餘秒數）
        self.next_id = 1
        self.ground = []
        self.reset_economy()

    def begin_match(self):
        self.reset_match()
        self.notice = ""
        self.state = "buy"

    def set_map(self, map_id):
        """換地圖（只在大廳時呼叫）。"""
        if map_id in MAPS and map_id != self.map_id:
            self.load_map(map_id)
            self.reset_match()

    def to_lobby(self, notice=""):
        self.reset_match()
        self.state = "lobby"
        self.notice = notice

    def human_team(self, uid, rnd):
        if self.mode == "coop":
            return "CT"
        first_half = rnd <= HALF_ROUNDS
        return "CT" if (uid == 0) == first_half else "T"

    def ev(self, *a):
        self.events.append(list(a))

    # ---------------- 回合
    def start_round(self):
        self.round += 1
        self.units = []
        self.ground = []  # 地上的槍
        used = {"CT": 0, "T": 0}
        for uid in sorted(self.humans):
            team = self.human_team(uid, self.round)
            spot = self.mp["ct_spots" if team == "CT" else "t_spots"][used[team]]
            used[team] += 1
            self.units.append(self.spawn_human(uid, *tile_center(spot), team))
        if self.mode == "coop":
            n = min(len(BOT_NAMES), self.D["bots"] + 2 * (len(self.humans) - 1))
            spots = random.sample(self.free_tiles(self.mp["t_spawn"]), n)
            routes = random.sample(self.mp["routes"], len(self.mp["routes"]))
            names = random.sample(BOT_NAMES, n)
            pool = ["ak", "ak", "smg", "shotgun", "m4"] + (["awp"] if self.D["bots"] >= 5 else [])
            for i, t in enumerate(spots):
                b = Unit(10 + i, *tile_center(t), "T", random.choice(pool), True, names[i])
                b.route = [tile_center(w) for w in routes[i % 3 if i < 3 else i % len(routes)]]
                b.nade_cd = random.uniform(5, 20)
                self.units.append(b)
        self.nades, self.smokes, self.fires = [], [], []
        self.fire_tiles = set()
        self.picks = {}
        self.round_start_economy()
        self.timer = ROUND_TIME
        self.freeze = FREEZE_TIME
        self.state = "live"

    def end_round(self, rw, reason):
        if self.mode == "coop":
            self.score[0 if rw else 1] += 1
        elif rw >= 0:
            self.score[rw] += 1
        self.rw, self.reason = rw, reason
        self.round_end_rewards(rw)
        self.state = "end"
        self.end_t = END_TIME
        self.slow = 0.0 if self.timer <= 0 else SLOWMO_TIME  # 有人被擊倒才慢動作，時間到不用

    def check_end(self):
        alive_h = [u for u in self.units if not u.bot and u.alive]
        if self.mode == "coop":
            bots = sum(1 for u in self.units if u.bot and u.alive)
            if not alive_h:
                self.end_round(False, "Defenders eliminated")
            elif bots == 0:
                self.end_round(True, "All attackers eliminated")
            elif self.timer <= 0:
                self.end_round(True, "Time's up — Defenders held")
        else:
            if len(alive_h) == 1:
                self.end_round(alive_h[0].uid, "Opponent eliminated")
            elif not alive_h:
                self.end_round(-1, "Both players down")
            elif self.timer <= 0:
                self.end_round(-1, "Time's up")

    def drop_player(self, uid):
        if uid in self.humans:
            self.humans.remove(uid)
        self.picks.pop(uid, None)
        for u in self.units:
            if u.uid == uid and u.alive:
                u.alive, u.hp = False, 0

    # ---------------- 戰鬥
    def spread(self, u):
        w = u.weapon
        s = w["spread"] + w["move"] * u.moving + u.recoil
        if u.bot:  # NPC：基本誤差 + 剛發現目標時的額外誤差（慢慢瞄準）
            s += self.D["err"] + BOT_SETTLE[0] * max(0.0, 1 - u.engage / BOT_SETTLE[1])
        return s

    def try_fire(self, u):
        w = u.weapon
        if not w or u.cd > 0 or u.reload_t > 0:
            return False
        if u.mag[u.slot] <= 0:
            self.start_reload(u)
            if not u.bot:
                self.ev("click", u.uid)
            u.cd = 0.25
            return False
        u.mag[u.slot] -= 1
        u.cd = w["rate"]
        sp = self.spread(u)
        for _ in range(w["pellets"]):
            self.hitscan(u, u.angle + random.uniform(-sp, sp) * (0.6 if w["pellets"] == 1 else 1), w)
        u.recoil = min(0.18, u.recoil + w["recoil"])
        L = R + w["length"]
        self.ev("shot", round(u.x + math.cos(u.angle) * L), round(u.y + math.sin(u.angle) * L), w["snd"])
        if not u.bot:
            for b in self.units:
                if b.bot and b.alive and math.hypot(b.x - u.x, b.y - u.y) < 1100:
                    b.heard = (u.x, u.y)
        if u.mag[u.slot] == 0:
            self.start_reload(u)
        return True

    def start_reload(self, u):
        w = u.weapon
        if w and u.reload_t <= 0 and u.res[u.slot] > 0 and u.mag[u.slot] < w["mag"]:
            u.reload_t = w["reload"]

    def hitscan(self, u, a, w):
        dx, dy = math.cos(a), math.sin(a)
        t = R + 2
        while t < w["range"] and not self.solid(u.x + dx * t, u.y + dy * t):
            t += 5
        best, best_t = None, t
        for o in self.units:
            if not o.alive or o.team == u.team:
                continue
            fx, fy = o.x - u.x, o.y - u.y
            proj = fx * dx + fy * dy
            if proj < 0 or proj > best_t:
                continue
            perp2 = fx * fx + fy * fy - proj * proj
            if perp2 > R * R:
                continue
            tt = proj - math.sqrt(R * R - perp2)
            if tt < best_t:
                best, best_t = o, tt
        ex, ey = round(u.x + dx * best_t), round(u.y + dy * best_t)
        self.ev("tr", round(u.x + dx * (R + 6)), round(u.y + dy * (R + 6)), ex, ey)
        if best:
            self.damage(best, w["dmg"], u, w["name"])
            self.ev("blood", ex, ey)
        elif t < w["range"]:
            self.ev("wall", ex, ey)

    def damage(self, v, dmg, attacker, wname, marker=True):
        if not v.alive:
            return
        if attacker and attacker.bot and self.mode == "coop":
            dmg *= COOP_BOT["dmg"]
        dmg = self.armor_hit(v, dmg)
        self.track_damage(v, dmg, attacker)
        real = min(dmg, max(0.0, v.hp))  # 實際扣掉的血（像 CS 一樣，超過剩餘血量的不算）
        if attacker and not attacker.bot and attacker.team != v.team:
            self.stats[attacker.uid][2] += real
        if not v.bot:
            self.stats[v.uid][3] += real
        v.hp -= dmg
        v.since_hit = 0.0
        if not v.bot:
            self.ev("hurt", v.uid, round(dmg, 1))
        if marker and attacker and not attacker.bot and attacker is not v and attacker.team != v.team:
            self.ev("hm", attacker.uid)
        if v.bot and attacker and not attacker.bot:
            v.last_known = (attacker.x, attacker.y)
        if v.hp <= 0:
            v.hp = 0
            v.alive = False
            if v.cook is not None and v.slot in COOK_NADES:  # 手上正在預熱的投擲物掉在地上，照樣會爆
                self.throw(v, v.slot, v.x, v.y, age=v.cook, drop=True)
                v.cook = None
            if "primary" in v.guns:  # 陣亡掉槍：主武器；沒有主武器但有 Deagle 就掉 Deagle
                self.drop_gun(v, "primary")
            elif v.guns["pistol"] != "pistol":
                self.drop_gun(v, "pistol")
            self.feed = (self.feed + [[attacker.name, attacker.team, wname, v.name, v.team, 5.0]])[-5:]
            self.ev("death", round(v.x), round(v.y))
            if not v.bot:
                self.stats[v.uid][1] += 1
            if not attacker.bot and attacker.team != v.team:
                self.stats[attacker.uid][0] += 1
            self.kill_rewards(v, attacker, wname)

    # ---------------- 投擲物
    def throw(self, u, kind, tx, ty, age=0.0, drop=False):
        """丟出投擲物，會剛好停在 (tx, ty)。age = 已經預熱的秒數；drop = 直接掉在腳邊（在手上爆開、陣亡掉落）。"""
        if u.nades.get(kind, 0) <= 0:
            return
        u.nades[kind] -= 1
        if drop:
            n = Nade(kind, u.x, u.y, 0.0, 0.0, u)
        else:
            d = min(650, max(60, math.hypot(tx - u.x, ty - u.y)))
            v = math.sqrt(2 * NADE_DECEL.get(kind, 500) * d)
            a = math.atan2(ty - u.y, tx - u.x)
            n = Nade(kind, u.x + math.cos(a) * (R + 4), u.y + math.sin(a) * (R + 4), math.cos(a) * v, math.sin(a) * v, u)
            self.ev("snd", "throw", round(u.x), round(u.y))
        n.age = age
        self.nades.append(n)

    def update_nades(self, dt):
        for n in self.nades:
            n.age += dt
            sp = math.hypot(n.vx, n.vy)
            if sp > 0:
                ns = max(0.0, sp - NADE_DECEL.get(n.kind, 500) * dt)
                n.vx, n.vy = n.vx * ns / sp, n.vy * ns / sp
            bounce = NADE_BOUNCE.get(n.kind, 0.45)
            nx = n.x + n.vx * dt
            if self.solid(nx, n.y):
                n.vx *= -bounce
            else:
                n.x = nx
            ny = n.y + n.vy * dt
            if self.solid(n.x, ny):
                n.vy *= -bounce
            else:
                n.y = ny
            sp = math.hypot(n.vx, n.vy)
            x, y = round(n.x), round(n.y)
            if n.kind == "he" and n.age > HE_FUSE:
                self.explode(n)
            elif n.kind == "flash" and n.age > FLASH_FUSE:
                self.flashbang(n)
            elif n.kind == "smoke" and (sp < 5 and n.age > 0.6 or n.age > 3):
                n.done = True
                s = Smoke(x, y, self.next_id)
                self.next_id += 1
                self.smokes.append(s)
                self.fires = [f for f in self.fires if math.hypot(f.x - s.x, f.y - s.y) > s.RMAX + f.RAD * 0.3]
                self.ev("snd", "smoke", x, y)
            elif n.kind == "molotov" and (sp < 40 or n.age > 1.8):
                n.done = True
                if any(s.blocking and math.hypot(s.x - x, s.y - y) < s.r for s in self.smokes):
                    self.ev("fizz", x, y)
                else:
                    self.fires.append(Fire(x, y, n.owner, self, self.next_id))
                    self.next_id += 1
                    self.ev("snd", "fire", x, y)
        self.nades = [n for n in self.nades if not n.done]

    def explode(self, n):
        n.done = True
        RAD = 175
        for u in self.units:
            d = math.hypot(u.x - n.x, u.y - n.y)
            if u.alive and d < RAD and self.los(n.x, n.y, u.x, u.y, smoke=False):
                self.damage(u, 98 * (1 - d / RAD), n.owner, "HE Grenade")
        self.ev("boom", round(n.x), round(n.y))

    def flashbang(self, n):
        """閃光彈：視線沒被牆/煙擋住的人會被閃，越近、越正對著看越嚴重（隊友也會被閃）。"""
        n.done = True
        self.ev("flash", round(n.x), round(n.y))
        for u in self.units:
            d = math.hypot(u.x - n.x, u.y - n.y)
            if not u.alive or d > FLASH_RAD or not self.los(u.x, u.y, n.x, n.y):
                continue
            near = 1 - d / FLASH_RAD
            near = near ** 0.6 if d > 90 else 1.0
            off = abs(ang_diff(u.angle, math.atan2(n.y - u.y, n.x - u.x)))
            face = 1.0 if off < 0.9 else 0.55 if off < 1.9 else 0.15  # 正對 / 側面 / 背對
            if d < 120:
                face = max(face, 0.6)  # 貼臉爆開，背對也很亮
            t = FLASH_MAX * near * face
            if t > 0.15:
                u.flash = max(u.flash, t)
                if u.bot:
                    u.react, u.burst = None, 0
                else:
                    self.ev("flashed", u.uid, round(min(1.0, t / FLASH_MAX), 2))

    def update_world(self, dt):
        for s in self.smokes:
            s.age += dt
        self.smokes = [s for s in self.smokes if s.age < s.DUR]
        for f in self.fires:
            f.age += dt
            for u in self.units:
                if u.alive and math.hypot(u.x - f.x, u.y - f.y) < f.RAD and self.los(f.x, f.y, u.x, u.y, smoke=False):
                    self.damage(u, f.DPS * dt, f.owner, "Molotov", marker=False)
        self.fires = [f for f in self.fires if f.age < f.DUR]
        self.fire_tiles = {(int(px // TILE), int(py // TILE)) for f in self.fires for px, py, _ in f.points}
        for f in self.feed:
            f[5] -= dt
        self.feed = [f for f in self.feed if f[5] > 0]

    # ---------------- 共用
    def tick_unit(self, u, dt):
        u.cd = max(0.0, u.cd - dt)
        u.flash = max(0.0, u.flash - dt)
        u.recoil = max(0.0, u.recoil - dt * 0.35)
        if u.reload_t > 0:
            u.reload_t -= dt
            if u.reload_t <= 0:
                w = u.weapon
                take = min(w["mag"] - u.mag[u.slot], u.res[u.slot])
                u.mag[u.slot] += take
                u.res[u.slot] -= take

    def switch(self, u, slot):
        if slot == u.slot or slot not in SLOTS:
            return
        if slot in NADES and u.nades[slot] <= 0:
            return
        if slot not in NADES and slot not in u.guns:
            return
        u.cook = None  # 換武器：取消預熱，投擲物放回去
        u.last_slot, u.slot = u.slot, slot
        u.reload_t = 0
        u.cd = max(u.cd, 0.3)

    # ---------------- 玩家
    def update_human(self, p, inp, dt):
        self.tick_unit(p, dt)
        p.since_hit += dt
        if p.since_hit > REGEN_DELAY and p.hp < 100:
            p.hp = min(100.0, p.hp + REGEN_RATE * dt)
        if not inp:
            p.moving += (0 - p.moving) * min(1.0, dt * 10)
            return
        for c in inp.get("cmds", []):
            if c[0] == "slot":
                self.switch(p, c[1])
            elif c[0] == "last":
                self.switch(p, p.last_slot)
            elif c[0] == "reload":
                self.start_reload(p)
            elif c[0] == "use":  # E：撿起（或交換）最近的槍
                g = self.nearest_gun(p, PICKUP_R + 12)
                if g:
                    self.pickup(p, g)
            elif c[0] == "drop" and p.slot in ("primary", "pistol"):  # G：把手上的槍丟出去
                self.drop_gun(p, p.slot, throw=True)
            elif c[0] == "wheel":
                avail = [sl for sl in SLOTS if sl in p.guns or p.nades.get(sl, 0) > 0]
                i = avail.index(p.slot) if p.slot in avail else 0
                self.switch(p, avail[(i - int(c[1])) % len(avail)])
        mx, my = inp.get("mx", p.x + 1), inp.get("my", p.y)
        p.angle = math.atan2(my - p.y, mx - p.x)
        dx = inp.get("d", 0) - inp.get("a", 0)
        dy = inp.get("s", 0) - inp.get("w", 0)
        walking = inp.get("sh", 0)
        p.walk = bool(walking)
        speed = (p.weapon or WEAPONS["pistol"])["speed"] * (0.5 if walking else 1)
        target = 0.0
        if dx or dy:
            target = 0.4 if walking else 1.0
        if inp.get("rnd") == self.round and "px" in inp:
            # 加入者在自己電腦上先算好移動（沒有網路延遲），主機只做合理性檢查
            nx, ny = inp["px"], inp["py"]
            if math.hypot(nx - p.x, ny - p.y) < 120 and not self.blocked(nx, ny):
                p.x, p.y = nx, ny
        elif dx or dy:
            n = math.hypot(dx, dy)
            self.move_unit(p, dx / n * speed * dt, dy / n * speed * dt)
        p.moving += (target - p.moving) * min(1.0, dt * 10)

        if p.slot in COOK_NADES:  # 閃光彈、HE：按下拉環開始倒數，放開才丟
            fuse = FLASH_FUSE if p.slot == "flash" else HE_FUSE
            if p.cook is None:
                if inp.get("click") and p.cd <= 0 and p.nades[p.slot] > 0:
                    p.cook = 0.0
                    self.ev("snd", "click", round(p.x), round(p.y))
            else:
                p.cook += dt
                if p.cook >= fuse - 0.02:  # 按太久：在手上爆開
                    self.throw(p, p.slot, p.x, p.y, age=fuse, drop=True)
                    self.after_throw(p)
                elif not inp.get("held"):
                    self.throw(p, p.slot, mx, my, age=p.cook)
                    self.after_throw(p)
        elif p.slot in NADES:
            if inp.get("click") and p.cd <= 0:
                self.throw(p, p.slot, mx, my)
                self.after_throw(p)
        else:
            w = p.weapon
            if (w["auto"] and inp.get("held")) or inp.get("click"):
                self.try_fire(p)


    # ---------------- 地上的槍
    def drop_gun(self, u, slot, throw=False):
        key = u.guns.get(slot)
        if not key or key == "pistol":  # USP-S 不掉
            return
        x, y = u.x, u.y
        if throw:  # 丟到前方一點，撞牆就近一點
            for d in (60, 40, 20):
                tx, ty = u.x + math.cos(u.angle) * d, u.y + math.sin(u.angle) * d
                if not self.blocked(tx, ty):
                    x, y = tx, ty
                    break
        self.ground.append(GroundGun(self.next_id, key, x, y, u.mag.get(slot, 0), u.res.get(slot, 0), u.uid))
        self.next_id += 1
        if slot == "primary":
            del u.guns["primary"]
            if u.slot == "primary":
                u.slot, u.reload_t = "pistol", 0.0
        else:
            u.set_pistol("pistol")  # 丟掉 Deagle 換回 USP-S
            if u.slot == "pistol":
                u.reload_t = 0.0
        self.ev("snd", "click", round(x), round(y))

    def nearest_gun(self, u, rad, primary_only=False):
        best, bd = None, rad
        for g in self.ground:
            if primary_only and g.key not in PRIMARIES:
                continue
            d = math.hypot(g.x - u.x, g.y - u.y)
            if d < bd:
                best, bd = g, d
        return best

    def pickup(self, u, g):
        slot = "primary" if g.key in PRIMARIES else "pistol"
        if slot in u.guns and u.guns[slot] != "pistol":  # 已經有了：自己的槍掉在原地（交換）
            self.drop_gun(u, slot)
        u.guns[slot] = g.key
        u.mag[slot], u.res[slot] = g.mag, g.res
        u.last_slot, u.slot = u.slot, slot
        u.cook, u.reload_t, u.cd = None, 0.0, 0.3
        self.ground.remove(g)
        self.ev("snd", "click", round(u.x), round(u.y))

    def update_ground(self, dt):
        for g in self.ground:
            g.t += dt
        for u in self.units:  # 沒有主武器的玩家走過步槍會自動撿起來（剛自己丟的 1 秒內不會）
            if u.alive and not u.bot and "primary" not in u.guns:
                g = self.nearest_gun(u, PICKUP_R, primary_only=True)
                if g and not (g.owner == u.uid and g.t < 1.0):
                    self.pickup(u, g)

    def after_throw(self, p):
        p.cook = None
        if p.nades[p.slot] <= 0:
            p.slot = "primary" if "primary" in p.guns else "pistol"
        p.cd = 0.5

    def separate(self):
        alive = [u for u in self.units if u.alive]
        for i, a in enumerate(alive):
            for b in alive[i + 1:]:
                dx, dy = b.x - a.x, b.y - a.y
                d = math.hypot(dx, dy)
                if 0 < d < R * 2:
                    push = (R * 2 - d) / 2
                    self.move_unit(a, -dx / d * push, -dy / d * push)
                    self.move_unit(b, dx / d * push, dy / d * push)

    # ---------------- 主更新
    def update(self, dt, inputs):
        if self.state == "buy":
            for uid, inp in inputs.items():
                if not inp or uid not in self.humans:
                    continue
                for c in inp.get("cmds", []):
                    if c[0] == "buy":
                        self.buy(uid, c[1])
                    elif c[0] == "sell":
                        self.sell(uid, c[1])
                if inp.get("pick") == "ready":
                    self.picks[uid] = True
            if self.humans and all(h in self.picks for h in self.humans):
                self.start_round()
            return
        if self.state not in ("live", "end"):
            return
        if self.state == "end":
            if self.slow > 0:  # 最後一擊慢動作：世界以較慢速度繼續跑，但不能再開槍
                sdt = dt * SLOWMO_SCALE
                self.slow = max(0.0, self.slow - dt)
                self.update_world(sdt)
                for u in self.units:
                    if u.alive and not u.bot:
                        inp = inputs.get(u.uid)
                        self.update_human(u, dict(inp, click=False, held=0) if inp else None, sdt)
                self.update_nades(sdt)
                self.separate()
            else:  # 自由時間：可以走、開槍、撿槍（擊殺照算，但不影響比分），NPC 也照樣行動
                self.update_world(dt)
                for u in self.units:
                    if u.alive:
                        if u.bot:
                            self.update_bot(u, dt)
                        else:
                            self.update_human(u, inputs.get(u.uid), dt)
                self.separate()
                self.footsteps()
                self.update_nades(dt)
                self.update_ground(dt)
            self.end_t -= dt
            if self.end_t <= 0:
                self.state = "over" if max(self.score) >= WIN_ROUNDS else "buy"
                if self.state == "buy":
                    self.carry_over()
            return
        self.update_world(dt)
        if self.freeze > 0:  # 回合開始凍結：只能轉頭瞄準，不能移動/開槍，NPC 不動，回合時間不走
            self.freeze = max(0.0, self.freeze - dt)
            for u in self.units:
                if u.alive and not u.bot:
                    self.tick_unit(u, dt)
                    inp = inputs.get(u.uid)
                    if inp and "mx" in inp:
                        u.angle = math.atan2(inp["my"] - u.y, inp["mx"] - u.x)
                    u.moving = 0.0
            return
        self.timer -= dt
        for u in self.units:
            if u.alive:
                if u.bot:
                    self.update_bot(u, dt)
                else:
                    self.update_human(u, inputs.get(u.uid), dt)
        self.separate()
        self.footsteps()
        self.update_nades(dt)
        self.update_ground(dt)
        self.check_end()

    def footsteps(self):
        """跑步每走 STEP_DIST 就踩一步（送 fs 事件給玩家端畫提示）；按住 Shift 靜步走不會。"""
        for u in self.units:
            d = math.hypot(u.x - u.lx, u.y - u.ly)
            if u.alive and not u.walk and d < 60:  # d 太大是回合開始傳送，不算
                u.step += d
                if u.step >= STEP_DIST:
                    u.step -= STEP_DIST
                    self.ev("fs", round(u.x), round(u.y), u.uid, u.team)
            u.lx, u.ly = u.x, u.y

    def snapshot(self, connected):
        nxt = self.round if self.state in ("live", "end") else self.round + 1
        snap = {
            "st": self.state, "mode": self.mode, "diff": self.diff, "round": self.round, "map": self.map_id, "ver": GAME_VERSION,
            "timer": round(self.timer, 2), "score": self.score, "rw": self.rw, "reason": self.reason,
            "freeze": round(self.freeze, 3), "slow": round(self.slow, 3), "end_t": round(self.end_t, 3),
            "humans": self.humans, "picks": list(self.picks), "stats": [[round(x) for x in st] for st in self.stats], "names": self.names,
            "side": [self.human_team(0, nxt), self.human_team(1, nxt)], "conn": connected, "notice": self.notice,
            "u": [u.ser() for u in self.units],
            "eco": self.economy_snapshot(), "half": HALF_ROUNDS,
            "gw": [[g.id, g.key, round(g.x), round(g.y)] for g in getattr(self, "ground", [])],
            "n": [[n.kind, round(n.x), round(n.y)] for n in self.nades],
            "sm": [[s.id, s.x, s.y, round(s.age, 2)] for s in self.smokes],
            "fi": [[f.id, f.x, f.y, round(f.age, 2)] for f in self.fires],
            "feed": [[f[0], f[1], f[2], f[3], f[4], round(f[5], 1)] for f in self.feed],
            "ev": self.events,
        }
        self.events = []
        return snap

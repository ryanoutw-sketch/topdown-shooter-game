"""
經濟系統（主機端）：金錢、買槍／退款、擊殺與勝敗獎金、連敗補償、助攻、誤傷懲罰、
存活保留裝備、半場換邊重設。所有金額都在 config.py 的「經濟」區塊。
"""
import random

from config import (WEAPONS, NADES, NADE_NAMES, PRIMARIES, START_MONEY, MAX_MONEY, PRICES, KILL_REWARD,
                    COOP_KILL_SCALE, WIN_REWARD, COOP_WIN_REWARD, LOSS_BONUS, ASSIST_REWARD, ASSIST_DMG,
                    TEAM_DMG_PENALTY, TEAMKILL_PENALTY, ARMOR_ABSORB, ARMOR_WEAR, HALF_ROUNDS)
from units import Unit

# 傷害來源的名字 → 武器代號（算擊殺獎金用）
KEY_BY_NAME = {w["name"]: k for k, w in WEAPONS.items()}
KEY_BY_NAME.update({NADE_NAMES["he"]: "he", "HE Grenade": "he", "Molotov": "molotov"})


def default_kit():
    """陣亡或手槍局的裝備：只有 USP-S。"""
    return {"primary": None, "pistol": "pistol", "nades": {k: 0 for k in NADES}, "armor": 0}


class EconomyMixin:
    def ensure_economy_account(self, uid):
        """為合作模式的 NPC 建立帳戶，跨回合保留既有餘額。"""
        if uid in self.money:
            return
        self.money[uid] = START_MONEY
        self.loss[uid] = 0
        self.kit[uid] = default_kit()
        self.hist[uid] = []
        self.earn[uid] = []

    def economy_participants(self):
        if self.mode == "coop":
            return list(self.humans) + [u.uid for u in self.units if u.bot]
        return self.participants()

    def reset_economy(self):
        uids = (0, 1, 2, 3)  # 最多 4 位玩家（2v2 的補位 NPC 也用這些編號，一樣有錢）
        self.money = {u: START_MONEY for u in uids}
        self.loss = {u: 0 for u in uids}        # 連敗次數（決定連敗補償）
        self.kit = {u: default_kit() for u in uids}
        self.hist = {u: [] for u in uids}       # 這次買槍階段買了什麼（可以退款）
        self.earn = {u: [] for u in uids}       # 上一回合的收入明細（買槍畫面顯示）
        self.ff_pen = set()                     # 這回合已經扣過誤傷的 (攻擊者, 受害者)
        self.halftime = False

    # ---------------- 金錢
    def give(self, uid, amt, label):
        if uid not in self.money or not amt:
            return
        self.money[uid] = max(0, min(MAX_MONEY, self.money[uid] + int(amt)))
        self.earn[uid].append([label, int(amt)])
        self.ev("cash", uid, int(amt), label)

    # ---------------- 買槍階段
    def buy(self, uid, item):
        kit, price = self.kit[uid], PRICES.get(item)
        if price is None or self.money[uid] < price:
            return
        if item in PRIMARIES:
            if kit["primary"] == item:
                return
            prev, kit["primary"] = kit["primary"], item
        elif item == "deagle":
            if kit["pistol"] == "deagle":
                return
            prev, kit["pistol"] = kit["pistol"], "deagle"
        elif item == "armor":
            if kit["armor"] >= 100:
                return
            prev, kit["armor"] = kit["armor"], 100
        elif item in NADES:
            if kit["nades"][item] >= 1:
                return
            prev, kit["nades"][item] = kit["nades"][item], 1
        else:
            return
        self.money[uid] -= price
        self.hist[uid].append([item, price, prev])

    def sell(self, uid, item):
        """退掉這次買槍階段買的東西（全額退錢、恢復原本的裝備）。"""
        kit = self.kit[uid]
        for i in range(len(self.hist[uid]) - 1, -1, -1):
            it, price, prev = self.hist[uid][i]
            if it != item:
                continue
            if item in PRIMARIES:
                if kit["primary"] != item:
                    return
                kit["primary"] = prev
            elif item == "deagle":
                kit["pistol"] = prev
            elif item == "armor":
                kit["armor"] = prev
            else:
                kit["nades"][item] = prev
            self.money[uid] += price
            del self.hist[uid][i]
            return

    def spawn_human(self, uid, x, y, team):
        kit = self.kit[uid]
        u = Unit(uid, x, y, team, kit["primary"], False, self.names[uid])
        u.set_pistol(kit["pistol"])
        u.nades = dict(kit["nades"])
        u.armor = float(kit["armor"])
        return u

    def spawn_coop_bot(self, uid, x, y, name):
        self.ensure_economy_account(uid)
        self.bot_buy(uid)
        kit = self.kit[uid]
        u = Unit(uid, x, y, "T", kit["primary"], True, name)
        u.set_pistol(kit["pistol"])
        u.nades = dict(kit["nades"])
        u.armor = float(kit["armor"])
        return u

    def round_start_economy(self):
        self.hist = {u: [] for u in self.hist}
        self.earn = {u: [] for u in self.earn}
        self.ff_pen = set()
        self.halftime = False

    # ---------------- 回合中
    def armor_hit(self, v, dmg):
        if v.armor <= 0:
            return dmg
        v.armor = max(0.0, v.armor - dmg * ARMOR_WEAR)
        return dmg * (1 - ARMOR_ABSORB)

    def track_damage(self, v, dmg, a):
        if not a or a.uid not in self.money or a is v or not v.alive:  # 只算玩家（含 2v2 補位 NPC）
            return
        v.dmg_by[a.uid] = v.dmg_by.get(a.uid, 0) + dmg
        if a.team == v.team and v.uid in self.money and (a.uid, v.uid) not in self.ff_pen:  # 誤傷隊友
            self.ff_pen.add((a.uid, v.uid))
            self.give(a.uid, -TEAM_DMG_PENALTY, "Team damage")

    def kill_rewards(self, v, a, wname):
        if not a or a.uid not in self.money or a is v:
            return
        if a.team == v.team:
            if v.uid in self.money:
                self.give(a.uid, -TEAMKILL_PENALTY, "Teamkill")
            return
        amt = KILL_REWARD.get(KEY_BY_NAME.get(wname, ""), 300)
        if self.mode == "coop" and not a.bot:
            amt *= COOP_KILL_SCALE
        self.give(a.uid, amt, f"Kill ({wname})")
        for uid, d in v.dmg_by.items():  # 助攻：同隊、打了夠多傷害但不是自己殺的
            if self.mode == "coop":
                helper = next((u for u in self.units if u.uid == uid), None)
                same = helper is not None and helper.team == a.team
            else:
                same = self.mode != "team" or self.team_of(uid) == self.team_of(a.uid)
            if uid != a.uid and uid in self.money and d >= ASSIST_DMG and same:
                self.give(uid, ASSIST_REWARD, "Assist")

    # ---------------- 回合結束
    def round_end_rewards(self, rw):
        coop_bots = {u.uid for u in self.units if u.bot} if self.mode == "coop" else set()
        for uid in self.economy_participants():
            if self.mode == "coop":
                win = not bool(rw) if uid in coop_bots else bool(rw)
            elif self.mode == "team":
                win = self.team_of(uid) == rw  # 2v2：同隊一起拿勝利獎金或連敗補償
            else:
                win = rw == uid
            if win:
                reward = COOP_WIN_REWARD if self.mode == "coop" and uid not in coop_bots else WIN_REWARD
                self.give(uid, reward, "Round win")
                self.loss[uid] = max(0, self.loss[uid] - 1)
            else:
                self.give(uid, LOSS_BONUS[min(self.loss[uid], len(LOSS_BONUS) - 1)], "Loss bonus")
                self.loss[uid] += 1

    def carry_over(self):
        """回合結束 → 下一回合：活著的人保留身上的裝備，陣亡的只剩 USP-S；半場時全部重設。"""
        for uid in self.economy_participants():
            u = next((x for x in self.units if x.uid == uid), None)
            if u and u.alive:
                self.kit[uid] = {"primary": u.guns.get("primary"), "pistol": u.guns["pistol"],
                                 "nades": dict(u.nades), "armor": int(u.armor)}
            else:
                self.kit[uid] = default_kit()
        if self.round == HALF_ROUNDS:  # 半場：換邊、金錢與裝備重設，下一回合是手槍局
            for uid in self.money:
                self.money[uid], self.loss[uid], self.kit[uid] = START_MONEY, 0, default_kit()
            self.halftime = True
        self.hist = {u: [] for u in self.hist}

    def bot_buy(self, uid):
        """NPC 使用自己的帳戶購買裝備。"""
        kit = self.kit[uid]
        m = lambda: self.money[uid]
        if not kit["primary"]:
            rifles = [k for k in ("ak", "m4") if m() >= PRICES[k] + PRICES["armor"]]
            if m() >= PRICES["awp"] + PRICES["armor"] + 1000 and random.random() < 0.25:
                self.buy(uid, "awp")
            elif rifles:
                self.buy(uid, random.choice(rifles))
            elif m() >= PRICES["smg"] + PRICES["armor"] and m() < 2700:
                self.buy(uid, "smg")
        if kit["armor"] < 100 and m() >= PRICES["armor"]:
            self.buy(uid, "armor")
        for n in ("he", "flash", "smoke"):
            if m() >= PRICES[n] + 200:
                self.buy(uid, n)
        self.hist[uid] = []

    def economy_snapshot(self):
        r = range(4)
        return {"m": [self.money[u] for u in r], "kit": [self.kit[u] for u in r],
                "earn": [self.earn[u] for u in r], "hist": [[h[0] for h in self.hist[u]] for u in r],
                "halftime": self.halftime}

"""
主機端的遊戲物件：角色（玩家與 NPC 共用）與飛行中的投擲物。
"""
import math

from config import WEAPONS, REGEN_DELAY


class Unit:
    def __init__(self, uid, x, y, team, primary, bot, name):
        self.uid, self.x, self.y, self.team, self.bot, self.name = uid, x, y, team, bot, name
        self.lx, self.ly, self.step, self.walk = x, y, 0.0, False  # 腳步：上一幀位置、累積距離、是否靜步
        self.hp = 100.0
        self.alive = True
        self.angle = math.pi / 2 if team == "CT" else -math.pi / 2
        self.guns = {"pistol": "pistol"}  # 沒買主武器時只有手槍
        if primary:
            self.guns["primary"] = primary
        self.armor = 0.0  # 防彈衣耐久（0–100）
        self.dmg_by = {}  # 誰打了我多少傷害（算助攻）
        self.mag = {k: WEAPONS[w]["mag"] for k, w in self.guns.items()}
        self.res = {k: WEAPONS[w]["res"] for k, w in self.guns.items()}
        self.nades = {"he": 1, "smoke": 1, "molotov": 1, "flash": 1}
        self.flash = 0.0  # 被閃光彈致盲的剩餘秒數
        self.cook = None  # 正在預熱的投擲物已經倒數幾秒（None = 沒在預熱）
        self.slot, self.last_slot = ("primary" if primary else "pistol"), "pistol"
        self.cd = self.reload_t = self.recoil = self.moving = 0.0
        self.since_hit = 99.0
        # NPC 用
        self.path, self.goal_tile, self.repath = [], None, 0.0
        self.route, self.react, self.lost_t = [], None, 99.0
        self.last_known = self.heard = self.hunt = None
        self.heard_from = None  # 目前在追的腳步是誰；None 表示槍聲或還沒聽到
        self.engage = 0.0  # NPC 盯著目標多久了（越久越準）
        self.hunt_t = self.strafe_t = self.pause = self.stuck_t = self.nade_cd = 0.0
        self.strafe_dir, self.burst, self.burst_len = 0, 0, 5

    @property
    def weapon(self):
        return WEAPONS[self.guns[self.slot]] if self.slot in self.guns else None

    @property
    def primary(self):
        return self.guns.get("primary")

    def set_pistol(self, key):
        self.guns["pistol"] = key
        self.mag["pistol"], self.res["pistol"] = WEAPONS[key]["mag"], WEAPONS[key]["res"]

    def ser(self):
        w = self.weapon
        return [self.uid, self.name, self.team, int(self.bot), round(self.x, 1), round(self.y, 1),
                round(self.angle, 3), round(self.hp, 1), int(self.alive), self.guns.get("primary", ""), self.slot,
                self.mag.get(self.slot, 0), self.res.get(self.slot, 0),
                round(self.reload_t / w["reload"], 2) if (w and self.reload_t > 0) else 0,
                self.nades["he"], self.nades["smoke"], self.nades["molotov"],
                round(self.moving, 2), round(self.recoil, 3),
                int(not self.bot and self.since_hit > REGEN_DELAY and self.hp < 100),
                self.nades["flash"], round(self.flash, 2), self.guns["pistol"], int(self.armor),
                -1 if self.cook is None else round(self.cook, 2)]


class Nade:
    def __init__(self, kind, x, y, vx, vy, owner):
        self.kind, self.x, self.y, self.vx, self.vy, self.owner = kind, x, y, vx, vy, owner
        self.age = 0.0
        self.done = False


class GroundGun:
    """掉在地上的槍：保留原本剩的子彈。owner/t 用來避免剛丟出去又被自己自動撿回來。"""
    def __init__(self, gid, key, x, y, mag, res, owner):
        self.id, self.key, self.x, self.y, self.mag, self.res, self.owner = gid, key, x, y, mag, res, owner
        self.t = 0.0

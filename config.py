"""
所有可以調整的遊戲參數都在這裡：畫面、回合、武器數值、NPC 難度、回血、視野、顏色。
想平衡遊戲（例如改某把槍的傷害或視野）只要改這個檔案。
"""

SW, SH = 1280, 720
WINDOW_SIZE = (SW, SH)
FPS = 60
PORT = 5555
LOBBY_BROADCAST_PORT = 5556
LOBBY_BROADCAST_INTERVAL = 1.0
LOBBY_ROOM_TIMEOUT = 3.5
LOBBY_MAX_PLAYERS = 4
TILE = 40
MW, MH = 50, 38
ROUND_TIME = 115
WIN_ROUNDS = 8       # 先贏 8 回合獲勝
HALF_ROUNDS = 7      # 打完第 7 回合換邊（對戰），雙方金錢重設、再打一次手槍局
R = 13  # 角色半徑

# 遊戲版本：兩台電腦版本不同時，大廳會警告（改了連線內容或新增地圖時請更新）
GAME_VERSION = "2026.12-2v2"

# ---------------- 動畫
INTRO_TIME = 3.4      # 開啟遊戲的標題動畫（任意鍵可跳過）
IRIS_TIME = 0.6       # 畫面切換的圓形收合轉場
FREEZE_TIME = 3.0     # 回合開始凍結時間：倒數 3-2-1，所有人不能移動、不能開槍（主機計時，兩端同步）
SLOWMO_TIME = 1.0     # 回合結束時最後一擊的慢動作長度（現實秒數）
SLOWMO_SCALE = 0.3    # 慢動作速度倍率
END_TIME = 6.5        # 回合結束總長：慢動作約 1 秒，之後約 5 秒自由時間（可以走、開槍、撿槍），最後轉場
PICKUP_R = 34         # 離地上的槍多近可以撿（px）

# ---------------- 武器
WEAPONS = {
    "pistol": dict(name="USP-S Pistol", dmg=34, rate=0.17, mag=12, res=48, reload=1.6, spread=0.012,
                   move=0.25, recoil=0.03, speed=245, pellets=1, range=1400, auto=False, snd="shot", length=14, view=520),
    "deagle": dict(name="Desert Eagle", dmg=63, rate=0.27, mag=7, res=35, reload=2.2, spread=0.016,
                   move=0.50, recoil=0.07, speed=230, pellets=1, range=1800, auto=False, snd="shot", length=16, view=560),
    "smg": dict(name="MP7 SMG", dmg=24, rate=0.075, mag=30, res=120, reload=2.0, spread=0.03,
                move=0.175, recoil=0.012, speed=238, pellets=1, range=1200, auto=True, snd="shot", length=18, view=500),
    "m4": dict(name="M4A4 Rifle", dmg=32, rate=0.092, mag=30, res=90, reload=2.4, spread=0.007,
               move=0.50, recoil=0.017, speed=218, pellets=1, range=2200, auto=True, snd="rifle", length=22, view=640),
    "ak": dict(name="AK-47 Rifle", dmg=38, rate=0.1, mag=30, res=90, reload=2.5, spread=0.009,
               move=0.6, recoil=0.025, speed=212, pellets=1, range=2200, auto=True, snd="rifle", length=22, view=620),
    "shotgun": dict(name="Nova Shotgun", dmg=17, rate=0.85, mag=8, res=32, reload=2.8, spread=0.10,
                    move=0.15, recoil=0.0, speed=222, pellets=9, range=650, auto=False, snd="shotgun", length=20, view=440),
    "awp": dict(name="AWP Sniper", dmg=500, rate=1.45, mag=5, res=30, reload=3.6, spread=0.0015,
                move=1.4, recoil=0.0, speed=185, pellets=1, range=2800, auto=False, snd="awp", length=28, view=840),
}
PRIMARIES = ["smg", "m4", "ak", "shotgun", "awp"]
NADES = ("he", "smoke", "molotov", "flash")
NADE_NAMES = {"he": "HE Grenade", "smoke": "Smoke Grenade", "molotov": "Molotov", "flash": "Flashbang"}
SLOTS = ["primary", "pistol", "he", "smoke", "molotov", "flash"]

# ---------------- 經濟（類似 CS：擊殺、勝敗拿錢，買槍、副武器、防彈衣、投擲物）
START_MONEY = 800     # 第 1 回合與換邊後的手槍局起始金錢
MAX_MONEY = 10000
PRICES = {"smg": 1500, "m4": 3100, "ak": 2700, "shotgun": 1050, "awp": 4750,
          "deagle": 700, "armor": 650, "he": 300, "smoke": 300, "molotov": 400, "flash": 200}
ITEM_NAMES = {"deagle": "Desert Eagle", "armor": "Kevlar Vest", "pistol": "USP-S Pistol"}
KILL_REWARD = {"pistol": 300, "deagle": 300, "smg": 600, "shotgun": 900, "ak": 300, "m4": 300, "awp": 100,
               "he": 300, "molotov": 300}
COOP_KILL_SCALE = 0.5            # 合作模式殺 NPC 只拿一半（一回合會殺很多隻）
WIN_REWARD = 3250
COOP_WIN_REWARD = 2500
LOSS_BONUS = (1400, 1900, 2400, 2900, 3400)  # 連輸第 1、2、3… 場的補償；贏一場降一級
ASSIST_REWARD, ASSIST_DMG = 100, 40          # 合作：對隊友殺死的敵人打出 40 以上傷害
TEAM_DMG_PENALTY = 300           # 合作：誤傷隊友（每回合每位隊友只扣一次）
TEAMKILL_PENALTY = 300           # 合作：殺死隊友再扣
ARMOR_ABSORB = 0.30              # 防彈衣：受到傷害 −30%
ARMOR_WEAR = 0.5                 # 每受到 1 點傷害，防彈衣耐久 −0.5（滿是 100）

# 腳步：玩家畫面上的方向弧／小地圖聲納圈，以及 NPC 用來找人的聽覺（穿牆也聽得到）
FOOTSTEP_HINT = True
STEP_DIST = 80        # 跑步每走幾 px 算踩一步（按住 Shift 靜步走不會產生腳步）
STEP_HEAR = 700       # 多遠以內聽得到敵人腳步（玩家提示與 NPC 共用）
STEP_JITTER = 25      # 聽到的位置有隨機偏移（大概方向，不是透視）
STEP_HOLD = 0.8       # 最後一步之後，提示還保持全亮幾秒
STEP_FADE = 1.5       # 之後花幾秒慢慢淡掉
STEP_COLOR = (239, 159, 39)

# 閃光彈：引爆時間、影響半徑、最長致盲秒數（全白 FLASH_WHITE 秒後才開始淡出）
FLASH_FUSE = 1.5
HE_FUSE = 1.6
COOK_NADES = ("flash", "he")   # 按住左鍵可以預熱（拉環後引信就開始算），放開才丟；按太久會在手上爆開
NADE_DECEL = {"flash": 900}    # 投擲物每秒減速多少（沒列的是 500）；閃光彈飛得比較快，比較快到達目標
NADE_BOUNCE = {"flash": 0.65}  # 撞牆後保留多少速度（沒列的是 0.45）；閃光彈比較能彈牆繞過轉角
FLASH_RAD = 900
FLASH_MAX = 3.4
FLASH_WHITE = 1.4
FLASH_GHOST = 55     # 殘影濃淡（0 = 沒有殘影，255 = 完全看得清楚）

DIFFS = {
    1: dict(name="Easy", bots=3, react=(0.8, 1.3), err=0.09, turn=3.5, burst=(2, 4)),
    2: dict(name="Normal", bots=5, react=(0.5, 0.85), err=0.06, turn=5.0, burst=(3, 5)),
    3: dict(name="Hard", bots=5, react=(0.3, 0.55), err=0.035, turn=7.5, burst=(4, 6)),
}
# 合作模式 NPC 減弱：傷害倍率、反應時間倍率、額外瞄準誤差、轉身速度倍率
COOP_BOT = dict(dmg=0.55, react=1.6, err=0.03, turn=0.7)

# NPC 也有戰爭迷霧：跟玩家一樣，只看得到自己手上武器的視野圓內、沒被牆／箱子／煙霧擋住的人
# NPC 剛發現你時瞄不準：一開始多 BOT_SETTLE[0] 的散布，BOT_SETTLE[1] 秒內慢慢瞄準
BOT_SETTLE = (0.07, 1.2)

# 回血：受傷後 REGEN_DELAY 秒開始回，每秒 REGEN_RATE。
# 規則：回血速度必須低於任何一把槍的 DPS（最低的是 AWP ≈ 79/秒；合作模式 NPC 打 55% 也有 ≈ 43/秒）
MIN_GUN_DPS = min(w["dmg"] * w["pellets"] / w["rate"] for w in WEAPONS.values())
REGEN_DELAY = 4.0
REGEN_RATE = 6.0
assert REGEN_RATE < MIN_GUN_DPS * COOP_BOT["dmg"], "Regen must stay below every gun's DPS"

# 視野：畫面縮小顯示更大範圍；戰爭迷霧是圍著玩家的圓，圓外全黑
ZOOM = 0.75
VW, VH = int(SW / ZOOM), int(SH / ZOOM)
# 視野圓半徑由手上的槍決定（WEAPONS 的 view）；拿投擲物時用主武器的視野。圓內的敵人仍會被牆擋住
FOG_EDGE = 0        # 圓邊緣的漸層寬度（0 = 硬邊、不使用漸層）
DARK_ALPHA = 245
TEAM_NAMES = {"CT": "Defenders", "T": "Attackers"}

BOT_NAMES = ["Gus", "Kilo", "Raven", "Vex", "Bishop", "Nomad", "Sable"]
COOP_BOT_UID_START = 10  # 與玩家及 2v2 補位編號分開
MODE_NAMES = {"coop": "Co-op vs NPCs", "pvp": "Versus 1v1", "team": "2v2 Teams"}

CT_COL = (80, 140, 235)
T_COL = (225, 140, 55)

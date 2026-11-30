"""
畫面總管 View：視角（鏡頭跟隨）、可見判定、戰爭迷霧的圓形遮罩。
實際的繪圖分在三個檔案：
  view_world.py  地圖上的東西（角色、火、煙、彈道、迷霧）
  view_hud.py    HUD（血量、彈藥、比分、小地圖、擊殺紀錄、準心）
  view_menus.py  大廳、選槍、結算畫面
"""
import math
import random

import pygame

from config import SW, SH, MW, MH, TILE, ZOOM, VW, VH, FOOTSTEP_HINT, STEP_HEAR, STEP_HOLD, STEP_FADE
from utils import font, text_surface, view_r, fit_width
from view_hud import HudMixin
from view_menus import MenuMixin
from view_world import WorldDrawMixin


class View(WorldDrawMixin, HudMixin, MenuMixin):
    def __init__(self, screen):
        self.s = screen
        # The fog mask is built from pygame masks instead of BLEND_RGBA_MIN.
        # The latter can make the transparent vision hole disappear on some
        # macOS SDL compositing paths, leaving the whole screen black.
        self.dark = pygame.Surface((SW, SH), pygame.SRCALPHA, 32)
        self.fog_r = {}  # 每個視野來源目前顯示的半徑（切槍時平滑變化）
        self.pan_k = 1.0  # 回合開始鏡頭平移進度（anim.py 設定；1 = 正常跟隨）
        self.red = pygame.Surface((SW, SH), pygame.SRCALPHA)
        self.f_s, self.f_m, self.f_l, self.f_xl = font(18), font(24, True), font(40, True), font(64, True)
        self.cam = (0.0, 0.0)

    def text(self, t, f, col, pos, anchor="topleft", shadow=True, max_w=SW - 24):
        """畫文字；超過 max_w 會自動縮小（Mac 等其他電腦的字型比較寬時不會超出框）。"""
        img = fit_width(text_surface(f, t, col), max_w)
        r = img.get_rect(**{anchor: pos})
        if shadow:
            sh = fit_width(text_surface(f, t, (0, 0, 0)), max_w)
            self.s.blit(sh, r.move(2, 2), special_flags=pygame.BLEND_ALPHA_SDL2)
        self.s.blit(img, r, special_flags=pygame.BLEND_ALPHA_SDL2)
        return r

    # ---------------- 視角 / 視野
    @staticmethod
    def my_team(w, me):
        return w.s["side"][me]

    def camera(self, w, me, mouse, fx):
        u = w.unit(me)
        team = self.my_team(w, me)
        aim = bool(u and u.alive)
        focus = u if aim else None
        if not focus:
            mates = [o for o in w.units if o.alive and not o.bot and o.team == team and o.uid != me]
            focus = mates[0] if mates else u
        fxp, fyp = (focus.x, focus.y) if focus else (MW * TILE / 2, MH * TILE / 2)
        cx = fxp - VW / 2 + ((mouse[0] - SW / 2) / ZOOM * 0.35 if aim else 0)
        cy = fyp - VH / 2 + ((mouse[1] - SH / 2) / ZOOM * 0.35 if aim else 0)
        cx = max(0, min(MW * TILE - VW, cx))
        cy = max(0, min(MH * TILE - VH, cy))
        if self.pan_k < 1:  # 回合開始：鏡頭從地圖另一端（敵方那邊）掃過來
            c0x = (MW * TILE - VW) - cx
            c0y = (MH * TILE - VH) - cy
            cx = c0x + (cx - c0x) * self.pan_k
            cy = c0y + (cy - c0y) * self.pan_k
        if fx.shake > 0:
            cx += random.uniform(-fx.shake, fx.shake)
            cy += random.uniform(-fx.shake, fx.shake)
        self.cam = (cx, cy)
        return focus

    def viewers(self, w, me):
        if w.unit(me) is None:
            return None  # 觀戰者看得到全部
        team = self.my_team(w, me)
        vs = [o for o in w.units if o.alive and not o.bot and o.team == team]
        return vs or None
    def step_hints(self, w, fx, me):
        """要提示的敵人腳步：[(x, y, 亮度 0~1, 距離上一步幾秒)]。只顯示敵人、聽得到範圍內、現在看不到那個人的。"""
        p = w.unit(me)
        if not FOOTSTEP_HINT or not p or not p.alive or not fx.steps:
            return []
        team = self.my_team(w, me)
        vs = self.viewers(w, me)
        out = []
        for uid, (x, y, _, _, t, since) in fx.steps.items():
            if t == team or math.hypot(x - p.x, y - p.y) > STEP_HEAR:
                continue
            u = w.unit(uid)
            if u is None or not u.alive or self.can_see(w, vs, u, team):
                continue  # 已經死了，或已經看得到人了，不用提示
            k = 1.0 if since < STEP_HOLD else 1 - (since - STEP_HOLD) / STEP_FADE  # 有聲音全亮，沒聲音後慢慢淡
            out.append((x, y, max(0.0, k), since))
        return out

    @staticmethod
    def can_see(w, vs, u, team):
        return vs is None or u.team == team or any(
            math.hypot(u.x - v.x, u.y - v.y) < view_r(v) and w.los(v.x, v.y, u.x, u.y) for v in vs)

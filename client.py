"""
兩端共用的「畫面 + 本機輸入」：
pygame 初始化、讀鍵盤滑鼠、把輸入打包送給主機、套用快照、
加入者的本機移動預測與其他角色平滑、選槍後防誤射，以及呼叫 anim.py 播放動畫。
"""
import math

import pygame

from anim import Animator
from client_fx import FX
from client_world import World
from config import SW, SH, WINDOW_SIZE, PORT, ZOOM, VW, VH, WEAPONS, PRIMARIES, SLOTS, SLOWMO_SCALE
from sounds import synth_sounds
from view import View


class Display:
    """固定邏輯畫布與可切換的實際視窗。"""

    def __init__(self, fullscreen=False):
        self.fullscreen = fullscreen
        self.window_size = WINDOW_SIZE
        self.screen = self._open()
        self.canvas = pygame.Surface((SW, SH)).convert()

    def _open(self):
        if self.fullscreen:
            return pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        return pygame.display.set_mode(self.window_size, pygame.RESIZABLE)

    def set_fullscreen(self, enabled: bool):
        if enabled == self.fullscreen:
            return
        if not self.fullscreen:
            self.window_size = pygame.display.get_surface().get_size()
        self.fullscreen = enabled
        self.screen = self._open()

    def toggle_fullscreen(self):
        self.set_fullscreen(not self.fullscreen)

    def viewport(self):
        w, h = pygame.display.get_surface().get_size()
        scale = min(w / SW, h / SH)
        width, height = max(1, round(SW * scale)), max(1, round(SH * scale))
        return pygame.Rect((w - width) // 2, (h - height) // 2, width, height)

    def to_canvas_pos(self, pos):
        r = self.viewport()
        return (max(0, min(SW, (pos[0] - r.x) * SW / r.w)),
                max(0, min(SH, (pos[1] - r.y) * SH / r.h)))

    def present(self):
        screen = pygame.display.get_surface()
        r = self.viewport()
        screen.fill((0, 0, 0))
        image = self.canvas if r.size == (SW, SH) else pygame.transform.smoothscale(self.canvas, r.size)
        screen.blit(image, r)
        pygame.display.flip()

    def events(self):
        events = pygame.event.get()
        if any(e.type == pygame.KEYDOWN and (e.key == pygame.K_F11 or
               (e.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and e.mod & pygame.KMOD_ALT)) for e in events):
            self.toggle_fullscreen()
            # 保留關閉視窗事件，丟棄切換當幀的其他輸入。
            return [e for e in events if e.type == pygame.QUIT], True
        return events, False


def setup(caption, fullscreen=False):
    pygame.mixer.pre_init(22050, -16, 2, 256)
    pygame.init()
    display = Display(fullscreen)
    pygame.display.set_caption(caption)
    pygame.key.stop_text_input()  # 關閉輸入法（注音/IME 開著時 WASD 會被吃掉或卡住）
    return display, pygame.time.Clock(), synth_sounds()


def poll(events):
    """回傳 (quit, keys_down, clicked, wheel)。"""
    quit_, keys, clicked, wheel = False, [], False, 0
    for e in events:
        if e.type == pygame.QUIT:
            quit_ = True
        elif e.type == pygame.KEYDOWN:
            keys.append(e.key)
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            clicked = True
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 3:
            keys.append(RCLICK)  # 右鍵（買槍畫面退款用），當成一個特殊按鍵傳下去
        elif e.type == pygame.MOUSEWHEEL:
            wheel += e.y
    return quit_, keys, clicked, wheel


def build_input(view, state, keys_down, clicked, wheel, mouse, rects):
    """把本機鍵鼠轉成送給主機的輸入。"""
    k = pygame.key.get_pressed()
    inp = {"w": int(k[pygame.K_w]), "a": int(k[pygame.K_a]), "s": int(k[pygame.K_s]), "d": int(k[pygame.K_d]),
           "sh": int(k[pygame.K_LSHIFT] or k[pygame.K_RSHIFT]),
           "mx": round(mouse[0] / ZOOM + view.cam[0], 1), "my": round(mouse[1] / ZOOM + view.cam[1], 1),
           "held": int(pygame.mouse.get_pressed()[0]), "click": clicked, "cmds": []}
    if state == "lobby":  # 大廳：T 換隊、點隊伍加入（2v2）
        if pygame.K_t in keys_down:
            inp["cmds"].append(["team_toggle"])
        for r, act in rects or []:
            if clicked and isinstance(act, tuple) and act[0] == "team" and r.collidepoint(mouse):
                inp["cmds"].append(["team", act[1]])
        inp["click"] = False
        return inp
    if state == "buy":  # 商店：左鍵買、右鍵退款、1–5 快速買主武器、Enter 準備
        pick = None
        for key in keys_down:
            if pygame.K_1 <= key <= pygame.K_5:
                inp["cmds"].append(["buy", PRIMARIES[key - pygame.K_1]])
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                pick = "ready"
        for r, act in rects or []:
            if not r.collidepoint(mouse):
                continue
            if act == "ready" and clicked:
                pick = "ready"
            elif act != "ready" and clicked:
                inp["cmds"].append(["buy", act])
            elif act != "ready" and RCLICK in keys_down:
                inp["cmds"].append(["sell", act])
        inp["pick"] = pick
        inp["click"] = False
    elif state in ("live", "end"):  # 回合結束的自由時間也可以操作
        for key in keys_down:
            if pygame.K_1 <= key < pygame.K_1 + len(SLOTS):
                inp["cmds"].append(["slot", SLOTS[key - pygame.K_1]])
            elif key == pygame.K_q:
                inp["cmds"].append(["last"])
            elif key == pygame.K_r:
                inp["cmds"].append(["reload"])
            elif key == pygame.K_e:
                inp["cmds"].append(["use"])   # 撿槍 / 交換
            elif key == pygame.K_g:
                inp["cmds"].append(["drop"])  # 丟槍
        if wheel:
            inp["cmds"].append(["wheel", wheel])
    return inp


RCLICK = -3  # 右鍵的特殊按鍵代號


class _Pos:
    def __init__(self, x, y):
        self.x, self.y = x, y


class Screen:
    """兩端共用的「畫面 + 本機輸入」狀態。"""

    def __init__(self, screen, sounds, me):
        pygame.key.stop_text_input()  # 進入遊戲後關閉輸入法，避免移動鍵被攔截
        self.view = View(screen)
        self.world = World()
        self.fx = FX(sounds)
        self.anim = Animator(self.view, sounds)
        self.me = me
        self.rects = []
        self.my_pick = None
        self.last_round = -1
        self.fire_lock = True  # 回合開始後要先放開左鍵一次才能開槍（避免選槍那一下被當成射擊）
        self.predict = me != 0   # 加入者才需要
        self.pred = None
        self.targets, self.disp = {}, {}

    def feed(self, snaps):
        """套用收到的所有快照（事件全部處理，畫面用最後一張）。"""
        if not snaps:
            return
        self.world.apply(snaps[-1])
        self.targets = {u.uid: (u.x, u.y) for u in self.world.units}
        S = self.world.s
        if S["round"] != self.last_round:
            self.last_round = S["round"]
            self.fx.reset()
        if S["st"] != "buy":
            self.my_pick = None
        cx, cy = self.view.cam
        listener = (cx + VW / 2, cy + VH / 2)
        for sn in snaps:
            self.fx.process(sn["ev"], self.me, listener)

    def local_motion(self, dt, inp):
        """加入者：自己的移動在本機立即計算；其他人的位置做平滑，避免封包忽快忽慢造成頓挫。"""
        w, S = self.world, self.world.s
        if not self.predict or not S:
            return
        p = w.unit(self.me)
        free = S["st"] == "live" or (S["st"] == "end" and S.get("slow", 0) <= 0)  # 回合中、或回合結束的自由時間
        if not free or not p or not p.alive:
            self.pred = None
        else:
            if self.pred is None or math.hypot(self.pred.x - p.x, self.pred.y - p.y) > 90:
                self.pred = _Pos(p.x, p.y)  # 回合開始或被主機拉回
            dx = inp["d"] - inp["a"]
            dy = inp["s"] - inp["w"]
            if S.get("freeze", 0) > 0:  # 回合開始凍結時間不能動
                dx = dy = 0
            if dx or dy:
                walking = inp["sh"]
                speed = (p.weapon or WEAPONS["pistol"])["speed"] * (0.5 if walking else 1)
                n = math.hypot(dx, dy)
                w.move_unit(self.pred, dx / n * speed * dt, dy / n * speed * dt)
            p.x, p.y = self.pred.x, self.pred.y
        kk = min(1.0, dt * 18)
        disp = {}
        for u in w.units:
            if u.uid == self.me:
                continue
            tx, ty = self.targets.get(u.uid, (u.x, u.y))
            d = self.disp.get(u.uid)
            if d and math.hypot(d[0] - tx, d[1] - ty) < 80:
                d = (d[0] + (tx - d[0]) * kk, d[1] + (ty - d[1]) * kk)
            else:
                d = (tx, ty)
            disp[u.uid] = d
            u.x, u.y = d
        self.disp = disp

    def draw(self, dt, mouse, is_host, ip="", port=PORT):
        v, w, an = self.view, self.world, self.anim
        S = w.s
        self.rects = []
        an.tick(dt)
        if an.intro_on:
            pygame.mouse.set_visible(True)
            an.draw_intro(w)
            return
        if S is None:
            v.message(["Connecting…"])
            an.draw_iris()
            return
        an.update(S)
        st = S["st"]
        pygame.mouse.set_visible(st not in ("live", "end"))
        if st == "lobby":
            self.rects = v.lobby(S, self.me, is_host, mouse, ip, port, w)
        elif st == "buy":
            self.rects = v.buy_menu(w, self.me, mouse, self.my_pick == "ready")
        elif st == "over":
            an.draw_over(S, self.me, is_host)
        else:
            self.fx.update(dt * (SLOWMO_SCALE if S.get("slow", 0) > 0 else 1.0), w.fires)
            v.pan_k = an.pan_k(S)
            focus = v.camera(w, self.me, mouse, self.fx)
            v.draw_world(w, self.fx, self.me, mouse)
            v.draw_steps(w, self.fx, self.me)
            v.draw_hud(w, self.fx, self.me, mouse, focus)
            v.draw_flash(w, self.fx, self.me)  # 被閃：整個畫面（含 HUD）蓋白
            if st == "live":
                an.draw_round_start(S, self.me)
            else:
                an.draw_end(S, self.me)
        an.draw_iris()

    def make_input(self, keys_down, clicked, wheel, mouse, dt=0.0):
        S = self.world.s
        st = S["st"] if S else "lobby"
        inp = build_input(self.view, st, keys_down, clicked, wheel, mouse,
                          self.rects if st == "buy" else None)
        if inp.get("pick"):
            self.my_pick = inp["pick"]
        if st not in ("live", "end"):
            self.fire_lock = True
        elif self.fire_lock:
            if not inp["held"]:
                self.fire_lock = False
            inp["held"], inp["click"] = 0, False
        self.local_motion(dt, inp)
        if self.pred is not None:
            inp["px"], inp["py"] = round(self.pred.x, 1), round(self.pred.y, 1)
            inp["rnd"] = S["round"]
        return inp

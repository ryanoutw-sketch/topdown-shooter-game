"""
選單畫面：大廳（模式/難度/玩家）、選槍畫面、訊息畫面。（整場結算畫面在 anim.py）
"""
import pygame

from config import (SW, SH, MW, MH, WEAPONS, PRIMARIES, DIFFS, MODE_NAMES, GAME_VERSION, PRICES,
                    START_MONEY, WIN_ROUNDS, HALF_ROUNDS, PORT, LOBBY_BROADCAST_PORT)
from map_data import MAPS, MAP_ORDER, spawn_where
from utils import team_col, my_side


class MenuMixin:
    def startup_menu(self, name, ip, focus, fullscreen, mouse, error=None):
        """啟動畫面與連線錯誤頁，回傳可點擊區域。"""
        s = self.s
        s.fill((22, 20, 18))
        gold = (230, 190, 90)
        self.text("VECTOR SIEGE", self.f_xl, gold, (SW // 2, 80), "center")
        self.text("ONLINE", self.f_m, (200, 200, 200), (SW // 2, 135), "center")
        if error:
            self.text("Connection failed", self.f_l, gold, (SW // 2, 260), "center")
            self.text(error, self.f_m, (255, 140, 110), (SW // 2, 330), "center", max_w=900)
            r = pygame.Rect(SW // 2 - 150, 410, 300, 54)
            self._startup_button(r, "Back", mouse)
            return [(r, "back")]
        fields = []
        for key, label, value, y in (("name", "Nickname", name, 220),):
            r = pygame.Rect(SW // 2 - 220, y + 25, 440, 46)
            self.text(label, self.f_s, (200, 200, 200), (r.x, y))
            pygame.draw.rect(s, (34, 36, 44), r, border_radius=8)
            pygame.draw.rect(s, gold if focus == key else (75, 75, 80), r, 2, border_radius=8)
            self.text(value, self.f_m, (240, 240, 240), (r.x + 12, r.centery), "midleft", max_w=r.w - 24)
            fields.append((r, key))
        for i, (key, label) in enumerate((("host", "Host Game"), ("join", "Join Game"),
                                          ("fullscreen", "Fullscreen: " + ("Fullscreen" if fullscreen else "Windowed")),
                                          ("quit", "Quit"))):
            r = pygame.Rect(SW // 2 - 220, 325 + i * 74, 440, 56)
            self._startup_button(r, label, mouse)
            fields.append((r, key))
        self.text("Join Game lists rooms on the same Wi-Fi / hotspot (with manual IP fallback).", self.f_s,
                  (170, 170, 170), (SW // 2, 668), "center", max_w=SW - 40)
        return fields

    def join_menu(self, rooms, ip, focus, mouse, error=None):
        """區網房間列表畫面，底部保留手動輸入 IP 備援。"""
        s = self.s
        s.fill((22, 20, 18))
        gold = (230, 190, 90)
        self.text("JOIN GAME", self.f_l, gold, (SW // 2, 46), "center")
        self.text("Rooms on the same Wi-Fi or hotspot  ·  click Join to enter", self.f_s,
                  (180, 180, 185), (SW // 2, 86), "center", max_w=SW - 80)

        acts = []
        list_x, list_y, list_w, list_h = 110, 114, SW - 220, 408
        refresh_r = pygame.Rect(list_x + list_w - 260, 66, 120, 36)
        back_r = pygame.Rect(list_x + list_w - 128, 66, 128, 36)
        self._startup_button(refresh_r, "Refresh", mouse, font=self.f_s)
        self._startup_button(back_r, "Back", mouse, font=self.f_s)
        acts.append((refresh_r, "refresh"))
        acts.append((back_r, "back"))

        panel = pygame.Rect(list_x, list_y, list_w, list_h)
        pygame.draw.rect(s, (28, 30, 36), panel, border_radius=12)
        pygame.draw.rect(s, (65, 68, 78), panel, 2, border_radius=12)

        if not rooms:
            self.text("No rooms found yet…", self.f_m, (210, 210, 215), (panel.centerx, panel.centery - 20), "center")
            self.text("Make sure the host opened a room on the same hotspot / Wi-Fi, or enter the IP below.",
                      self.f_s, (150, 150, 160), (panel.centerx, panel.centery + 18), "center", max_w=panel.w - 60)
        else:
            row_h, gap, pad = 84, 12, 18
            visible = rooms[:4]
            title_h = self.f_m.get_linesize()
            sub_h = self.f_s.get_linesize()
            line_gap = 6
            for i, room in enumerate(visible):
                ry = list_y + pad + i * (row_h + gap)
                rr = pygame.Rect(list_x + 14, ry, list_w - 28, row_h)
                pygame.draw.rect(s, (36, 39, 48), rr, border_radius=9)
                ver_ok = room.get("version") == GAME_VERSION
                full = room.get("players", 0) >= room.get("max_players", 4)
                in_lobby = room.get("status") == "lobby"
                can_join = ver_ok and not full

                border_col = (75, 78, 90) if can_join else (120, 70, 65)
                pygame.draw.rect(s, border_col, rr, 1, border_radius=9)

                mode_label = MODE_NAMES.get(room.get("mode"), room.get("mode", ""))
                map_id = room.get("map", "")
                map_label = MAPS.get(map_id, {}).get("name", map_id)
                title = f"{room.get('host_name', 'Host')}   ·   {mode_label}   ·   {map_label}"
                sub = f"{room['ip']}:{room['port']}   ·   Players {room['players']}/{room['max_players']}"
                top_y = rr.centery - (title_h + line_gap + sub_h) // 2
                title_r = self.text(title, self.f_m, (240, 240, 240), (rr.x + 18, top_y), max_w=rr.w - 300)
                sub_y = max(top_y + title_h + line_gap, title_r.bottom + line_gap)
                self.text(sub, self.f_s, (165, 168, 178), (rr.x + 18, sub_y), max_w=rr.w - 360)

                if not ver_ok:
                    badge, bcol = f"Version mismatch ({room.get('version') or 'older'})", (255, 120, 100)
                elif full:
                    badge, bcol = "Full", (255, 160, 90)
                elif in_lobby:
                    badge, bcol = "Lobby", (105, 220, 125)
                else:
                    badge, bcol = "In game", (240, 190, 90)
                btn_r = pygame.Rect(rr.right - 122, rr.centery - 19, 106, 38)
                self.text(badge, self.f_s, bcol, (btn_r.x - 16, rr.centery), "midright", max_w=210)
                if can_join:
                    self._startup_button(btn_r, "Join", mouse, font=self.f_s)
                    acts.append((btn_r, ("join_room", (room["ip"], room["port"]))))
                else:
                    pygame.draw.rect(s, (42, 42, 48), btn_r, border_radius=8)
                    pygame.draw.rect(s, (78, 78, 86), btn_r, 1, border_radius=8)
                    self.text("Join", self.f_s, (120, 120, 128), btn_r.center, "center")

        # 手動輸入 IP 備援區
        self.text("Manual Host IP (fallback)", self.f_s, (195, 195, 200), (list_x, 534))
        ip_r = pygame.Rect(list_x, 560, list_w - 220, 46)
        pygame.draw.rect(s, (34, 36, 44), ip_r, border_radius=8)
        pygame.draw.rect(s, gold if focus == "ip" else (75, 75, 80), ip_r, 2, border_radius=8)
        self.text(ip, self.f_m, (240, 240, 240), (ip_r.x + 12, ip_r.centery), "midleft", max_w=ip_r.w - 24)
        acts.append((ip_r, "ip"))

        conn_r = pygame.Rect(ip_r.right + 16, 560, 204, 46)
        self._startup_button(conn_r, "Connect", mouse, font=self.f_m)
        acts.append((conn_r, "connect"))

        if error:
            self.text(error, self.f_s, (255, 125, 100), (SW // 2, 636), "center", max_w=SW - 80)
        self.text(f"Allow TCP {PORT} and UDP {LOBBY_BROADCAST_PORT} in Windows Firewall if rooms do not appear.  ·  ESC Back",
                  self.f_s, (150, 150, 160), (SW // 2, 678), "center", max_w=SW - 60)
        return acts

    def _startup_button(self, r, label, mouse, font=None):
        pygame.draw.rect(self.s, (65, 67, 80) if r.collidepoint(mouse) else (34, 36, 44), r, border_radius=10)
        pygame.draw.rect(self.s, (180, 145, 75), r, 2, border_radius=10)
        self.text(label, font or self.f_m, (240, 240, 240), r.center, "center")

    # ---------------- 選單畫面
    def lobby(self, S, me, is_host, mouse, ip, port, w=None):
        s = self.s
        s.fill((22, 20, 18))
        self.text("VECTOR SIEGE", self.f_xl, (230, 190, 90), (SW // 2, 80), "center")
        self.text("ONLINE  ·  UP TO 4 PLAYERS", self.f_m, (220, 220, 220), (SW // 2, 135), "center")
        acts = []
        for i, m in enumerate(("coop", "pvp", "team")):
            r = pygame.Rect(SW // 2 - 410 + i * 280, 180, 260, 64)
            sel = S["mode"] == m
            pygame.draw.rect(s, (60, 66, 84) if sel else (34, 36, 44), r, border_radius=10)
            if sel:
                pygame.draw.rect(s, (230, 200, 90), r, 2, border_radius=10)
            self.text(MODE_NAMES[m], self.f_m, (240, 240, 240), r.center, "center", max_w=r.w - 16)
            acts.append((r, ("mode", m)))
        if S["mode"] == "coop":
            for i, k in enumerate((1, 2, 3)):
                d = DIFFS[k]
                r = pygame.Rect(SW // 2 - 410 + i * 280, 262, 260, 50)
                sel = S["diff"] == k
                pygame.draw.rect(s, (60, 66, 84) if sel else (34, 36, 44), r, border_radius=10)
                if sel:
                    pygame.draw.rect(s, (230, 200, 90), r, 2, border_radius=10)
                self.text(f"{k}  {d['name']}  ({d['bots']} NPCs)", self.f_s, (240, 240, 240), r.center, "center", max_w=r.w - 12)
                acts.append((r, ("diff", k)))
            self.text("Co-op NPCs are weakened (55% damage, slower reactions, worse aim) · 2 extra NPCs per extra player",
                      self.f_s, (170, 170, 170), (SW // 2, 330), "center")
        else:
            m = S.get("map", MAP_ORDER[0])
            extra = "  ·  Friendly fire ON" if S["mode"] == "team" else ""
            self.text(f"Sides swap after round {HALF_ROUNDS}: Defenders spawn {spawn_where(m, 'CT')}, Attackers spawn {spawn_where(m, 'T')}{extra}",
                      self.f_s, (170, 170, 170), (SW // 2, 287), "center")

        # ---- 地圖
        self.text("MAP", self.f_s, (170, 170, 170), (SW // 2 - 430, 372), "midright")
        cur = S.get("map", MAP_ORDER[0])
        for i, mid in enumerate(MAP_ORDER):
            r = pygame.Rect(SW // 2 - 410 + i * 280, 350, 260, 44)
            sel = cur == mid
            pygame.draw.rect(s, (60, 66, 84) if sel else (34, 36, 44), r, border_radius=10)
            if sel:
                pygame.draw.rect(s, (230, 200, 90), r, 2, border_radius=10)
            self.text(MAPS[mid]["name"], self.f_m, (240, 240, 240) if sel else (180, 180, 190), r.center, "center", max_w=r.w - 16)
            acts.append((r, ("map", mid)))
        if w is not None and getattr(w, "map_id", None) == cur:  # 目前地圖的縮圖
            thumb = pygame.transform.smoothscale(w.mini, (164, 125))   # 縮圖放在玩家列表右邊、提示文字上方
            tr = thumb.get_rect(topleft=(SW // 2 + 322, 408))
            s.blit(thumb, tr)
            pygame.draw.rect(s, (230, 200, 90), tr, 2)

        humans = S["humans"]
        if S["mode"] == "team":  # 2v2：A、B 兩隊各兩格，點隊伍名稱（或按 T）換隊，空位由 NPC 補
            for t in (0, 1):
                x0 = SW // 2 - 410 + t * 370
                hr = pygame.Rect(x0, 410, 350, 34)
                hover = hr.collidepoint(mouse)
                first = "Defenders" if t == 0 else "Attackers"
                pygame.draw.rect(s, (60, 66, 84) if hover else (40, 44, 56), hr, border_radius=8)
                pygame.draw.rect(s, team_col("CT" if t == 0 else "T"), hr, 2, border_radius=8)
                self.text(f"Team {'AB'[t]}  ·  1st half {first}", self.f_s, (240, 240, 240), hr.center, "center", max_w=330)
                acts.append((hr, ("team", t)))
                members = [u for u in sorted(humans) if (S.get("pteam") or [None] * 4)[u] == t][:2]
                for k in range(2):
                    r = pygame.Rect(x0, 452 + k * 40, 350, 34)
                    pygame.draw.rect(s, (30, 32, 40), r, border_radius=8)
                    if k < len(members):
                        u = members[k]
                        label = f"{S['names'][u]}{' (Host)' if u == 0 else ''}{'  ← You' if u == me else ''}"
                        pygame.draw.circle(s, (90, 220, 110), (r.x + 18, r.centery), 7)
                        self.text(label, self.f_m, (235, 235, 235), (r.x + 34, r.centery), "midleft", max_w=r.w - 44)
                    else:
                        pygame.draw.circle(s, (110, 110, 110), (r.x + 18, r.centery), 7)
                        self.text("Empty — a bot will fill", self.f_s, (150, 150, 155), (r.x + 34, r.centery), "midleft", max_w=r.w - 44)
        else:  # 合作 / 1v1：玩家列表（最多 4 人）
            for i, uid in enumerate(range(4)):
                r = pygame.Rect(SW // 2 - 410 + (i % 2) * 370, 412 + (i // 2) * 44, 350, 36)
                pygame.draw.rect(s, (30, 32, 40), r, border_radius=8)
                on = uid in humans
                pygame.draw.circle(s, (90, 220, 110) if on else (110, 110, 110), (r.x + 18, r.centery), 7)
                if on:
                    spect = S["mode"] == "pvp" and uid > 1
                    label = (f"{S['names'][uid]}{' (Host)' if uid == 0 else ''}{'  ← You' if uid == me else ''}"
                             f"{'  (spectating)' if spect else ''}")
                else:
                    label = f"Waiting for P{uid + 1}…"
                self.text(label, self.f_m if on else self.f_s, (235, 235, 235) if on else (150, 150, 155),
                          (r.x + 34, r.centery), "midleft", max_w=r.w - 44)
        if is_host:
            self.text(f"Others can pick your room in Join Game (or enter IP {ip}:{port}).", self.f_m,
                      (230, 200, 90), (SW // 2, 556), "center", max_w=SW - 40)
            hint = "M Mode · 1/2/3 Difficulty · G Map · Enter Start · ESC Quit"
            if S["mode"] == "coop" and not S["conn"]:
                hint = "M Mode · 1/2/3 Difficulty · G Map · Enter Start solo (or wait for others) · ESC Quit"
            elif S["mode"] == "team":
                hint = "M Mode · G Map · T or click a team to switch · Enter Start · ESC Quit"
        else:
            hint = ("Connected — press T or click a team to switch · waiting for the host…" if S["mode"] == "team"
                    else "Connected — waiting for the host to start…  ·  ESC Quit")
        self.text(hint, self.f_m, (210, 210, 210), (SW // 2, 610), "center", max_w=SW - 40)
        notice = S.get("notice")
        if not is_host and S.get("ver") != GAME_VERSION:  # 主機版本跟自己不同
            notice = f"The host is running a different version ({S.get('ver') or 'older'}). Use the same branch and git pull on both computers."
        if notice:
            self.text(notice, self.f_s if len(notice) > 70 else self.f_m, (255, 110, 90), (SW // 2, 660), "center", max_w=SW - 40)
        return acts

    def buy_menu(self, w, me, mouse, ready):
        """商店：左邊主武器、右邊副武器／防彈衣／投擲物，上方金錢，下方上回合收入與準備按鈕。"""
        s, S = self.s, w.s
        bg = getattr(self, "_buy_bg", None)
        if bg is None or getattr(self, "_buy_bg_map", None) != w.map_id:  # 背景（縮小的地圖＋暗色遮罩）每張地圖只畫一次
            bg = pygame.Surface((SW, SH), 0, 32, (16711680, 65280, 255, 0))
            bg.fill((10, 12, 18))
            bg.blit(pygame.transform.smoothscale(w.map_surf, (SW, int(SW * MH / MW))), (0, -100))
            ov = pygame.Surface((SW, SH), pygame.SRCALPHA)
            ov.fill((10, 12, 18, 215))
            bg.blit(ov, (0, 0), special_flags=pygame.BLEND_ALPHA_SDL2)
            self._buy_bg, self._buy_bg_map = bg, w.map_id
        s.blit(bg, (0, 0))
        eco = S["eco"]
        money, kit, refundable = eco["m"][me], eco["kit"][me], eco["hist"][me]
        team = S["side"][me]
        gold, grey = (230, 200, 90), (120, 120, 125)

        self.text(f"Round {S['round'] + 1} · Buy Phase", self.f_l, (240, 240, 240), (40, 24), max_w=700)
        self.text(f"$ {money:,}", self.f_l, (120, 220, 120), (SW - 40, 24), "topright", max_w=320)
        if S["mode"] == "coop":
            sub = f"Defenders (you) {S['score'][0]} : {S['score'][1]} Attackers (NPC)   ·   First to {WIN_ROUNDS}"
        else:
            role = f"{'Defenders' if team == 'CT' else 'Attackers'} ({spawn_where(S.get('map'), team)} spawn)"
            mi = my_side(S, me)
            who = ("Your team", "Enemy team") if S["mode"] == "team" else ("You", "Opponent")
            sub = f"{who[0]} {S['score'][mi]} : {S['score'][1 - mi]} {who[1]}   ·   First to {WIN_ROUNDS}   ·   This half: {role}"
        self.text(sub, self.f_m, team_col(team), (40, 80), max_w=700)
        if eco.get("halftime"):
            msg = "Halftime — sides switched, money reset" if S["mode"] != "coop" else "Halftime — money reset"
            self.text(f"{msg} to ${START_MONEY} (pistol round)", self.f_m, (255, 170, 70), (SW - 40, 80), "topright", max_w=480)

        rects = []

        def card(r, title, price, item, owned, extra="", top=False):
            """一個商品格：已擁有的在價格位置顯示 ✔ Owned／✔ Kept，滑到可退款的上面顯示退多少錢。"""
            hover = r.collidepoint(mouse)
            afford = owned or price is None or money >= price
            pygame.draw.rect(s, (55, 65, 90) if hover and afford else (28, 32, 42), r, border_radius=10)
            if owned:
                pygame.draw.rect(s, gold, r, 3, border_radius=10)
            if owned and item in refundable and hover:
                ptxt, pcol = f"Refund ${price:,}", (255, 160, 70)
            elif owned:
                ptxt, pcol = ("Owned" if item in refundable or item is None else "Kept"), gold
            else:
                ptxt = "Free" if price is None else f"${price:,}"
                pcol = (120, 220, 120) if afford else (200, 90, 80)
            two = top or bool(extra)  # 有第二行（主武器的數值條、或額外說明）時標題放上面，否則上下置中
            ty = r.y + 8 if two else r.centery
            anchor_l, anchor_r = ("topleft", "topright") if two else ("midleft", "midright")
            pr = self.text(ptxt, self.f_m if not owned else self.f_s, pcol, (r.right - 14, ty + (4 if two and owned else 0)),
                           anchor_r, max_w=150)
            left = pr.left
            if owned and not (item in refundable and hover):  # 自己畫一個勾勾（有些字型沒有 ✔）
                cx, cy = pr.left - 12, pr.centery
                pygame.draw.lines(s, gold, False, [(cx - 6, cy), (cx - 2, cy + 4), (cx + 6, cy - 5)], 3)
                left = cx - 8
            self.text(title, self.f_m, (240, 240, 240) if afford else grey, (r.x + 14, ty), anchor_l,
                      max_w=left - r.x - 24)
            if extra:
                self.text(extra, self.f_s, (170, 170, 170), (r.x + 14, r.bottom - 8), "bottomleft", shadow=False,
                          max_w=r.w - 28)
            if item:
                rects.append((r, item))

        # 主武器
        self.text("Primary", self.f_m, (200, 200, 200), (40, 128))
        for i, key in enumerate(PRIMARIES):
            wp = WEAPONS[key]
            r = pygame.Rect(40, 160 + i * 72, 700, 64)
            card(r, f"{i + 1}  {wp['name']}", PRICES[key], key, kit["primary"] == key, top=True)
            stats = [("Dmg", min(1.0, wp["dmg"] * wp["pellets"] / 120)), ("Rate", min(1.0, 0.07 / wp["rate"])),
                     ("Aim", 1 - min(1.0, (wp["spread"] + wp["move"] * 0.3) / 0.11)), ("Move", (wp["speed"] - 170) / 80)]
            sx = r.x + 300
            for name, v in stats:
                label = self.text(name, self.f_s, (170, 170, 170), (sx, r.bottom - 14), "midleft", shadow=False, max_w=40)
                bx = label.right + 5
                pygame.draw.rect(s, (60, 60, 70), (bx, r.bottom - 18, 44, 8))
                pygame.draw.rect(s, (110, 200, 120), (bx, r.bottom - 18, 44 * max(0.05, min(1.0, v)), 8))
                sx = bx + 44 + 12

        # 副武器
        x0, cw = 780, 225
        self.text("Sidearm", self.f_m, (200, 200, 200), (x0, 128))
        card(pygame.Rect(x0, 160, cw, 64), "USP-S", None, None, kit["pistol"] == "pistol")
        card(pygame.Rect(x0 + cw + 10, 160, cw, 64), "Desert Eagle", PRICES["deagle"], "deagle", kit["pistol"] == "deagle")
        # 防彈衣
        self.text("Equipment", self.f_m, (200, 200, 200), (x0, 236))
        arm = kit["armor"]
        card(pygame.Rect(x0, 268, cw * 2 + 10, 64),
             f"Kevlar Vest  (armor {arm} → 100)" if 0 < arm < 100 else "Kevlar Vest  (−30% damage)",
             PRICES["armor"], "armor", arm >= 100)
        # 投擲物
        self.text("Grenades (1 each)", self.f_m, (200, 200, 200), (x0, 344))
        for i, n in enumerate(("flash", "he", "smoke", "molotov")):
            r = pygame.Rect(x0 + (i % 2) * (cw + 10), 376 + (i // 2) * 72, cw, 64)
            card(r, {"flash": "Flashbang", "he": "HE Grenade", "smoke": "Smoke", "molotov": "Molotov"}[n], PRICES[n], n,
                 kit["nades"][n] > 0)

        # 上回合收入
        earn = eco["earn"][me]
        if earn:
            total = sum(a for _, a in earn)
            parts = "  ·  ".join(f"{lab} {'+' if a >= 0 else '−'}${abs(a):,}" for lab, a in earn[-5:])
            self.text(f"Last round {'+' if total >= 0 else '−'}${abs(total):,}:  {parts}", self.f_s,
                      (200, 220, 200), (40, 540), max_w=SW - 80)

        # 準備
        status = []
        for uid in S["humans"]:
            if S["mode"] == "pvp" and uid > 1:
                continue
            done = uid in S["picks"] or (uid == me and ready)
            status.append(f"{S['names'][uid]} {'✔ Ready' if done else '… Shopping'}")
        self.text("    ".join(status), self.f_m, (230, 230, 230), (SW // 2, 580), "center", max_w=SW - 80)
        r = pygame.Rect(SW // 2 - 140, 608, 280, 50)
        hover = r.collidepoint(mouse)
        pygame.draw.rect(s, (70, 130, 80) if ready else ((80, 150, 95) if hover else (50, 100, 62)), r, border_radius=12)
        self.text("Ready ✔ waiting…" if ready else "Ready (Enter)", self.f_m, (245, 245, 245), r.center, "center", max_w=260)
        rects.append((r, "ready"))
        self.text("Left click: buy  ·  Right click: refund  ·  1–5: quick buy primary  ·  Survivors keep their gear",
                  self.f_s, (190, 190, 190), (SW // 2, SH - 26), "center", max_w=SW - 40)
        return rects

    def message(self, lines):
        self.s.fill((22, 20, 18))
        for i, ln in enumerate(lines):
            self.text(ln, self.f_l if i == 0 else self.f_m, (235, 235, 235), (SW // 2, SH // 2 - 40 + i * 56), "center")

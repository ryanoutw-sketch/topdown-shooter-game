"""
Vector Siege — 雙人連線版 (Python + pygame)

安裝:  py -m pip install pygame
主機:  py topdown_shooter.py --host                     （可加 --name 小明）
加入:  py topdown_shooter.py --join 192.168.50.112      （可加 --name 阿華）

模式（主機在大廳選，M 切換）:
  合作：玩家都是防守方，一起對抗 NPC 進攻方（主機可以不等其他人，直接單人開打）
  對戰：1v1，半場交換攻守
  2v2：最多 4 人（主機＋3 人加入），在大廳按 T 或點隊伍選隊，空位由 NPC 補上；開誤傷
  地圖（主機在大廳按 G 切換）：Dunes 沙漠圖、Old Town 小鎮圖

操作:
  WASD 移動 / Shift 靜步（更準）/ 滑鼠瞄準 / 左鍵射擊或投擲
  1 主武器  2 手槍  3 高爆手榴彈  4 煙霧彈  5 燃燒彈  滾輪切換  Q 切回上一把  R 換彈
  主機：ESC 回大廳；加入者：ESC 離開
  先拿 5 回合獲勝。煙霧會擋住視線，也能撲滅燃燒彈的火。

各檔案用途見 README.md。
"""
import argparse
import socket
import threading

import pygame

from client import Screen, poll, setup
from config import FPS, PORT, GAME_VERSION
from game import Game
from map_data import MAP_ORDER
from network import Net
from utils import local_ip
from view import View


def run_host(port, name, display, clock, sounds):
    game = Game()
    game.names[0] = name or "P1"
    ui = Screen(display.canvas, sounds, 0)
    ip = local_ip()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind(("0.0.0.0", port))
    except OSError as e:
        srv.close()
        return f"Cannot host on port {port}: {e}"
    srv.listen(4)
    clients = {}  # 編號 1–3 → 連線（最多 3 個人加入，加上主機共 4 人）

    def accept_loop():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            free = [u for u in (1, 2, 3) if not (clients.get(u) and clients[u].alive)]
            if not free:  # 已經 4 個人了
                conn.close()
                continue
            net = Net(conn)
            net.send({"t": "welcome", "uid": free[0]})  # 告訴加入者自己是幾號
            clients[free[0]] = net

    threading.Thread(target=accept_loop, daemon=True).start()
    remote = {}  # 每位加入者最後的持續性輸入（按鍵、滑鼠位置）

    while True:
        dt = min(clock.tick(FPS) / 1000, 0.05)
        events, switched = display.events()
        quit_, keys_down, clicked, wheel = poll(events)
        if quit_:
            break
        if switched:
            ui.fire_lock = True
            continue
        if ui.anim.intro_on and (keys_down or clicked):  # 入場動畫：任意鍵跳過（這一下不當成其他操作）
            ui.anim.skip_intro()
            keys_down, clicked = [], False
        mouse = display.to_canvas_pos(pygame.mouse.get_pos())

        # ---- 連線狀態（每位加入者各自處理）
        inputs = {0: None}
        for uid in (1, 2, 3):
            net = clients.get(uid)
            connected = bool(net and net.alive)
            if connected and uid not in game.humans:  # 新加入（或斷線後重新連回來）
                game.humans.append(uid)
                game.names[uid] = f"P{uid + 1}"
                if game.state == "lobby" or uid not in game.roster:
                    game.default_team(uid)
                game.claim_slot(uid, game.names[uid])
                game.notice = ""
                remote[uid] = {}
            if not connected and uid in game.humans:
                name = game.names[uid]
                game.drop_player(uid)
                clients.pop(uid, None)
                if game.mode == "pvp" and uid == 1 and game.state != "lobby":
                    game.to_lobby("Player 2 disconnected")
                elif game.mode == "team" and game.state != "lobby":
                    game.notice = f"{name} disconnected — a bot takes over"
                else:
                    game.notice = f"{name} disconnected"
            if not connected:
                continue
            got, agg = False, {"click": False, "cmds": []}
            rem = remote.setdefault(uid, {})
            for m in net.drain():
                if m.get("t") == "hello":
                    game.claim_slot(uid, str(m.get("name") or f"P{uid + 1}")[:12])
                    if m.get("ver") != GAME_VERSION:  # 加入者的版本跟主機不同
                        game.notice = (f"{game.names[uid]} is running a different version ({m.get('ver') or 'older'}). "
                                       f"Use the same branch and git pull on every computer.")
                elif m.get("t") == "in":
                    got = True
                    for key in ("w", "a", "s", "d", "sh", "mx", "my", "held", "px", "py", "rnd"):
                        if key in m:
                            rem[key] = m[key]
                    agg["click"] = agg["click"] or bool(m.get("click"))
                    agg["cmds"] += m.get("cmds", [])
                    if m.get("pick"):
                        agg["pick"] = m["pick"]
            inputs[uid] = dict(rem, **agg) if (got or rem) else None
            if game.state == "lobby" and inputs[uid]:  # 加入者在大廳選隊
                for c in inputs[uid]["cmds"]:
                    if c[0] == "team":
                        game.choose_team(uid, c[1])
                    elif c[0] == "team_toggle":
                        game.choose_team(uid, 1 - game.pteam.get(uid, 0))
        any_conn = any(c and c.alive for c in clients.values())

        # ---- 主機自己的大廳 / 結算操作
        st = game.state
        if pygame.K_ESCAPE in keys_down:
            if st == "lobby":
                break
            game.to_lobby()
            ui.fx.reset()
        elif st == "lobby":
            acts = [a for r, a in ui.rects if clicked and r.collidepoint(mouse)]
            for key in keys_down:
                if key == pygame.K_m:  # 合作 → 1v1 → 2v2
                    acts.append(("mode", {"coop": "pvp", "pvp": "team", "team": "coop"}[game.mode]))
                elif key == pygame.K_t:
                    acts.append(("team", 1 - game.pteam.get(0, 0)))
                elif key in (pygame.K_1, pygame.K_2, pygame.K_3):
                    acts.append(("diff", key - pygame.K_0))
                elif key == pygame.K_g:  # 切換地圖
                    acts.append(("map", MAP_ORDER[(MAP_ORDER.index(game.map_id) + 1) % len(MAP_ORDER)]))
                elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    acts.append(("start", None))
            for kind, val in acts:
                if kind == "mode":
                    game.mode = val
                elif kind == "diff":
                    game.diff = val
                elif kind == "map":
                    game.set_map(val)
                elif kind == "team":
                    game.choose_team(0, val)
                elif kind == "start":
                    if game.mode == "pvp" and 1 not in game.humans:
                        game.notice = "Versus mode needs Player 2 to connect"
                    elif game.mode == "team" and len(game.humans) < 2:
                        game.notice = "2v2 needs at least 2 players (empty spots are filled with bots)"
                    else:
                        game.begin_match()
        elif st == "over" and any(k in (pygame.K_RETURN, pygame.K_KP_ENTER) for k in keys_down):
            game.begin_match()

        # ---- 模擬 + 廣播
        inputs[0] = ui.make_input(keys_down, clicked, wheel, mouse)
        game.update(dt, inputs)
        snap = game.snapshot(any_conn)
        for net in list(clients.values()):
            if net and net.alive:
                net.send(snap)
        ui.feed([snap])
        ui.draw(dt, mouse, True, ip, port)
        display.present()

    for net in list(clients.values()):
        if net:
            net.close()
    srv.close()


def run_client(host, port, name, display, clock, sounds):
    try:
        sock = socket.create_connection((host, port), timeout=5)
    except OSError as e:
        return f"Cannot connect to {host}:{port} — {e}"
    net = Net(sock)
    net.send({"t": "hello", "name": name or "P2", "ver": GAME_VERSION})
    ui = Screen(display.canvas, sounds, 1)

    while True:
        dt = min(clock.tick(FPS) / 1000, 0.05)
        events, switched = display.events()
        quit_, keys_down, clicked, wheel = poll(events)
        if switched:
            ui.fire_lock = True
            if quit_:
                break
            continue
        if ui.anim.intro_on and (keys_down or clicked):  # 入場動畫：任意鍵跳過
            ui.anim.skip_intro()
            keys_down, clicked = [], False
        if quit_ or pygame.K_ESCAPE in keys_down:
            break
        mouse = display.to_canvas_pos(pygame.mouse.get_pos())
        if not net.alive:
            pygame.mouse.set_visible(True)
            ui.view.message(["Disconnected from host", "Press ESC to quit"])
            display.present()
            continue
        msgs = net.drain()
        for m in msgs:
            if m.get("t") == "welcome":  # 主機分配的編號（P2–P4）
                ui.me = m["uid"]
        ui.feed([m for m in msgs if "st" in m])
        inp = ui.make_input(keys_down, clicked, wheel, mouse, dt)
        ui.draw(dt, mouse, False)
        inp["t"] = "in"
        net.send(inp)
        display.present()

    net.close()


def startup_menu(display, clock, view, name, ip, error=None):
    focus = None
    values = {"name": name[:12], "ip": ip}
    pygame.mouse.set_visible(True)
    pygame.key.stop_text_input()
    try:
        while True:
            clock.tick(FPS)
            events, switched = display.events()
            for e in events:
                if e.type == pygame.QUIT:
                    return "quit", values
                if switched:
                    continue
                if e.type == pygame.KEYDOWN:
                    if e.key == pygame.K_ESCAPE:
                        if error:
                            return "back", values
                        return "quit", values
                    if focus and e.key == pygame.K_BACKSPACE:
                        values[focus] = values[focus][:-1]
                elif e.type == pygame.TEXTINPUT and focus:
                    if focus == "name":
                        values[focus] = (values[focus] + "".join(c for c in e.text if c.isprintable()))[:12]
                    else:
                        values[focus] = (values[focus] + "".join(c for c in e.text if c in "0123456789.:"))[:64]
                elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                    pos = display.to_canvas_pos(e.pos)
                    act = next((a for r, a in view.startup_menu(values["name"], values["ip"], focus,
                                display.fullscreen, pos, error) if r.collidepoint(pos)), None)
                    if act in ("name", "ip"):
                        focus = act
                        pygame.key.start_text_input()
                    else:
                        focus = None
                        pygame.key.stop_text_input()
                        if act == "fullscreen":
                            display.toggle_fullscreen()
                            break
                        if act:
                            return act, values
            mouse = display.to_canvas_pos(pygame.mouse.get_pos())
            view.startup_menu(values["name"], values["ip"], focus, display.fullscreen, mouse, error)
            display.present()
    finally:
        pygame.key.stop_text_input()


def join_address(value, port):
    """允許在 IPv4 位址後附加連接埠。"""
    value = value.strip() or "127.0.0.1"
    if value.count(":") == 1:
        host, raw_port = value.rsplit(":", 1)
        if not host or not raw_port.isdigit() or not 1 <= int(raw_port) <= 65535:
            raise ValueError("Enter a valid IP and port.")
        return host, int(raw_port)
    return value, port


def main():
    ap = argparse.ArgumentParser(description="Vector Siege — online (up to 4 players)")
    g = ap.add_mutually_exclusive_group(required=False)
    g.add_argument("--host", action="store_true", help="host a game")
    g.add_argument("--join", metavar="IP", help="IP address of the host to join")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--name", default="", help="display name")
    ap.add_argument("--fullscreen", action="store_true", help="start in fullscreen")
    args = ap.parse_args()
    display, clock, sounds = setup("Vector Siege", args.fullscreen)
    try:
        if args.host or args.join is not None:
            error = (run_host(args.port, args.name, display, clock, sounds) if args.host else
                     run_client(args.join, args.port, args.name, display, clock, sounds))
            if error:
                print(error)
            return
        view = View(display.canvas)
        name, ip, error = args.name, "127.0.0.1", None
        while True:
            action, values = startup_menu(display, clock, view, name, ip, error)
            name, ip = values["name"], values["ip"]
            if action == "quit":
                break
            if action == "back":
                error = None
                continue
            error = None
            if action == "host":
                error = run_host(args.port, name, display, clock, sounds)
            elif action == "join":
                try:
                    host, port = join_address(ip, args.port)
                except ValueError as e:
                    error = str(e)
                else:
                    error = run_client(host, port, name, display, clock, sounds)
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()

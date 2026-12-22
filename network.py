"""
網路連線：以換行分隔的 JSON 訊息，背景執行緒收資料。
"""
import ipaddress
import json
import socket
import threading
import time
import uuid
from collections import deque

from config import (LOBBY_BROADCAST_INTERVAL, LOBBY_BROADCAST_PORT,
                    LOBBY_MAX_PLAYERS, LOBBY_ROOM_TIMEOUT)


class Net:
    """以換行分隔的 JSON；所有訊息都排進佇列，不會漏掉一次性的事件。"""

    def __init__(self, sock):
        self.sock = sock
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(8)
        self.q = deque()
        self.alive = True
        threading.Thread(target=self._recv, daemon=True).start()

    def _recv(self):
        buf = b""
        while self.alive:
            try:
                data = self.sock.recv(1 << 16)
            except socket.timeout:
                continue
            except OSError:
                break
            if not data:
                break
            buf += data
            *lines, buf = buf.split(b"\n")
            for ln in lines:
                if ln:
                    try:
                        self.q.append(json.loads(ln))
                    except ValueError:
                        pass
        self.alive = False

    def drain(self):
        out = []
        while self.q:
            out.append(self.q.popleft())
        return out

    def send(self, obj):
        if not self.alive:
            return
        try:
            self.sock.sendall((json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n").encode())
        except OSError:
            self.alive = False

    def close(self):
        self.alive = False
        try:
            self.sock.close()
        except OSError:
            pass


def _bind_udp(port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if port and hasattr(socket, "SO_REUSEPORT"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.2)
    sock.bind(("", port))
    return sock


def _ip_priority(ip):
    """同一個房間從多個網卡收到封包時，優先選擇區網/熱點位址，其次外部位址，最後本機回環。"""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return 0
    if addr.is_loopback:
        return 1
    if addr.is_link_local or addr.is_unspecified:
        return 0
    if addr.is_private:
        return 3
    return 2


def _parse_room_packet(data, addr):
    try:
        msg = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(msg, dict) or msg.get("t") != "room":
        return None
    try:
        port = int(msg.get("port", 0))
    except (TypeError, ValueError):
        return None
    if not (1 <= port <= 65535):
        return None
    try:
        players = max(0, int(msg.get("players", 0)))
        max_players = max(1, int(msg.get("max_players", LOBBY_MAX_PLAYERS)))
    except (TypeError, ValueError):
        return None
    status = str(msg.get("status") or "lobby")
    if status not in ("lobby", "playing"):
        status = "lobby"
    return {
        "id": str(msg.get("id") or "")[:32],
        "ip": str(addr[0]),
        "port": port,
        "host_name": str(msg.get("host_name") or "Host")[:16],
        "mode": str(msg.get("mode") or "coop")[:16],
        "map": str(msg.get("map") or "")[:24],
        "players": players,
        "max_players": max_players,
        "status": status,
        "version": str(msg.get("version") or "")[:32],
    }


class LobbyBroadcaster:
    """Host 端背景執行緒：定期以 UDP 廣播房間心跳，收到 sync 請求時立即回覆。"""

    def __init__(self, initial_info, broadcast_port=LOBBY_BROADCAST_PORT,
                 interval=LOBBY_BROADCAST_INTERVAL):
        self.broadcast_port = broadcast_port
        self.interval = interval
        self._room_id = uuid.uuid4().hex[:12]
        self._lock = threading.Lock()
        self._info = dict(initial_info)
        self._stop = threading.Event()
        self._sock = None
        self._thread = None
        try:
            self._sock = _bind_udp(broadcast_port)
        except OSError:
            # 某些環境可能暫時無法綁定固定 UDP 埠，仍嘗試使用臨時埠單向廣播
            try:
                self._sock = _bind_udp(0)
            except OSError:
                self._sock = None
        if self._sock is not None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def update_info(self, info):
        with self._lock:
            self._info = dict(info)

    def _payload(self):
        with self._lock:
            msg = dict(self._info)
        msg["t"] = "room"
        msg["id"] = self._room_id
        msg.setdefault("max_players", LOBBY_MAX_PLAYERS)
        return json.dumps(msg, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    def _broadcast(self):
        if self._sock is None:
            return
        payload = self._payload()
        for target in ("<broadcast>", "127.0.0.1"):
            try:
                self._sock.sendto(payload, (target, self.broadcast_port))
            except OSError:
                pass

    def _run(self):
        next_send = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if now >= next_send:
                self._broadcast()
                next_send = now + self.interval
            sock = self._sock
            if sock is None:
                break
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                msg = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                continue
            if isinstance(msg, dict) and msg.get("t") == "sync":
                try:
                    sock.sendto(self._payload(), addr)
                except OSError:
                    pass

    def close(self):
        self._stop.set()
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=0.5)
            self._thread = None


class LobbyBrowser:
    """Client 端背景執行緒：接收同一子網的房間心跳，並可主動要求即時同步。"""

    def __init__(self, broadcast_port=LOBBY_BROADCAST_PORT,
                 timeout=LOBBY_ROOM_TIMEOUT, refresh_interval=1.5):
        self.broadcast_port = broadcast_port
        self.timeout = timeout
        self.refresh_interval = refresh_interval
        self._lock = threading.Lock()
        self._rooms = {}
        self._stop = threading.Event()
        self._refresh_event = threading.Event()
        self._recv_sock = None
        self._query_sock = None
        self._threads = []
        try:
            self._query_sock = _bind_udp(0)
        except OSError:
            self._query_sock = None
        try:
            self._recv_sock = _bind_udp(broadcast_port)
        except OSError:
            # 例如 Windows 同機已開 Host 時可能無法重複綁定，改靠 query_sock 單播回覆
            self._recv_sock = None
        if self._query_sock is not None:
            t = threading.Thread(target=self._run_query, daemon=True)
            self._threads.append(t)
            t.start()
        if self._recv_sock is not None:
            t = threading.Thread(target=self._run_recv, args=(self._recv_sock,), daemon=True)
            self._threads.append(t)
            t.start()
        self.refresh()

    def refresh(self):
        self._refresh_event.set()

    def _send_sync(self):
        if self._query_sock is None:
            return
        payload = b'{"t":"sync"}'
        for target in ("<broadcast>", "127.0.0.1"):
            try:
                self._query_sock.sendto(payload, (target, self.broadcast_port))
            except OSError:
                pass

    def _record(self, data, addr):
        room = _parse_room_packet(data, addr)
        if room is None:
            return
        now = time.monotonic()
        if room["id"]:
            key = ("id", room["id"])
        else:
            # 相容舊版尚未帶 id 的 Host，避免多網卡環境列出重複房間
            key = ("legacy", room["host_name"], room["port"], room["mode"], room["map"], room["version"])
        new_prio = _ip_priority(room["ip"])
        with self._lock:
            prev = self._rooms.get(key)
            if prev is not None and prev["ip"] != room["ip"] and now - prev["ip_seen"] <= 2.0:
                prev_prio = _ip_priority(prev["ip"])
                if new_prio <= prev_prio:
                    room["ip"] = prev["ip"]
                    room["ip_seen"] = prev["ip_seen"]
                else:
                    room["ip_seen"] = now
            else:
                room["ip_seen"] = now
            room["last_seen"] = now
            self._rooms[key] = room

    def _run_recv(self, sock):
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            self._record(data, addr)

    def _run_query(self):
        next_sync = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if self._refresh_event.is_set() or now >= next_sync:
                self._refresh_event.clear()
                self._send_sync()
                next_sync = now + self.refresh_interval
            sock = self._query_sock
            if sock is None:
                break
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            self._record(data, addr)

    def rooms(self):
        now = time.monotonic()
        with self._lock:
            expired = [k for k, v in self._rooms.items() if now - v["last_seen"] > self.timeout]
            for k in expired:
                self._rooms.pop(k, None)
            snapshot = [dict(v) for v in self._rooms.values()]
        snapshot.sort(key=lambda r: (
            0 if r["status"] == "lobby" else 1,
            r["host_name"].lower(),
            r["ip"],
            r["port"],
        ))
        return snapshot

    def close(self):
        self._stop.set()
        self._refresh_event.set()
        for attr in ("_recv_sock", "_query_sock"):
            sock = getattr(self, attr)
            setattr(self, attr, None)
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        for t in self._threads:
            t.join(timeout=0.5)
        self._threads.clear()

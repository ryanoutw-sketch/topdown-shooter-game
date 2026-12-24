# Vector Siege

以 Python 和 pygame 製作的多人連線俯視遊戲，支援最多 4 位玩家。

## 快速開始

需要 Python 3 與 pygame。第一次使用時，在專案資料夾開啟終端機並安裝套件。

**Windows**

```powershell
py -m pip install -r requirements.txt
py topdown_shooter.py
```

**macOS / Linux**

```bash
python3 -m pip install -r requirements.txt
python3 topdown_shooter.py
```

之後只要執行啟動指令，就會開啟主選單。

## 主選單

- **Nickname**：輸入暱稱，最多 12 字元。留空時會使用預設名稱。
- **Host IP**：加入時輸入主機的 IP，預設為 `127.0.0.1`。也可輸入 `IP:連接埠`。
- **Host Game**：建立遊戲並進入大廳。
- **Join Game**：連線到填寫的主機。連線失敗時會顯示原因，可按 **Back** 或 **Esc** 返回。
- **Fullscreen**：切換視窗與全螢幕。也可隨時按 **F11** 或 **Alt+Enter**。
- **Quit**：離開程式。主選單也可按 **Esc**。

目前需手動填寫主機 IP，沒有自動搜尋戰局列表。

## 多人連線

1. 主機開啟遊戲，輸入暱稱並點 **Host Game**。
2. 加入者開啟遊戲，輸入主機 IP 並點 **Join Game**。
3. 主機在大廳選擇模式與地圖，按 **Enter** 開始。

預設連接埠為 `5555`。同一區網內請使用主機的區網 IP；`127.0.0.1` 僅適用於同一台電腦。若無法連線，請確認主機已開啟遊戲、IP 與連接埠正確，並確認主機允許遊戲使用該 TCP 連接埠。

## 大廳操作

- **M**：切換合作、1v1、2v2 模式。
- **1 / 2 / 3**：在合作模式選擇難度。
- **G**：切換地圖。
- **T**：在 2v2 大廳切換隊伍，也可點選隊伍名稱。
- **Enter**：主機開始比賽。
- **Esc**：離開大廳，或在比賽中返回／離開。

遊戲中以 **WASD** 移動，按住 **Shift** 靜步。畫面會顯示目前階段的操作提示。

## 開發用啟動參數

可略過主選單直接啟動。以下以 Windows 的 `py` 為例，macOS / Linux 可換成 `python3`。

```powershell
py topdown_shooter.py --host --name Test
py topdown_shooter.py --join 127.0.0.1 --name P2
py topdown_shooter.py --host --port 5556 --fullscreen
```

| 參數 | 用途 |
| --- | --- |
| `--host` | 直接建立遊戲 |
| `--join IP` | 直接加入指定主機 |
| `--port PORT` | 指定連接埠，預設為 5555 |
| `--name NAME` | 指定暱稱 |
| `--fullscreen` | 以全螢幕啟動 |

`--host` 與 `--join` 擇一使用。兩者皆未指定時會進入主選單。

## 專案導覽

| 檔案 | 用途 |
| --- | --- |
| `topdown_shooter.py` | 程式入口、啟動選單與主機／加入流程 |
| `client.py` | 顯示管理、全螢幕、輸入與畫面更新 |
| `config.py` | 解析度、連接埠與遊戲設定 |
| `view.py`、`view_menus.py` | 畫面管理與選單 |
| `view_world.py`、`view_hud.py` | 場景與狀態介面 |
| `game.py`、`economy.py`、`bots.py` | 遊戲流程、經濟與 NPC 行為 |
| `map_data.py`、`map_art.py` | 地圖資料與外觀 |
| `network.py` | 遊戲連線資料收發 |
| `sounds.py`、`anim.py` | 音效與動畫 |

遊戲由主機處理規則並傳送狀態給加入者。調整一般遊戲設定時，可從 `config.py` 開始查看。

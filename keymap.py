#!/usr/bin/env python3
"""
Linux Mint カスタムキーマッパー

マッピング:
  無変換       -> IME オフ (英語入力)
  変換         -> IME オン (日本語入力)
  Ctrl + H     -> Backspace
  Ctrl + D     -> Delete
  Ctrl + J     -> ← 左
  Ctrl + K     -> ↓ 下
  Ctrl + L     -> → 右
  Ctrl + I     -> ↑ 上

依存: sudo apt install python3-evdev
実行: sudo python3 keymap.py
"""

import sys
import os
import subprocess
import select
from evdev import InputDevice, UInput, ecodes as e, list_devices

# Ctrl + キー → 代替キー のマッピング
CTRL_REMAP = {
    e.KEY_H: e.KEY_BACKSPACE,   # Ctrl+H -> Backspace
    e.KEY_D: e.KEY_DELETE,      # Ctrl+D -> Delete
    e.KEY_J: e.KEY_LEFT,        # Ctrl+J -> 左
    e.KEY_K: e.KEY_DOWN,        # Ctrl+K -> 下
    e.KEY_L: e.KEY_RIGHT,       # Ctrl+L -> 右
    e.KEY_I: e.KEY_UP,          # Ctrl+I -> 上
}

CTRL_KEYS = (e.KEY_LEFTCTRL, e.KEY_RIGHTCTRL)


def detect_ime():
    """fcitx5 / fcitx / ibus を自動検出してOFF/ONコマンドを返す"""
    candidates = [
        ("fcitx5-remote", ["fcitx5-remote", "-c"], ["fcitx5-remote", "-o"]),
        ("fcitx-remote",  ["fcitx-remote",  "-c"], ["fcitx-remote",  "-o"]),
        ("ibus",
         ["ibus", "engine", "xkb:us::eng"],
         ["ibus", "engine", "mozc-jp"]),
    ]
    for binary, cmd_off, cmd_on in candidates:
        r = subprocess.run(["which", binary], capture_output=True)
        if r.returncode == 0:
            return cmd_off, cmd_on
    return None, None


def find_keyboards():
    """物理キーボードをすべて列挙する"""
    found = []
    for path in list_devices():
        try:
            dev = InputDevice(path)
            keys = dev.capabilities().get(e.EV_KEY, [])
            if e.KEY_A in keys and e.KEY_SPACE in keys:
                found.append(dev)
                print(f"  [{dev.name}] {path}")
        except Exception:
            pass
    return found


def run(keyboards, ime_off_cmd, ime_on_cmd):
    # UInput に全キーコードの能力を持たせる
    caps = {e.EV_KEY: list(range(512))}
    ui = UInput(caps, name="keymap-virtual")

    # 物理 Ctrl キーの現在の押下状態
    ctrl_held = {e.KEY_LEFTCTRL: False, e.KEY_RIGHTCTRL: False}
    # Ctrl リマップ中の物理キー -> 仮想キー (解放まで追跡)
    remapped_held: dict[int, int] = {}

    for kbd in keyboards:
        kbd.grab()

    fds = {kbd.fd: kbd for kbd in keyboards}
    print("キーマップ稼働中。終了: Ctrl+C\n")

    try:
        while True:
            readable, _, _ = select.select(fds.keys(), [], [])
            for fd in readable:
                for event in fds[fd].read():
                    if event.type != e.EV_KEY:
                        continue
                    code, val = event.code, event.value
                    # val: 0=up  1=down  2=repeat

                    # ── Ctrl キー追跡 ──────────────────────────────────────
                    if code in CTRL_KEYS:
                        ctrl_held[code] = (val != 0)
                        ui.write(e.EV_KEY, code, val)
                        ui.syn()
                        continue

                    # ── 無変換 → IME OFF ───────────────────────────────────
                    if code == e.KEY_MUHENKAN:
                        if val == 1 and ime_off_cmd:
                            subprocess.Popen(ime_off_cmd,
                                             stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL)
                        continue

                    # ── 変換 → IME ON ──────────────────────────────────────
                    if code == e.KEY_HENKAN:
                        if val == 1 and ime_on_cmd:
                            subprocess.Popen(ime_on_cmd,
                                             stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL)
                        continue

                    # ── リマップ済みキーの repeat / up 処理 ────────────────
                    if code in remapped_held:
                        target = remapped_held[code]
                        if val == 0:  # 解放
                            del remapped_held[code]
                            ui.write(e.EV_KEY, target, 0)
                            ui.syn()
                            # 全リマップキーが解放されたら Ctrl を再プレス
                            if not remapped_held:
                                for ck, held in ctrl_held.items():
                                    if held:
                                        ui.write(e.EV_KEY, ck, 1)
                                ui.syn()
                        else:  # repeat
                            ui.write(e.EV_KEY, target, val)
                            ui.syn()
                        continue

                    # ── Ctrl + {H/D/J/K/L/I} → 代替キー ──────────────────
                    if any(ctrl_held.values()) and code in CTRL_REMAP:
                        if val == 1:  # 押下
                            # uinput 上の Ctrl を一時解除
                            for ck, held in ctrl_held.items():
                                if held:
                                    ui.write(e.EV_KEY, ck, 0)
                            ui.syn()
                            target = CTRL_REMAP[code]
                            ui.write(e.EV_KEY, target, 1)
                            ui.syn()
                            remapped_held[code] = target
                        # repeat/up は remapped_held で処理されるためここには来ない
                        continue

                    # ── その他はそのまま通過 ───────────────────────────────
                    ui.write(e.EV_KEY, code, val)
                    ui.syn()

    except KeyboardInterrupt:
        print("\n終了。")
    finally:
        for kbd in keyboards:
            try:
                kbd.ungrab()
            except Exception:
                pass
        ui.close()


def main():
    if os.geteuid() != 0:
        print("root 権限が必要です。sudo で再起動します...")
        os.execvp("sudo", ["sudo", sys.executable] + sys.argv)

    print("=== Linux Mint キーマッパー ===\n")

    ime_off_cmd, ime_on_cmd = detect_ime()
    if ime_off_cmd:
        print(f"IME 検出: {ime_off_cmd[0]}")
    else:
        print("警告: IME が見つかりません (fcitx5 / ibus をインストールしてください)")

    print("\nキーボードを検索中...")
    keyboards = find_keyboards()
    if not keyboards:
        print("エラー: キーボードが見つかりません")
        sys.exit(1)
    print()

    run(keyboards, ime_off_cmd, ime_on_cmd)


if __name__ == "__main__":
    main()

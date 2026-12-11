#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kylin_windows.py - 银河麒麟 V10 SP1 (UKUI / X11) 批量窗口管理小工具

解决的需求：
    开了很多个终端窗口 / 文件夹窗口，其中一部分被最小化或藏在别的工作区，
    想「一次」把同一个程序的所有窗口恢复到当前桌面并同时显示出来。

默认行为：原位恢复（不改变窗口位置与大小）
    - 恢复前用 wmctrl -lG 记录每个窗口的几何，恢复后原样写回，
      抵消窗口管理器重新 placement 造成的位置漂移；
    - 恢复顺序为 activate -> remove,hidden -> windowmap（仅最后兜底），
      避免直接 windowmap 被当成新窗口重新摆位；
    - 双屏下窗口各自留在原本的屏幕，不会被挪动或跨屏。

可选平铺：--tile 按「窗口原本所在的屏幕」分组，在各屏幕内部排布，
    不会把窗口铺到跨越两个屏幕的位置；原本就跨屏的窗口保持原状。

原理：
    UKUI 的窗口管理器遵守 EWMH 规范，通过 wmctrl 读写
    _NET_CLIENT_LIST / _NET_WM_STATE_HIDDEN / _NET_WM_DESKTOP / _NET_ACTIVE_WINDOW；
    xprop 判断窗口状态；xrandr 解析各显示器矩形；xdotool 仅作恢复兜底。

依赖（在麒麟机器上执行一次）：
    sudo apt install wmctrl x11-utils xdotool python3-tk
    wmctrl / x11-utils(xprop) 必需；xdotool 与 python3-tk 分别只影响
    「恢复兜底」和「图形界面」，缺失时自动降级。

用法：
    python3 kylin_windows.py doctor                      # 拷到新机器后先跑一次自检
    python3 kylin_windows.py list                        # 列出窗口分组及隐藏数
    python3 kylin_windows.py show terminal               # 原位恢复所有终端窗口（推荐）
    python3 kylin_windows.py show folder                 # 原位恢复所有文件夹窗口
    python3 kylin_windows.py show terminal --tile        # 在各自屏幕内平铺
    python3 kylin_windows.py show terminal --tile --cols 3 --above
    python3 kylin_windows.py show terminal --no-restore-geometry  # 不写回原几何
    python3 kylin_windows.py show wps --tile            # 任意应用（WM_CLASS/标题关键字）
    python3 kylin_windows.py show terminal,folder,wps   # 逗号分隔，一次选多个应用
    python3 kylin_windows.py show all                   # 所有应用的所有窗口
    python3 kylin_windows.py show peony --dry-run       # 只打印计划，不实际操作
    python3 kylin_windows.py gui                        # 图形选择界面

分组说明：
    terminal / folder 只是两个预设别名，工具对所有应用通用：
      - GUI 与 list 会自动把当前运行的每个 WM_CLASS 列成一个分组；
      - 任意关键字匹配 WM_CLASS 或窗口标题（如 wps、firefox、libreoffice）；
      - 逗号可同时选多个分组或关键字；all 表示全部窗口；
      - 默认只处理普通顶层窗口，对话框等用 --include-dialogs 纳入。
"""

import argparse
import math
import os
import re
import shutil
import subprocess
import sys
import time

# 预设分组：匹配 WM_CLASS（不区分大小写，子串匹配）
GROUPS = {
    "terminal": [
        "mate-terminal", "gnome-terminal", "xfce4-terminal", "qterminal",
        "ukui-terminal", "kylin-terminal", "konsole", "xterm", "tilix",
        "terminator", "lxterminal", "deepin-terminal", "kitty", "alacritty",
        "guake", "kgx", "terminal",
    ],
    "folder": [
        "peony", "nautilus", "caja", "nemo", "pcmanfm", "thunar", "dolphin",
        "ukui-file-manager", "file-manager", "filemanager",
    ],
}

GAP = 12         # 平铺时的默认间距（像素），可用 --gap 覆盖
STEP_DELAY = 0.06  # 每步留给窗口管理器处理消息的时间（秒）


# --------------------------------------------------------------------------
# 底层命令
# --------------------------------------------------------------------------
def run(args, timeout=5):
    """执行命令，返回 (returncode, stdout, stderr)。不抛异常，便于 GUI 与测试。"""
    try:
        p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, timeout=timeout)
        return p.returncode, p.stdout or "", p.stderr or ""
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return 127, "", str(exc)


def has(cmd):
    return shutil.which(cmd) is not None


def check_env(emit=print):
    """检查会话类型与必需依赖，返回是否可继续。"""
    if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        emit("[警告] 当前是 Wayland 会话，wmctrl 只对 X11 有效。")
        emit("       请在登录界面选择「UKUI (X11)」会话后再使用本工具。")
    missing = [c for c in ("wmctrl", "xprop") if not has(c)]
    if missing:
        emit("[错误] 缺少依赖：%s" % ", ".join(missing))
        emit("       执行：sudo apt install wmctrl x11-utils xdotool python3-tk")
        return False
    return True


# --------------------------------------------------------------------------
# 窗口信息
# --------------------------------------------------------------------------
class Window(object):
    def __init__(self, wid, desktop, pid, wm_class, title):
        self.wid = wid
        self.desktop = desktop
        self.pid = pid
        self.wm_class = wm_class
        self.title = title
        self._props = None

    def props(self):
        """一次 xprop 取回三个 EWMH 属性并缓存，避免每个窗口重复查询。"""
        if self._props is None:
            _, out, _ = run(["xprop", "-id", self.wid, "_NET_WM_STATE",
                             "_NET_WM_WINDOW_TYPE", "_NET_FRAME_EXTENTS"])
            # 个别 xprop 版本对「属性不存在」返回非 0，但 stdout 仍有其它属性，
            # 因此只要拿到输出就使用；无输出时三个判定都走安全默认值。
            self._props = out or ""
        return self._props

    @property
    def app(self):
        """wmctrl 的 class 列通常是 'instance.Class'，取可读性更好的一段。"""
        cls = self.wm_class.lower()
        if "." in cls:
            cls = cls.split(".", 1)[1]
        return cls or "unknown"

    @property
    def hidden(self):
        """_NET_WM_STATE_HIDDEN 表示窗口被最小化/隐藏。"""
        return "_NET_WM_STATE_HIDDEN" in self.props()

    @property
    def is_normal(self):
        """是否为普通顶层窗口；属性缺失时按普通窗口处理（兼容老 WM）。"""
        m = re.search(r"_NET_WM_WINDOW_TYPE\(ATOM\)\s*=\s*([^\n]+)", self.props())
        if not m:
            return True
        return "_NET_WM_WINDOW_TYPE_NORMAL" in m.group(1)

    @property
    def frame(self):
        """_NET_FRAME_EXTENTS = left, right, top, bottom（装饰边框/标题栏尺寸）。"""
        m = re.search(r"_NET_FRAME_EXTENTS\(CARDINAL\)\s*=\s*"
                      r"(\d+),\s*(\d+),\s*(\d+),\s*(\d+)", self.props())
        return tuple(int(v) for v in m.groups()) if m else (0, 0, 0, 0)

    def refresh(self):
        """清空属性缓存，恢复动作之后重新读取窗口状态。"""
        self._props = None

    @property
    def maximized(self):
        """最大化窗口的位置由 WM 管理，不应被写回几何打断。"""
        return "_NET_WM_STATE_MAXIMIZED" in self.props()

    def matches(self, keys):
        hay = (self.wm_class + " " + self.title).lower()
        return any(k.lower() in hay for k in keys)

    def __repr__(self):
        return "<%s %s d=%s %s>" % (self.wid, self.app, self.desktop, self.title[:30])


def list_windows():
    """解析 wmctrl -lxp：id desktop pid class hostname title"""
    rc, out, err = run(["wmctrl", "-lxp"])
    if rc != 0:
        raise RuntimeError("wmctrl -lxp 执行失败：%s" % (err or "无输出"))
    wins = []
    for line in out.splitlines():
        parts = line.split(None, 5)
        if len(parts) < 4:
            continue
        try:
            desktop = int(parts[1])
        except ValueError:
            continue
        try:
            pid = int(parts[2])
        except ValueError:
            pid = -1
        title = parts[5] if len(parts) > 5 else ""
        wins.append(Window(parts[0], desktop, pid, parts[3], title))
    return wins


def desktop_info():
    """返回 (当前工作区编号, 可用区域 (x, y, w, h))。

    wmctrl -d 形如：
      0  * DG: 1920x1080  VP: N/A  WA: 0,30 1920x1050  工作区 1
    WA 是扣除了任务栏/面板的工作区，用它平铺不会把窗口压到任务栏下面。
    """
    rc, out, _ = run(["wmctrl", "-d"])
    if rc != 0:
        return 0, (0, 0, 1920, 1080)
    current = 0
    area = None
    for line in out.splitlines():
        if "*" in line.split("DG:")[0]:
            try:
                current = int(line.split()[0])
            except (ValueError, IndexError):
                pass
        m = re.search(r"WA:\s*(-?\d+),(-?\d+)\s+(\d+)x(\d+)", line)
        if m and "*" in line.split("DG:")[0]:
            area = tuple(int(v) for v in m.groups())
    if area is None:
        for line in out.splitlines():
            m = re.search(r"WA:\s*(-?\d+),(-?\d+)\s+(\d+)x(\d+)", line)
            if m:
                area = tuple(int(v) for v in m.groups())
                break
    return current, area or (0, 0, 1920, 1080)


# --------------------------------------------------------------------------
# 几何与多屏
# --------------------------------------------------------------------------
def window_geometry():
    """用 wmctrl -lG 读取所有窗口的客户区几何 {wid: (x, y, w, h)}。

    读与写都用 wmctrl，坐标语义自洽：把这里读到的四个值原样传给
    `wmctrl -e 0,x,y,w,h` 即可让窗口回到原来的位置和大小（含双屏全局坐标）。
    """
    rc, out, _ = run(["wmctrl", "-lG"])
    if rc != 0:
        return {}
    geoms = {}
    for line in out.splitlines():
        parts = line.split(None, 6)
        if len(parts) < 6:
            continue
        try:
            x, y, w, h = (int(parts[2]), int(parts[3]), int(parts[4]), int(parts[5]))
        except ValueError:
            continue
        if w > 0 and h > 0:
            geoms[parts[0]] = (x, y, w, h)
    return geoms


def virtual_geometry():
    """虚拟桌面的整体矩形 (x, y, w, h)，用于估算面板占位。"""
    rc, out, _ = run(["wmctrl", "-d"])
    if rc == 0:
        for line in out.splitlines():
            if "*" in line.split("DG:")[0]:
                m = re.search(r"DG:\s*(\d+)x(\d+)", line)
                if m:
                    return (0, 0, int(m.group(1)), int(m.group(2)))
    return (0, 0, 1920, 1080)


def screen_work_areas():
    """返回每个显示器可用于平铺的矩形 [(name, x, y, w, h), ...]。

    xrandr 给出每块屏的物理矩形；再从 wmctrl -d 的 DG/WA 差值估算主屏
    顶部/底部面板高度并仅应用到主屏，避免窗口被任务栏遮挡。
    xrandr 不可用时退化为 wmctrl 的单块工作区。
    """
    raw = []
    rc, out, _ = run(["xrandr", "--query"])
    if rc == 0:
        for line in out.splitlines():
            m = re.search(r"(\S+)\s+connected\s+(?:primary\s+)?"
                          r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", line)
            if m:
                w, h = int(m.group(2)), int(m.group(3))
                if w > 0 and h > 0:
                    raw.append((m.group(1), int(m.group(4)), int(m.group(5)), w, h))
    if not raw:
        _, area = desktop_info()
        return [("SCREEN", area[0], area[1], area[2], area[3])]
    raw.sort(key=lambda s: (s[1], s[2]))

    dg = virtual_geometry()
    _, wa = desktop_info()
    top = max(0, wa[1] - dg[1])
    bottom = max(0, (dg[1] + dg[3]) - (wa[1] + wa[3]))
    primary = min(range(len(raw)), key=lambda i: abs(raw[i][1]) + abs(raw[i][2]))
    result = []
    for i, (name, x, y, w, h) in enumerate(raw):
        t = top if i == primary else 0
        b = bottom if i == primary else 0
        if h - t - b > 100:
            result.append((name, x, y + t, w, h - t - b))
        else:
            result.append((name, x, y, w, h))
    return result


def screen_for(geom, areas):
    """判断窗口原本属于哪块屏：优先中心点命中，否则取重叠面积最大的。"""
    x, y, w, h = geom
    cx, cy = x + w / 2.0, y + h / 2.0
    for i, (_, sx, sy, sw, sh) in enumerate(areas):
        if sx <= cx < sx + sw and sy <= cy < sy + sh:
            return i
    best, best_area = 0, -1
    for i, (_, sx, sy, sw, sh) in enumerate(areas):
        ox = max(0, min(x + w, sx + sw) - max(x, sx))
        oy = max(0, min(y + h, sy + sh) - max(y, sy))
        if ox * oy > best_area:
            best, best_area = i, ox * oy
    return best


def spans_multiple_screens(geom, areas):
    """窗口是否原本就横跨多块屏（这种窗口平铺时保持原状，不强行塞进单屏）。"""
    x, y, w, h = geom
    hit = 0
    for _, sx, sy, sw, sh in areas:
        ox = max(0, min(x + w, sx + sw) - max(x, sx))
        oy = max(0, min(y + h, sy + sh) - max(y, sy))
        if ox > 0 and oy > 0:
            hit += 1
    return hit > 1


def tiled_cells(wins, geoms, areas, cols, gap, all_screens=False, emit=print):
    """按屏幕分组计算平铺格子。

    返回 ({wid: (x, y, w, h) 外框格子}, 保持原状的 wid 集合)。
    每个窗口只在它原本所在的屏幕内排布，因此不会跨屏、也不会被挪到另一块屏。
    """
    if all_screens:
        x0 = min(s[1] for s in areas)
        y0 = min(s[2] for s in areas)
        x1 = max(s[1] + s[3] for s in areas)
        y1 = max(s[2] + s[4] for s in areas)
        cells = grid_layout(len(wins), (x0, y0, x1 - x0, y1 - y0), cols, gap)
        return dict((w.wid, c) for w, c in zip(wins, cells)), set()

    groups, keep = {}, set()
    for w in wins:
        g = geoms.get(w.wid)
        if not g:
            groups.setdefault(0, []).append(w)
        elif spans_multiple_screens(g, areas):
            keep.add(w.wid)
        else:
            groups.setdefault(screen_for(g, areas), []).append(w)
    out = {}
    for idx, group in sorted(groups.items()):
        cells = grid_layout(len(group), areas[idx][1:], cols, gap)
        for w, c in zip(group, cells):
            out[w.wid] = c
        emit("  屏幕 %s：在本屏内平铺 %d 个窗口" % (areas[idx][0], len(group)))
    if keep:
        emit("  原本横跨多屏的 %d 个窗口保持原位置，不参与平铺" % len(keep))
    return out, keep


def choose(group, wins, include_dialogs=False):
    """按分组名/关键字挑选窗口，支持逗号分隔同时选多个应用。

    - 'terminal' / 'folder'：展开为预设的 WM_CLASS 关键字集合
    - 'wps' / 'firefox' / 中文标题：当作 WM_CLASS 或标题的子串
    - 'terminal,folder,wps'：逗号分隔的分组名或关键字，取并集
    - 'all'：全部窗口
    默认过滤掉对话框/工具窗口（只保留 _NET_WM_WINDOW_TYPE_NORMAL）。
    """
    if group.strip().lower() == "all":
        selected = list(wins)
    else:
        keys = []
        for part in group.split(","):
            part = part.strip()
            if part:
                keys.extend(GROUPS.get(part.lower(), [part]))
        selected = [w for w in wins if w.matches(keys)] if keys else []
    return [w for w in selected if include_dialogs or w.is_normal]


def all_group_names(wins):
    names = ["terminal", "folder", "all"]
    for w in wins:
        if w.app not in names:
            names.append(w.app)
    return names


def describe(name, wins):
    hidden = sum(1 for w in wins if w.hidden)
    return "%-22s 窗口 %2d 个，其中隐藏 %d 个" % (name, len(wins), hidden)


# --------------------------------------------------------------------------
# 核心动作
# --------------------------------------------------------------------------
def grid_layout(n, area, cols=None, gap=GAP):
    """把 n 个窗口排进可用区域，返回格子 [(x, y, w, h), ...]（外框尺寸）。"""
    ax, ay, aw, ah = area
    cols = cols or max(1, math.ceil(math.sqrt(n)))
    cols = max(1, min(cols, n))
    rows = max(1, math.ceil(float(n) / cols))
    cw = max(1, (aw - gap * (cols + 1)) // cols)
    ch = max(1, (ah - gap * (rows + 1)) // rows)
    out = []
    for i in range(n):
        c, r = i % cols, i // cols
        out.append((ax + gap + c * (cw + gap),
                    ay + gap + r * (ch + gap),
                    cw, ch))
    return out


def restore(wins, tile=False, cols=None, above=False, keep_desktop=False,
            gap=GAP, restore_geometry=True, tile_all_screens=False,
            dry_run=False, emit=print):
    """把选中的窗口全部恢复到当前桌面并展示出来。

    默认「原位恢复」：先记录每个窗口隐藏前的几何，恢复后原样写回，
    因此双屏下窗口仍停留在原来的屏幕和坐标，不会跨屏、不会重排。
    --tile 时才按窗口原本所属屏幕分组，在各自屏幕内部平铺。
    """
    if not wins:
        emit("没有匹配的窗口，什么也不做。")
        return []
    cur, area = desktop_info()
    geoms = window_geometry()
    areas = screen_work_areas()
    cells, keep = ({}, set())
    if tile:
        cells, keep = tiled_cells(wins, geoms, areas, cols, gap,
                                  tile_all_screens, emit)

    emit("当前工作区：%s；虚拟桌面可用区域：%dx%d @ (%d,%d)" %
         (cur, area[2], area[3], area[0], area[1]))
    emit("检测到 %d 块屏幕：%s" %
         (len(areas), ", ".join("%s %dx%d+%d+%d" % (s[0], s[3], s[4], s[1], s[2])
                                for s in areas)))
    emit("选中 %d 个窗口，隐藏 %d 个；模式：%s" %
         (len(wins), sum(1 for w in wins if w.hidden),
          "按屏幕分组平铺" if tile else "原位恢复（位置与大小保持不变）"))
    if restore_geometry and not tile:
        emit("已记录 %d 个窗口的原几何，恢复后原样写回" % len(geoms))

    if dry_run:
        emit("--- 预演模式（不实际操作）---")
        for w in wins:
            g = geoms.get(w.wid)
            origin = "%d,%d %dx%d" % g if g else "未知"
            emit("  %s %-20s 原位置 %s" % (w.wid, w.app, origin))
            if tile:
                if w.wid in keep:
                    emit("      -> 保持原位置（原本就跨屏）")
                elif w.wid in cells:
                    x, y, cw, ch = cells[w.wid]
                    l, r, t, b = w.frame
                    emit("      -> 本屏内平铺到 (%d,%d) %dx%d" %
                         (x, y, max(1, cw - l - r), max(1, ch - t - b)))
            else:
                emit("      -> 原位恢复 %s" % origin)
        return cells

    xdotool_ok = has("xdotool")
    failed = []

    def wm(args):
        """记录未被窗口管理器接受的命令，便于一次定位问题，不影响主流程。"""
        rc, _, err = run(args)
        if rc != 0:
            failed.append(" ".join(args) + ("：" + err.strip() if err.strip() else ""))

    def write_back(wid, geom):
        """把 wmctrl -lG 读到的四个值原样写回（不加减边框，坐标语义自洽）。"""
        x, y, ww, hh = geom
        wm(["wmctrl", "-i", "-r", wid, "-e", "0,%d,%d,%d,%d" % (x, y, ww, hh)])

    for w in wins:
        # 1. 从别的工作区拉回当前工作区；-1 表示 sticky（所有工作区），跳过
        if not keep_desktop and w.desktop != -1 and w.desktop != cur:
            wm(["wmctrl", "-i", "-r", w.wid, "-t", str(cur)])
        # 2. 标准激活：让窗口管理器自己 unminimize，最大限度保留原几何
        wm(["wmctrl", "-i", "-a", w.wid])
        w.refresh()
        # 3. 仅当仍处于隐藏态才进一步兜底，避免 windowmap 触发重新摆位
        if w.hidden:
            wm(["wmctrl", "-i", "-r", w.wid, "-b", "remove,hidden"])
            w.refresh()
            if w.hidden and xdotool_ok:
                run(["xdotool", "windowmap", w.wid])
        # 4. 显式 raise 提升层叠（部分 WM 有焦点防窃取，只 activate 可能不提升）
        if xdotool_ok:
            run(["xdotool", "windowraise", w.wid])
        # 5. 可选「窗口置顶」
        if above:
            wm(["wmctrl", "-i", "-r", w.wid, "-b", "add,above"])
        # 6. 几何处理
        if tile:
            if w.wid in keep:
                if restore_geometry and w.wid in geoms:
                    write_back(w.wid, geoms[w.wid])
            elif w.wid in cells:
                wm(["wmctrl", "-i", "-r", w.wid, "-b",
                    "remove,maximized_vert,maximized_horz"])
                wm(["wmctrl", "-i", "-r", w.wid, "-b", "remove,fullscreen"])
                x, y, cw, ch = cells[w.wid]
                # 格子是外框尺寸，减去装饰边框后才是 wmctrl -e 的客户区尺寸
                l, r, t, b = w.frame
                wm(["wmctrl", "-i", "-r", w.wid, "-e", "0,%d,%d,%d,%d" %
                    (x, y, max(1, cw - l - r), max(1, ch - t - b))])
        elif restore_geometry and w.wid in geoms:
            if w.maximized:
                emit("  %s 原为最大化窗口，保持最大化状态（不写回几何）" % w.wid)
            else:
                write_back(w.wid, geoms[w.wid])
        time.sleep(STEP_DELAY)
        emit("  已恢复 %s [%s] %s" % (w.wid, w.app, w.title[:40]))
    # 最后一次激活，让焦点落在最后一个窗口上
    wm(["wmctrl", "-i", "-a", wins[-1].wid])
    if failed:
        emit("[警告] %d 条命令未被窗口管理器接受（窗口可能刚好被关闭）：" % len(failed))
        for f in failed[:5]:
            emit("       " + f)
        emit("       可重跑 list 确认；doctor 子命令可检查环境。")
    emit("完成：%d 个窗口已展示在当前桌面。" % len(wins))
    return cells


# --------------------------------------------------------------------------
# 图形界面
# --------------------------------------------------------------------------
def launch_gui():
    try:
        import tkinter as tk
        from tkinter import ttk
    except ImportError:
        print("图形界面需要 python3-tk：sudo apt install python3-tk")
        print("也可以直接用命令行模式：python3 kylin_windows.py show terminal --tile")
        return 1

    root = tk.Tk()
    root.title("麒麟批量窗口管理 - 一次展示同一程序的所有窗口")
    root.geometry("620x480")
    root.minsize(520, 400)

    state = {"wins": [], "names": []}

    left = ttk.Frame(root, padding=10)
    left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    right = ttk.Frame(root, padding=(0, 10, 10, 10))
    right.pack(side=tk.RIGHT, fill=tk.Y)

    ttk.Label(left, text="选择应用分组：").pack(anchor=tk.W)
    lb = tk.Listbox(left, height=14, activestyle="dotbox")
    lb.pack(fill=tk.BOTH, expand=True, pady=(4, 6))

    logframe = ttk.Frame(left)
    logframe.pack(fill=tk.BOTH)
    log = tk.Text(logframe, height=8, state=tk.DISABLED, wrap=tk.WORD)
    scroll = ttk.Scrollbar(logframe, command=log.yview)
    scroll.pack(side=tk.RIGHT, fill=tk.Y)
    log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    log.configure(yscrollcommand=scroll.set)

    def emit(msg):
        log.configure(state=tk.NORMAL)
        log.insert(tk.END, str(msg) + "\n")
        log.see(tk.END)
        log.configure(state=tk.DISABLED)
        root.update_idletasks()

    def refresh():
        state["wins"] = list_windows()
        state["names"] = all_group_names(state["wins"])
        lb.delete(0, tk.END)
        for name in state["names"]:
            lb.insert(tk.END, describe(name, choose(name, state["wins"],
                                                   dialogs_var.get())))
        if state["names"]:
            lb.selection_set(0)
        emit("已刷新，共 %d 个窗口。" % len(state["wins"]))

    def selected():
        sel = lb.curselection()
        return state["names"][sel[0]] if sel else None

    def do(tile):
        name = selected()
        if not name:
            emit("请先选择一个分组。")
            return
        cols = cols_var.get().strip()
        parsed = None
        if cols:
            try:
                parsed = max(1, int(cols))
            except ValueError:
                emit("列数必须是整数，已忽略。")
        gap = GAP
        raw_gap = gap_var.get().strip()
        if raw_gap:
            try:
                gap = max(0, int(raw_gap))
            except ValueError:
                emit("间距必须是整数，已用默认值。")
        restore(choose(name, state["wins"], dialogs_var.get()), tile=tile,
                cols=parsed, gap=gap, above=above_var.get(),
                keep_desktop=keep_var.get(), restore_geometry=geo_var.get(),
                tile_all_screens=all_screens_var.get(), emit=emit)
        refresh()

    ttk.Button(right, text="原位恢复（推荐）", width=16,
               command=lambda: do(False)).pack(pady=(0, 6))
    ttk.Button(right, text="按屏幕平铺", width=16,
               command=lambda: do(True)).pack(pady=(0, 12))
    ttk.Button(right, text="刷新列表", width=16, command=refresh).pack(pady=(0, 20))

    above_var = tk.BooleanVar(value=False)
    keep_var = tk.BooleanVar(value=False)
    dialogs_var = tk.BooleanVar(value=False)
    geo_var = tk.BooleanVar(value=True)
    all_screens_var = tk.BooleanVar(value=False)
    ttk.Checkbutton(right, text="写回原几何(保位置)", variable=geo_var).pack(anchor=tk.W, pady=2)
    ttk.Checkbutton(right, text="平铺时跨整个桌面", variable=all_screens_var).pack(anchor=tk.W, pady=2)
    ttk.Checkbutton(right, text="同时置顶(above)", variable=above_var).pack(anchor=tk.W, pady=2)
    ttk.Checkbutton(right, text="保留原工作区", variable=keep_var).pack(anchor=tk.W, pady=2)
    ttk.Checkbutton(right, text="包含对话框窗口", variable=dialogs_var).pack(anchor=tk.W, pady=2)
    ttk.Label(right, text="平铺列数 / 间距(留空自动)：").pack(anchor=tk.W, pady=(10, 0))
    cols_var = tk.StringVar()
    gap_var = tk.StringVar()
    entryframe = ttk.Frame(right)
    entryframe.pack(anchor=tk.W)
    ttk.Entry(entryframe, textvariable=cols_var, width=5).pack(side=tk.LEFT)
    ttk.Entry(entryframe, textvariable=gap_var, width=5).pack(side=tk.LEFT, padx=(6, 0))
    ttk.Label(right, text="\n提示：可在控制中心-快捷键\n把命令绑定为自定义快捷键",
              justify=tk.LEFT, foreground="#666666").pack(anchor=tk.W, pady=(16, 0))

    if not check_env(emit=emit):
        emit("依赖检查未通过，界面仍可打开但操作可能无效。")
    refresh()
    root.mainloop()
    return 0


# --------------------------------------------------------------------------
# 环境自检
# --------------------------------------------------------------------------
def doctor(emit=print):
    """拷到新机器后的第一件事：一次性确认能不能用、缺什么、下一步做什么。

    返回 0 表示环境可用，1 表示存在必须处理的问题。
    """
    emit("=== 麒麟批量窗口管理 · 环境自检 ===")
    ok = True
    emit("Python 版本：%s" % sys.version.split()[0])
    stype = os.environ.get("XDG_SESSION_TYPE", "")
    display = os.environ.get("DISPLAY", "")
    emit("XDG_SESSION_TYPE：%s" % (stype or "(未设置)"))
    emit("DISPLAY：%s" % (display or "(未设置)"))
    if stype.lower() == "wayland":
        emit("[失败] 当前是 Wayland 会话，wmctrl 无法操作窗口。")
        emit("       请注销，在登录界面选择不带 Wayland 字样的 X11 会话后重跑本命令。")
        ok = False
    if not display and stype.lower() != "wayland":
        emit("[提示] 未读到 DISPLAY；若你是在桌面的终端里运行的，可忽略。")

    for cmd, pkg, required in (("wmctrl", "wmctrl", True),
                               ("xprop", "x11-utils", True),
                               ("xdotool", "xdotool", False)):
        if has(cmd):
            emit("[OK] %-9s 已安装：%s" % (cmd, shutil.which(cmd)))
        elif required:
            emit("[失败] 缺少 %s，执行：sudo apt install %s" % (cmd, pkg))
            ok = False
        else:
            emit("[可选] %-9s 未安装，恢复兜底自动降级；建议 sudo apt install %s" % (cmd, pkg))
    try:
        import tkinter  # noqa: F401
        emit("[OK] python3-tk 可用，gui 子命令可启动")
    except ImportError:
        emit("[可选] python3-tk 未安装，gui 不可用，命令行模式不受影响")

    if not ok:
        emit("=== 结论：还不能运行，请先处理上面的 [失败] 项，再重跑 doctor ===")
        return 1

    rc, _, err = run(["wmctrl", "-lxp"])
    if rc != 0:
        emit("[失败] wmctrl -lxp 无法读取窗口列表：%s" % (err.strip() or "无报错信息"))
        emit("       多半是 X11 会话问题；执行 echo $XDG_SESSION_TYPE 与 echo $DISPLAY 核对。")
        emit("=== 结论：还不能运行 ===")
        return 1
    wins = list_windows()
    emit("[OK] 读取到 %d 个窗口（含最小化/其它工作区的窗口）" % len(wins))
    if wins:
        w = wins[0]
        emit("     示例窗口：%s class=%s hidden=%s 普通窗口=%s 边框=%s" %
             (w.wid, w.wm_class, w.hidden, w.is_normal, w.frame))
        if w.props():
            emit("[OK] xprop 属性可读，隐藏判定与平铺边框补偿可用")
        else:
            emit("[警告] xprop 未返回属性：功能仍可用，但隐藏数与边框补偿按默认值处理")
    cur, area = desktop_info()
    emit("[OK] 当前工作区 %s；虚拟桌面可用区域 %dx%d @ (%d,%d)" %
         (cur, area[2], area[3], area[0], area[1]))
    areas = screen_work_areas()
    if has("xrandr"):
        emit("[OK] 检测到 %d 块屏幕：%s" %
             (len(areas), ", ".join("%s %dx%d+%d+%d" % (s[0], s[3], s[4], s[1], s[2])
                                    for s in areas)))
    else:
        emit("[提示] 未找到 xrandr，多屏平铺将退化为单区域；建议 sudo apt install x11-xserver-utils")
    geoms = window_geometry()
    emit("[OK] 读取到 %d 个窗口的原几何（用于原位恢复）" % len(geoms))
    emit("=== 结论：环境可用，可以一次跑通 ===")
    emit("默认 show 为原位恢复：窗口位置、大小、所属屏幕都保持不变")
    emit("下一步①：python3 kylin_windows.py list")
    emit("下一步②：python3 kylin_windows.py show terminal --dry-run")
    emit("下一步③：去掉 --dry-run 正式执行；需要重排时才加 --tile")
    return 0


# --------------------------------------------------------------------------
# 命令行
# --------------------------------------------------------------------------
def main(argv=None):
    parser = argparse.ArgumentParser(
        description="银河麒麟 V10 SP1 批量恢复/平铺同一程序的所有窗口",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python3 kylin_windows.py doctor                 # 新机器首次自检\n"
               "  python3 kylin_windows.py list\n"
               "  python3 kylin_windows.py show terminal          # 原位恢复（推荐）\n"
               "  python3 kylin_windows.py show folder --tile     # 各屏幕内平铺\n"
               "  python3 kylin_windows.py show wps               # 任意应用\n"
               "  python3 kylin_windows.py show terminal,folder   # 多个应用\n"
               "  python3 kylin_windows.py gui")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("doctor", help="环境自检（拷到新机器后先跑这个）")
    sub.add_parser("list", help="列出窗口分组、窗口数与隐藏数")
    sub.add_parser("gui", help="打开图形选择界面")

    p = sub.add_parser("show", help="恢复指定分组的全部窗口")
    p.add_argument("group", help="terminal / folder / all / 任意 WM_CLASS 或标题关键字 / "
                                 "逗号分隔的多个分组与关键字")
    p.add_argument("--tile", action="store_true", help="按窗口原本所属屏幕分组平铺（默认不重排）")
    p.add_argument("--cols", type=int, default=None, help="平铺列数（默认自动 sqrt）")
    p.add_argument("--gap", type=int, default=GAP, help="平铺间距像素（默认 %d）" % GAP)
    p.add_argument("--no-restore-geometry", action="store_true",
                   help="不把窗口写回隐藏前的位置（默认会写回）")
    p.add_argument("--tile-all-screens", action="store_true",
                   help="把整个虚拟桌面当作一块大屏平铺（可能跨屏，默认关闭）")
    p.add_argument("--above", action="store_true", help="恢复后把窗口设为置顶")
    p.add_argument("--include-dialogs", action="store_true",
                   help="把对话框/工具窗口也一起恢复（默认只处理普通窗口）")
    p.add_argument("--keep-desktop", action="store_true",
                   help="不把其它工作区的窗口拉回当前工作区")
    p.add_argument("--dry-run", action="store_true", help="只打印将要执行的操作")

    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 0
    if args.cmd == "doctor":
        return doctor()
    if args.cmd == "gui":
        return launch_gui()
    if not check_env():
        return 1
    wins = list_windows()
    if args.cmd == "list":
        print("可操作的分组（预设别名 + 当前运行的每个 WM_CLASS）：")
        for name in all_group_names(wins):
            print("  " + describe(name, choose(name, wins)))
        geoms = window_geometry()
        areas = screen_work_areas()
        print("\n全部窗口明细（含原位置与所属屏幕）：")
        for w in wins:
            tags = []
            if w.hidden:
                tags.append("隐藏")
            if not w.is_normal:
                tags.append("非普通窗口")
            if w.maximized:
                tags.append("最大化")
            g = geoms.get(w.wid)
            pos = "%d,%d %dx%d" % g if g else "几何未知"
            if g:
                if spans_multiple_screens(g, areas):
                    pos += " [跨屏]"
                else:
                    idx = screen_for(g, areas)
                    pos += " [屏幕%d %s]" % (idx + 1, areas[idx][0])
            print("  %-12s d=%-2s %-18s %-22s %-28s %s" %
                  (w.wid, w.desktop, w.app, w.wm_class[:22], pos, w.title[:30]),
                  ("[" + ",".join(tags) + "]") if tags else "")
        print("\n提示：把上面任意一段 WM_CLASS 或窗口标题里的词当作 show 的参数即可。")
        print("      默认 show 会把窗口写回这里显示的原位置，双屏下不会跨屏。")
        return 0
    restore(choose(args.group, wins, args.include_dialogs), tile=args.tile,
            cols=args.cols, gap=max(0, args.gap), above=args.above,
            keep_desktop=args.keep_desktop,
            restore_geometry=not args.no_restore_geometry,
            tile_all_screens=args.tile_all_screens, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已取消")
    except RuntimeError as exc:
        print("[错误] %s" % exc)
        sys.exit(1)

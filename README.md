# 麒麟批量窗口管理工具（kylin_windows.py）

一次把**同一个应用的全部窗口**从最小化 / 其它工作区恢复出来，不用一个个点开。

**默认「原位恢复」：不改变窗口的位置、大小与所属屏幕。** 双屏下每块屏上的窗口留在原来的屏幕上，不会被挪动或横跨两屏。需要重新排布时才加 `--tile`，且平铺按屏幕分组、只在各自屏幕内部进行。

**支持的应用不限于终端和文件管理器**：WPS、Firefox / 浏览器、LibreOffice、文本编辑器、看图/归档工具等任何 X11 应用都可以，详见「支持哪些应用」一节。

---

## 1. 适用环境

| 项目 | 要求 |
| --- | --- |
| 系统 | 银河麒麟桌面操作系统 V10 SP1（UKUI），或其它遵守 EWMH 的 X11 桌面（KWin / Mutter / MATE / Xfce / openEuler UKUI 等） |
| 会话类型 | **必须 X11**。Wayland 会话下 wmctrl 无法操作窗口，登录时请选择不带 Wayland 字样的会话 |
| Python | Python 3（系统自带即可），**无需 pip 安装任何第三方库** |
| 系统依赖 | `wmctrl`、`x11-utils`（提供 xprop）必需；`xrandr`（`x11-xserver-utils`，多屏识别）、`xdotool`、`python3-tk` 可选 |

检查会话类型：`echo $XDG_SESSION_TYPE`，输出应为 `x11`（或空）。

---

## 2. 传输到另一台设备

运行只需要**单个文件** `kylin_windows.py`，不写注册表、不改系统配置、不生成配置文件，拷过去就能用。本 `README.md` 是说明书，建议一起拷过去备用（不拷也不影响运行）。

方式一：U 盘 / 网盘 / 企业微信文件传输，把 `kylin_windows.py` 复制到目标机器（例如 `~/tools/`）。

方式二：两台机器网络互通时用 scp：

```bash
# 在目标机器上先建目录
mkdir -p ~/tools
# 在源机器上执行（把 IP 换成目标机器地址）
scp kylin_windows.py 用户名@192.168.1.100:~/tools/
```

目标机器上完成一次性准备：

```bash
sudo apt install wmctrl x11-utils x11-xserver-utils xdotool python3-tk
chmod +x ~/tools/kylin_windows.py
python3 ~/tools/kylin_windows.py --help
```

> 离线环境：`wmctrl x11-utils x11-xserver-utils xdotool python3-tk` 可从麒麟软件源或安装光盘的 deb 包用 `sudo dpkg -i *.deb` 安装。若装不了 `xdotool` / `python3-tk` / `xrandr`，命令行核心功能仍可用（分别少了恢复兜底、图形界面、多屏识别，多屏时会退化为单区域）。

---

## 3. 第一次落地必做（按顺序，一次跑通的关键）

```bash
# ① 环境自检：确认会话类型、依赖、窗口列表、平铺区域都正常，并给出明确结论
python3 kylin_windows.py doctor

# ② 看一眼当前有哪些窗口、哪些应用、有多少被隐藏
python3 kylin_windows.py list

# ③ 先预演，确认选中了正确的窗口与原位置（不改动任何窗口）
python3 kylin_windows.py show terminal --dry-run

# ④ 真正执行：原位恢复所有终端窗口（位置、大小、屏幕都不变）
python3 kylin_windows.py show terminal

# ⑤ 换成文件夹窗口
python3 kylin_windows.py show folder

# ⑥ 只有在确实想重新排布时，才加 --tile（各屏幕内部平铺）
python3 kylin_windows.py show terminal --tile
```

`doctor` 会逐项打印 `[OK]` / `[可选]` / `[失败]` 并给出「环境可用」或「还不能运行」的**结论**，以及下一步该执行什么。只要结论是「环境可用」，后面的命令不需要再传输任何文件。若出现 `[失败]`，按它给出的那一句安装命令或会话切换提示处理，再重跑 `doctor` 即可，不需要重新传文件。

`list` 输出示例（含原位置与所属屏幕，方括号是状态标记）：

```
可操作的分组（预设别名 + 当前运行的每个 WM_CLASS）：
  terminal              窗口  4 个，其中隐藏 2 个
  folder                窗口  3 个，其中隐藏 1 个

全部窗口明细（含原位置与所属屏幕）：
  0x01000001  d=0  mate-terminal  mate-terminal.Mate-terminal  100,100 800x600 [屏幕1 DP-1]   终端 1
  0x01000002  d=-1 mate-terminal  mate-terminal.Mate-terminal  900,200 800x600 [屏幕1 DP-1]   终端 2  [隐藏]
  0x01000003  d=0  mate-terminal  mate-terminal.Mate-terminal  2000,100 800x600 [屏幕2 HDMI-1] 终端 3
  0x02000001  d=1  peony          peony.Peony                  300,300 700x500 [屏幕1 DP-1]   我的文档
  ...
```

把明细里任意一段 WM_CLASS 或标题里的词，直接当作 `show` 的参数即可；默认 `show` 会把窗口写回这里列出的原位置。

---

## 4. 命令与参数

| 命令 | 作用 |
| --- | --- |
| `doctor` | 环境自检：会话类型、依赖、屏幕数量、窗口列表、属性读取，输出可用/不可用结论 |
| `list` | 列出动态应用分组、窗口数、隐藏数，以及每个窗口的 ID / 工作区 / WM_CLASS / 原位置 / 所属屏幕 |
| `show <分组>` | **原位恢复**该分组所有窗口：位置、大小、所属屏幕全部保持隐藏前的状态（推荐） |
| `show <分组> --tile` | 按窗口原本所属屏幕分组，在各自屏幕内部网格平铺，绝不跨屏 |
| `gui` | 打开图形界面，点选分组并点击「原位恢复（推荐）」/「按屏幕平铺」 |

`show` 的完整参数：

| 参数 | 说明 |
| --- | --- |
| `--tile` | 按屏幕分组平铺（默认不重排，保持原位） |
| `--no-restore-geometry` | 不把窗口写回隐藏前的位置（**默认会写回**，这是防止位置漂移的关键） |
| `--tile-all-screens` | 把整个虚拟桌面当作一块大屏平铺，可能产生跨屏窗口（默认关闭） |
| `--cols N` | 平铺列数，默认按 `sqrt(窗口数)` 自动决定 |
| `--gap N` | 平铺间距像素，默认 12；窗口装饰较厚时可加大 |
| `--above` | 恢复后把整组窗口设为「置顶」，真正浮在所有应用之上 |
| `--include-dialogs` | 连对话框/工具窗口一起恢复（默认只处理普通顶层窗口） |
| `--keep-desktop` | 不把其它工作区的窗口拉回当前工作区 |
| `--dry-run` | 只打印将要执行的操作（含原位置与目标位置），一条写命令都不发 |

常用组合：

```bash
python3 kylin_windows.py show wps                        # 原位恢复 WPS 所有窗口
python3 kylin_windows.py show terminal,folder            # 一次选多个应用，各自留在原屏
python3 kylin_windows.py show all                        # 所有应用的所有窗口
python3 kylin_windows.py show firefox --above            # 恢复并强制置顶
python3 kylin_windows.py show wps --tile --cols 2        # 需要重排时：在各自屏幕内平铺
python3 kylin_windows.py gui                            # 图形界面
```

---

## 5. 支持哪些应用？

**结论：任意应用都支持，工具本身没有应用白名单。**

识别窗口靠的是 X11 标准的 `WM_CLASS` 属性。三种选择方式：

1. **动态分组**：`list` 和 `gui` 会自动把当前正在运行的每个 `WM_CLASS` 列成一个可选分组。开着 WPS、Firefox、LibreOffice，界面里就会出现 `wps`、`firefox`、`libreoffice` 等条目，直接点选即可。
2. **预设别名**：`terminal`（覆盖 mate-terminal / gnome-terminal / xfce4-terminal / qterminal / konsole / xterm 等）、`folder`（覆盖 peony / nautilus / caja / nemo / pcmanfm / thunar 等）。这只是省得你查 class 名，不是限制。
3. **任意关键字与多应用**：`show <关键字>` 匹配 WM_CLASS 或窗口标题（支持中文）；逗号分隔可一次选多个，如 `show terminal,folder,wps`；`show all` 处理全部窗口。

如果某个程序的名字没被预设别名命中，跑一次 `list` 查到它的 `WM_CLASS`，把那段字符传给 `show` 就行。**注意预设别名是"子串匹配"**：`terminal` 别名里含 `terminal`、`xterm` 等短词，若某个文档窗口标题里正好带这些词，也会被一起选中。遇到误抓时，改用 `list` 里显示的完整 class 名（如 `wps`、`peony`）当参数即可，或先用 `--dry-run` 核对选中清单。

也可以编辑脚本顶部的 `GROUPS` 字典，把常用的应用加成自己的别名：

```python
GROUPS = {
    "terminal": [...],
    "folder": [...],
    "office": ["wps", "libreoffice", "soffice"],   # 自定义别名
}
```

**边界情况（不是缺陷，是 X11 层面的事实）：**

- **标签页不是窗口**：浏览器、终端、WPS 里用「标签页」打开的多个页面，属于同一个顶层窗口，脚本无法把它们拆成独立窗口，只能用平铺或分屏处理不同的顶层窗口。
- **同一 class 会一起被选中**：例如多个 Firefox 窗口、多个 WPS 文档窗口 class 相同，会一次性全部恢复；若只想挑其中一个，可以用窗口标题里的独特词作为关键字。
- **对话框默认被忽略**：默认只处理 `_NET_WM_WINDOW_TYPE_NORMAL` 的普通窗口，避免把「另存为」等弹窗拉去平铺；需要时用 `--include-dialogs`。
- **JDK/Swing、Electron 类应用**：只要窗口管理器正常提供 WM_CLASS 就能识别；少数自绘窗口可能没有装饰边框，脚本会按 `_NET_FRAME_EXTENTS` 自动补偿平铺尺寸。

---

## 5.1 双屏 / 多显示器行为（重点）

早期版本用 `wmctrl -d` 的 `WA:` 区域算平铺网格，而双屏扩展模式下 `WA` 是**合并后的整个虚拟桌面**（例如 3840×1080），于是窗口会被重新排布到大矩形里，出现位置改变、窗口横跨两块屏的情况。现已修正：

| 行为 | 现在的实现 |
| --- | --- |
| 默认 `show` | **完全不设置几何**。恢复前用 `wmctrl -lG` 记录每个窗口隐藏前的 x/y/宽/高，恢复后用 `wmctrl -e` 原样写回，连副屏的全局坐标（如 x=2000）都保留 |
| 恢复最小化 | 优先 `wmctrl -i -a` 让窗口管理器自己解除最小化（保留几何）；仅当窗口仍隐藏才 `remove,hidden`，最后才用 `xdotool windowmap`。避免直接 windowmap 被当成新窗口重新摆位 |
| `--tile` | 用 `xrandr` 解析每块屏的矩形，按窗口中心点判断它原本属于哪块屏，**只在那一块屏内部平铺**，窗口不会被挪到另一块屏、也不会跨屏 |
| 原本就跨屏的窗口 | `--tile` 时识别出来并保持原几何，不强行塞进单屏 |
| 最大化窗口 | 原位恢复时跳过几何写回，保持最大化状态不被打断 |
| 任务栏遮挡 | 从 `DG` 与 `WA` 的差值估算主屏面板高度，平铺时自动避开 |

`list` 会打印每个窗口的原位置和所属屏幕，`--dry-run` 会打印恢复/平铺后的目标位置，执行前可先核对。

> 如果确实想把多个窗口铺满整个虚拟桌面（允许跨屏），显式加 `--tile-all-screens`，这是旧行为，默认关闭。

---

## 6. 绑定成快捷键（一劳永逸）

控制中心 → 快捷键 → 自定义快捷键 → 添加，命令栏填写**绝对路径**：

| 建议快捷键 | 命令 |
| --- | --- |
| `Ctrl+Alt+1` | `/usr/bin/python3 /home/你的用户名/tools/kylin_windows.py show terminal` |
| `Ctrl+Alt+2` | `/usr/bin/python3 /home/你的用户名/tools/kylin_windows.py show folder` |
| `Ctrl+Alt+3` | `/usr/bin/python3 /home/你的用户名/tools/kylin_windows.py gui` |

**重要**：如果你之前按旧版说明绑定过带 `--tile` 的命令，请把 `--tile` 去掉，否则每次触发都会重新排布窗口（这正是位置漂移、跨屏的原因）。只有确实想重排时才在命令里保留 `--tile`。

注意 `Ctrl+Alt+T` 已被系统占用（打开终端），`Win+Tab` 是多任务视图，不要冲突。

麒麟官方原有的窗口快捷键仍可配合使用：`Alt+Tab` 切换窗口、`Alt+M` 在最大化窗口间切换、`Win+Tab` 多任务视图、拖窗口到屏幕边缘自动半屏/四分屏。

---

## 7. 常见问题排查

| 现象 | 处理 |
| --- | --- |
| 恢复后窗口位置变了 / 双屏下窗口横跨两块屏 | 多半是命令里带了 `--tile`，或按旧版说明绑定了快捷键。**去掉 `--tile`** 使用原位恢复；确认用 `list` 查看原位置、`--dry-run` 预演 |
| `xrandr` 不可用、多屏被当成一块屏 | `sudo apt install x11-xserver-utils`；`doctor` 会打印检测到的屏幕数量，正常应显示 2 块 |
| 任何"没反应 / 不确定能不能用" | **先跑 `python3 kylin_windows.py doctor`**，它会直接给出缺什么、该执行哪条命令 |
| 提示 `wmctrl -lxp 执行失败` 或「Cannot get client list properties」 | 多半是 Wayland 会话或 DISPLAY 未设置。执行 `echo $XDG_SESSION_TYPE` 与 `echo $DISPLAY` 确认，改用 X11 会话 |
| 提示缺少 wmctrl / xprop | `sudo apt install wmctrl x11-utils` |
| 某个最小化的窗口没被恢复 | 先跑 `list` 看它是否出现；若 `wmctrl -l` 里也没有，说明该窗口管理器未把它列入 `_NET_CLIENT_LIST`，此时请确认 xdotool 已安装（`xdotool search --class 应用名` 可交叉验证） |
| 平铺后窗口略有重叠或压到任务栏 | 加大间距：`--gap 20`；脚本默认已按 `wmctrl -d` 的 `WA:` 可用区域排布（已扣除任务栏），并按 `_NET_FRAME_EXTENTS` 减去边框/标题栏 |
| 平铺后窗口还是最大化状态 | 脚本会先移除 `maximized_vert/horz` 和 `fullscreen` 再设置几何；个别应用自身强制最大化时可用 `--cols 1` 规避 |
| `gui` 提示缺 python3-tk | `sudo apt install python3-tk`，或直接用命令行模式 |
| 想撤销「置顶」 | `--above` 是窗口管理器状态，重跑不带该参数不会自动取消。用下方「批量取消置顶」命令，或注销重新登录 |
| 执行后打印 `[警告] N 条命令未被窗口管理器接受` | 通常是有窗口在操作过程中刚被关闭；脚本会列出具体命令，重跑 `list` 确认后再次执行即可 |

**批量取消置顶**（对所有窗口生效，可直接复制）：

```bash
for id in $(wmctrl -l | awk '{print $1}'); do wmctrl -i -r "$id" -b remove,above; done
```

---

## 8. 实现原理（便于自行修改）

遵守 EWMH 规范，通过命令行工具读写窗口属性，不注入任何进程、不需要 root：

1. `wmctrl -lxp` 读 `_NET_CLIENT_LIST`，得到窗口 ID、工作区、PID、WM_CLASS、标题；
2. `wmctrl -lG` 记录每个窗口隐藏前的几何（读与写都用 wmctrl，坐标语义自洽，双屏全局坐标也能原样还原）；
3. `xprop -id <id> _NET_WM_STATE _NET_WM_WINDOW_TYPE _NET_FRAME_EXTENTS` 取回隐藏状态、窗口类型、最大化状态、装饰边框尺寸（每个窗口只查一次并缓存）；
4. `xrandr` 解析每块显示器的矩形，`wmctrl -d` 的 `DG`/`WA` 差值估算主屏面板高度；`--tile` 时按窗口中心点归屏，在各自屏幕内算网格；
5. 逐窗口： `-t <当前桌面>` 拉回工作区 → `wmctrl -i -a` 标准激活（WM 自己解除最小化，保留几何）→ 仍隐藏才 `remove,hidden`，最后才 `xdotool windowmap` → `xdotool windowraise` 提升层叠 → 可选 `-b add,above`；
6. 几何：默认用 `-e 0,x,y,w,h` 把第 2 步记录的原值原样写回（最大化窗口跳过）；`--tile` 时先移除 `maximized_*`/`fullscreen`，再按本屏格子设置几何（格子外框尺寸减去边框）；
7. 最后一次激活把焦点落在组内最后一个窗口；任何未被窗口管理器接受的 wmctrl 命令会被汇总成 `[警告]` 打印出来，便于一次定位。

`--dry-run` 只执行只读查询（含原位置与目标位置的计算），不会发出任何窗口写命令。

---

## 9. 从旧版本升级（已装过旧版的设备）

只需要**替换 `kylin_windows.py` 这一个文件**，不需要重新配置任何东西：

```bash
cd ~/tools
git pull                      # 如果是从 GitHub clone 的
# 或直接重新拷贝 / 下载 kylin_windows.py 覆盖
```

然后**务必做一件事**：打开控制中心 → 快捷键，把自定义命令里的 `--tile` 删掉（旧版推荐过 `show terminal --tile`，它会重新排布窗口、导致双屏跨屏）。改完后执行一次 `doctor` 和 `list` 确认屏幕数量与窗口原位置即可。

---

## 10. 卸载

直接删除 `kylin_windows.py` 即可；若配置过自定义快捷键，到控制中心里删掉对应条目。工具不写系统配置、不开后台服务、不联网。

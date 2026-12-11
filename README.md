# 麒麟批量窗口管理工具（kylin_windows.py）

一次把**同一个应用的全部窗口**从最小化 / 其它工作区恢复出来，并整齐平铺在当前桌面，不用一个个点开。

**支持的应用不限于终端和文件管理器**：WPS、Firefox / 浏览器、LibreOffice、文本编辑器、看图/归档工具等任何 X11 应用都可以，详见「支持哪些应用」一节。

---

## 1. 适用环境

| 项目 | 要求 |
| --- | --- |
| 系统 | 银河麒麟桌面操作系统 V10 SP1（UKUI），或其它遵守 EWMH 的 X11 桌面（KWin / Mutter / MATE / Xfce / openEuler UKUI 等） |
| 会话类型 | **必须 X11**。Wayland 会话下 wmctrl 无法操作窗口，登录时请选择不带 Wayland 字样的会话 |
| Python | Python 3（系统自带即可），**无需 pip 安装任何第三方库** |
| 系统依赖 | `wmctrl`、`x11-utils`（提供 xprop）必需；`xdotool`、`python3-tk` 可选 |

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
sudo apt install wmctrl x11-utils xdotool python3-tk
chmod +x ~/tools/kylin_windows.py
python3 ~/tools/kylin_windows.py --help
```

> 离线环境：`wmctrl x11-utils xdotool python3-tk` 可从麒麟软件源或安装光盘的 deb 包用 `sudo dpkg -i *.deb` 安装。若装不了 `xdotool` / `python3-tk`，命令行核心功能仍可用（只是少了恢复兜底和图形界面）。

---

## 3. 第一次落地必做（按顺序，一次跑通的关键）

```bash
# ① 环境自检：确认会话类型、依赖、窗口列表、平铺区域都正常，并给出明确结论
python3 kylin_windows.py doctor

# ② 看一眼当前有哪些窗口、哪些应用、有多少被隐藏
python3 kylin_windows.py list

# ③ 先预演，确认选中了正确的窗口（不改动任何窗口）
python3 kylin_windows.py show terminal --tile --dry-run

# ④ 真正执行：恢复所有终端窗口并平铺
python3 kylin_windows.py show terminal --tile

# ⑤ 换成文件夹窗口
python3 kylin_windows.py show folder --tile
```

`doctor` 会逐项打印 `[OK]` / `[可选]` / `[失败]` 并给出「环境可用」或「还不能运行」的**结论**，以及下一步该执行什么。只要结论是「环境可用」，后面的命令不需要再传输任何文件。若出现 `[失败]`，按它给出的那一句安装命令或会话切换提示处理，再重跑 `doctor` 即可，不需要重新传文件。

`list` 输出示例（方括号是状态标记）：

```
可操作的分组（预设别名 + 当前运行的每个 WM_CLASS）：
  terminal              窗口  4 个，其中隐藏 2 个
  folder                窗口  3 个，其中隐藏 1 个
  wps                   窗口  2 个，其中隐藏 0 个
  firefox               窗口  1 个，其中隐藏 1 个

全部窗口明细（方括号为状态标记）：
  0x01000001  d=0  mate-terminal  mate-terminal.Mate-terminal   终端 1
  0x01000002  d=-1 mate-terminal  mate-terminal.Mate-terminal   终端 2  [隐藏]
  0x02000001  d=1  peony          peony.Peony                  我的文档
  ...
```

把明细里任意一段 WM_CLASS 或标题里的词，直接当作 `show` 的参数即可。

---

## 4. 命令与参数

| 命令 | 作用 |
| --- | --- |
| `doctor` | 环境自检：会话类型、依赖、窗口列表、属性读取、平铺区域，输出可用/不可用结论 |
| `list` | 列出动态应用分组、窗口数、隐藏数，以及每个窗口的 ID / 工作区 / WM_CLASS / 标题 |
| `show <分组>` | 恢复该分组所有窗口（不解散原有堆叠，仅全部浮到上层） |
| `show <分组> --tile` | 恢复并按网格平铺，互不遮挡（最常用的模式） |
| `gui` | 打开图形界面，点选分组并点击「全部显示」/「恢复并平铺」 |

`show` 的完整参数：

| 参数 | 说明 |
| --- | --- |
| `--tile` | 恢复后网格平铺 |
| `--cols N` | 平铺列数，默认按 `sqrt(窗口数)` 自动决定 |
| `--gap N` | 平铺间距像素，默认 12；窗口装饰较厚时可加大 |
| `--above` | 恢复后把整组窗口设为「置顶」，真正浮在所有应用之上 |
| `--include-dialogs` | 连对话框/工具窗口一起恢复（默认只处理普通顶层窗口） |
| `--keep-desktop` | 不把其它工作区的窗口拉回当前工作区 |
| `--dry-run` | 只打印将要执行的操作，一条写命令都不发 |

常用组合：

```bash
python3 kylin_windows.py show wps --tile --cols 2       # 只平铺 WPS
python3 kylin_windows.py show terminal,folder,wps --tile # 一次选多个应用
python3 kylin_windows.py show all --tile                 # 所有应用的所有窗口
python3 kylin_windows.py show firefox --above            # 恢复并强制置顶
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

## 6. 绑定成快捷键（一劳永逸）

控制中心 → 快捷键 → 自定义快捷键 → 添加，命令栏填写**绝对路径**：

| 建议快捷键 | 命令 |
| --- | --- |
| `Ctrl+Alt+1` | `/usr/bin/python3 /home/你的用户名/tools/kylin_windows.py show terminal --tile` |
| `Ctrl+Alt+2` | `/usr/bin/python3 /home/你的用户名/tools/kylin_windows.py show folder --tile` |
| `Ctrl+Alt+3` | `/usr/bin/python3 /home/你的用户名/tools/kylin_windows.py gui` |

注意 `Ctrl+Alt+T` 已被系统占用（打开终端），`Win+Tab` 是多任务视图，不要冲突。

麒麟官方原有的窗口快捷键仍可配合使用：`Alt+Tab` 切换窗口、`Alt+M` 在最大化窗口间切换、`Win+Tab` 多任务视图、拖窗口到屏幕边缘自动半屏/四分屏。

---

## 7. 常见问题排查

| 现象 | 处理 |
| --- | --- |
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
2. `xprop -id <id> _NET_WM_STATE _NET_WM_WINDOW_TYPE _NET_FRAME_EXTENTS` 一次取回隐藏状态、窗口类型、装饰边框尺寸（每个窗口只查一次并缓存）；
3. `wmctrl -d` 的 `WA:` 字段给出扣除面板后的可用区域，据此算网格；
4. 逐窗口： `-t <当前桌面>` 拉回工作区 → `xdotool windowmap` + `wmctrl -b remove,hidden` 解除最小化 → `wmctrl -i -a` 激活并 `xdotool windowraise` 提升层叠 → 可选 `-b add,above` → `-b remove,maximized_*` 后 `-e 0,x,y,w,h` 设置几何（宽高减去边框）；
5. 最后一次激活把焦点落在组内最后一个窗口；任何未被窗口管理器接受的 wmctrl 命令会被汇总成 `[警告]` 打印出来，便于一次定位。

`--dry-run` 只执行第 1~3 步的只读查询，不会发出任何窗口写命令。

---

## 9. 卸载

直接删除 `kylin_windows.py` 即可；若配置过自定义快捷键，到控制中心里删掉对应条目。工具不写系统配置、不开后台服务、不联网。

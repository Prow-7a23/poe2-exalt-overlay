<div align="center">

<a href="README.md"><img src="docs/images/tabs/en_idle.svg" alt="English" height="40"/></a>&nbsp;<a href="README.tr.md"><img src="docs/images/tabs/tr_idle.svg" alt="Türkçe" height="40"/></a>&nbsp;<a href="README.zh-CN.md"><img src="docs/images/tabs/zh_active.svg" alt="简体中文" height="40"/></a>

# PoE2 Exalt Overlay（简体中文版）

**《流放之路 2》(Path of Exile 2 / PoE 2) Windows 端崇高石 (Exalted Orb) 实时查价悬浮窗、引路石 (Waystone) / Trade2 检索、装备提升查找器、制作建议与商店定价监控工具**

[![Release](https://img.shields.io/github/v/release/akinba/poe2-exalt-overlay?color=E6B84C&label=Release)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/akinba/poe2-exalt-overlay/total?color=3DDC84&label=Downloads)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![UI](https://img.shields.io/badge/UI-PySide6-41CD52)
[![License: MIT](https://img.shields.io/github/license/akinba/poe2-exalt-overlay?color=blue)](LICENSE)
[![Discussions](https://img.shields.io/github/discussions/akinba/poe2-exalt-overlay?color=purple&label=Discussions)](https://github.com/akinba/poe2-exalt-overlay/discussions)

### ⬇️ [下载 Windows 安装程序 (`PoE2-Exalt-Overlay-Setup.exe`)](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Setup.exe) · [便携版 ZIP](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Portable-Windows.zip) · [全部版本](https://github.com/akinba/poe2-exalt-overlay/releases/latest)

</div>

---

> [!NOTE]
> **`v1.18.0` 功能总览：** 实时三语界面（**简体中文**、**English**、**Türkçe**）+ **11 种 PoE 2 官方客户端剪贴板语言**（`EN/TR/FR/DE/PT/RU/TH/TW/ES/KR/JP`）、**`S/A/B/C` 评分与 `▲/▼` D4 对比差值**、**`< | = | >` 比较切换按钮**、**游戏内仓库高亮 / 热力图与改价阶梯 (Reprice Ladder)**、**250 字符 RegEx 构建器**、**高价值掉落提醒与可选快捷回复**、**`Client.txt` 刷图会话追踪与 Mini-HUD**、**Build 配置（支持 PoB2 / `.build` 导入）**、**交易利润账本 (Profit Ledger)**、**Craft EV 与引路石/碑牌评级**、**`F5` 回藏身处快捷键**、**`poe2db.tw` 备用数据源** 以及 **SHA-256 自动更新器**。

---

## ✨ 核心功能

### 1. 游戏内实时查价悬浮窗 (`Ctrl + D`)
- **混合精准估价引擎**：符文、灵魂核心、通货、碎片、精华、预兆与暗金通过 **`poe.ninja`** 实时报价（不可用时自动回退 **`poe2db.tw`**）；稀有/魔法装备、技能宝石及引路石直接请求官方 **`/api/trade2`** 实时挂单（同步神圣石/混沌石换算）。
- **11 种官方 PoE 2 客户端语言**：自动识别并标准化 **英、土、法、德、葡、俄、泰、繁中、西、韩、日** 客户端复制的物品文本。
- **深度装备与 DPS 解析**：计算 **Q20 投影 DPS** (`Total DPS`、`Q20`、`pDPS`、`eDPS`)、暴击/攻速、护甲/闪避/护盾/精魂、符文插槽、词缀阶级 (`P T2`/`S T1`)、同词缀前后缀合并 (`P+S`) 及装备/地图词缀消歧。
- **`S/A/B/C` 评分与 `▲/▼` D4 对比**：显示 `S/A/B/C` 装备评分及与当前穿戴装备的 **`▲/▼` 差值**，并在下方提供单行 **抗性/属性/精魂** 校验条（`CAP BREAK!`、`REQ FAIL` 或 `All Caps OK`）。
- **`< | = | >` 比较切换与窗口位置记忆**：每个筛选行可在 `>` / `=` / `<` 间切换；完整支持 **210+ `Grants Skill`**、陷阱 (`weapon.trap`)、`fractured`/`desecrated`/`rune`/`enchant`/`crafted`/`sanctum` 词缀与反向词缀，并自动记忆上次悬浮窗位置。
- **引路石 (`T1–16`) 与魔法物品支持**：解析 `Monster Level`、`Revives Available`、`Pack Size`、`Waystone Drop Chance` 并使用 `map.waystone` + 整数 `map_filters` (`TIER` / `MAP` 标签)。
- **悬停物品预览、`网页 ↗` 与一键 `藏身处`**：悬停任意挂单显示不抢焦点的 PoE 2 详情预览窗（`P#`/`S#` 阶级、图标/符文、彩色数值、手续费、卖家账号），配合独立 **`网页 ↗`** 与 **`藏身处` / `密语`** 按钮。

<div align="center">
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/zh/overlay_rare.png" alt="稀有弓查价悬浮窗预览" width="400"/>
      <br/>
      <sub><b>稀有装备悬浮窗：</b>Q20 DPS、词缀阶级 (<code>P T1</code>/<code>P T2</code>)、<code>&lt; | = | &gt;</code> 切换与 <code>网页 ↗</code> / <code>藏身处</code> 按钮。</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/zh/overlay_waystone.png" alt="魔法引路石查价悬浮窗预览" width="400"/>
      <br/>
      <sub><b>魔法引路石悬浮窗：</b>地图摘要栏、精确 <code>T1</code> 阶级过滤 (<code>map_filters</code>) 与可选 <code>MAP</code> 词缀。</sub>
    </td>
  </tr>
</table>
<br/>
<img src="docs/images/zh/item_preview_popup.png" alt="PoE 2 悬停物品预览弹窗" width="500"/>
<br/>
<sub><b>悬停物品预览窗：</b>不抢焦点的 PoE 2 详情悬浮框，展示图标与符文孔、彩色元素数值、<code>P#</code>/<code>S#</code> 词缀阶级、手续费及卖家账号。</sub>
</div>

### 2. 通货/暗金实时行情与堆叠计算
- **一键市集报价**：对符文、灵魂核心、通货、碎片或暗金按 **`Ctrl + D`** 显示单价、堆叠总价、7 天趋势图与一键复制 `~b/o` 备注。
- **未鉴定暗金范围查询**：列出同基底所有可能开出的暗金及崇高石价格区间。

<div align="center">
  <img src="docs/images/zh/overlay_rune.png" alt="符文堆叠行情悬浮窗" width="480"/>
  <br/>
  <sub><b>通货行情悬浮窗：</b>实时崇高石价格、堆叠总价、7 天趋势曲线与一键复制定价备注。</sub>
</div>

### 3. 装备纸娃娃、提升搜索与 Build 配置 (`PoB2 / .build`)
- **纸娃娃与分部位管理**：可视化管理当前穿戴装备，通过 **最高预算**、**等级上限**、**最小提升幅度**、**装备/武器名称自动补全** 及双模式 **自定义词缀搜索工作室** 查找提升。
- **Build 配置与 PoB2 / `.build` 导入**：内置 6 套预设（`Deadeye Lightning`、`Titan Slam`、`Witch Minions`、`Stormweaver ES`、`Invoker Crit`、`Custom`），支持 **PoB2** 分享码与 `.build` 文件（3 套武器组、`-60%` 元素抗性惩罚、`0%` 混沌惩罚），可从已装备物品同步并在提升搜索与悬浮窗中实时提示破抗/缺属性/缺精魂。
- **优缺点对比 + 悬停预览 & 藏身处**：直观排序候选装备并附带 `Trade ↗` 与 `藏身处` 快捷按钮。

<div align="center">
  <img src="docs/images/zh/dashboard_upgrade.png" alt="装备提升搜索面板" width="840"/>
  <br/>
  <sub><b>装备提升面板：</b>限制预算、等级与抗性安全约束，保留核心赋予技能（如 <code>Grants Skill: Parry</code>），悬停预览并一键下单。</sub>
</div>

### 4. 商店监控、仓库热力图、改价阶梯与利润账本 (`我的商店`)
- **游戏内自查定价 (`Ctrl + D`)**：读取 `Note: ~price / ~b/o` 并对比市场中位价（**严重偏低 / 偏低 / 合理 / 略贵 / 偏高**）。
- **全店巡检、仓库高亮/热力图与改价阶梯**：批量扫描摊位（`Player#1234`，自动排除本人），在游戏仓库格上叠加 **高亮与热力图**，并为滞销（`48h+`）物品生成 **Reprice Ladder** 降价阶梯建议。
- **交易利润账本 (`销售账本` 子标签)**：通过 SHA-256 内容指纹去重（避免改价/移动被误判为已售，最高保留 `500` 条成交记录），汇总 **今日 / 7 天 / 赛季 / 净收益 / 平均售出耗时**（Ex 与 Div），支持手动编辑 **制作成本 (Ex)** 并联动 **会话追踪**。

<div align="center">
  <img src="docs/images/zh/dashboard_shop.png" alt="商店定价监控面板" width="840"/>
  <br/>
  <sub><b>我的商店监控面板：</b>审计所有售卖页签、查看仓库热力图与改价阶梯，并在利润账本中追踪净收益。</sub>
  <br/><br/>
  <img src="docs/images/zh/overlay_shop_compare.png" alt="个人标价与市场中位价对比横幅" width="400"/>
  <br/>
  <sub><b>自查比价横幅：</b>直接对比当前标价 (<code>95.0 Ex</code>) 与市场中位价并给出建议标价。</sub>
</div>

### 5. 实时市集浏览器与可自定义布局 (`市集浏览`)
- **PoE 2 全品类行情浏览**：检索通货、符文、灵魂核心、碎片、精华、预兆、深渊骨头与暗金分类，查看 7 日涨跌与交易量。
- **自由调整布局**：列宽、分栏分隔条与窗口大小均可调节并自动保存，支持一键 **重置布局**。

<div align="center">
  <img src="docs/images/zh/dashboard_market.png" alt="PoE 2 市集浏览器界面" width="840"/>
  <br/>
  <sub><b>市集浏览器：</b>实时崇高石/神圣石/混沌石汇率与可检索的 PoE 2 全品类行情表。</sub>
</div>

### 6. 制作建议 (`制作建议`) — Craft EV 与引路石/碑牌评级
- **一键分析装备潜力**：识别前后缀空位、缺失品质（`%20`）、空符文槽、**未揭示亵渎词缀**（`Well of Souls`）及锁定状态（`Sanctified` / `Corrupted`）。
- **Craft EV 对比与风险提示**：按实时价格对比 `普通 / 高阶 (ilvl 35+) / 完美 (ilvl 50+) 崇高石` 与现行预兆（未公开/亵渎权重明确标注 `Est./?`），对 `混沌/剥离/瓦尔` 与低 `ilvl <= 35` 强化发出警告，并提供 **引路石与先驱碑牌** 收益/安全性评级（`Exalt / Desecrate / Vaal / Run As-Is / Bulk-Sell`，含 T15–T16 与 4 词缀腐化枢纽检查）。

<div align="center">
  <img src="docs/images/zh/dashboard_craft.png" alt="制作建议界面预览" width="840"/>
  <br/>
  <sub><b>制作建议面板：</b>前后缀空位、Craft EV 对比、引路石/碑牌评级、灵魂之井检测及实时通货成本。</sub>
</div>

### 7. 250 字符 RegEx 构建器、掉落提醒与快捷回复
- **RegEx 构建器 (`RegEx`)**：用危险/掉落词条标签快速生成符合游戏内 **250 字符** 上限的搜索正则（支持从 **Build 预设** 一键同步）。
- **高价值提醒与可选快捷回复**：对高价值掉落或密语触发声光提醒，并提供纯手动/可选的快捷回复模板。

### 8. `Client.txt` 会话追踪、`F5` 回藏身处、游戏内主控面板 (`F9`) 与 Mini-HUD
- **会话追踪 (`会话`)**：以字节偏移增量读取 `Client.txt`（支持日志轮转/截断与 EN/TR + 区域 ID 回退，传送门重进防重复计数），统计 **当前地图耗时、图/时、Div/时、藏身处占比、死亡次数、升级数**。
- **游戏内覆盖面板 (`F9` / `Esc`) 与悬浮 Mini-HUD**：在 **无边框窗口 / 窗口模式** 下按 **`F9`** 置顶呼出主控面板；悬浮 **Mini Bar** 提供紧凑会话遥测芯片（`1 Div`、`地图耗时`、`图/时`、`最近成交`）。
- **`F5` 回藏身处快捷键**：游戏处于前台时一键发送 `/hideout`，并结合 `Client.txt` 记录最后所在城镇。

<div align="center">
  <img src="docs/images/zh/ingame_dock.png" alt="游戏内悬浮快捷条预览" width="520"/>
  <br/>
  <sub><b>游戏内悬浮快捷条：</b>仅在 PoE 2 处于前台时自动显示 — 一键切换功能页、<code>F9</code> 面板与可选 Session Mini-HUD。</sub>
</div>

### 9. 实时多语言界面切换 (`Türkçe / English / 简体中文`)
- 在 **设置 → `Dil / Language / 语言`** 中实时切换三语界面与分析引擎，无需重启。

<div align="center">
  <img src="docs/images/zh/dashboard_settings.png" alt="多语言设置面板预览" width="840"/>
  <br/>
  <sub><b>设置面板：</b>实时语言切换、快捷键、<code>Client.txt</code> 路径、Session Mini-HUD 开关、透明度与账号设置。</sub>
</div>

---

## 🚀 快速开始 (Windows 10 / 11)

> [!IMPORTANT]
> 请将《流放之路 2》显示模式设为 **无边框窗口 (Windowed Fullscreen)** 或 **窗口模式 (Windowed)**。独占全屏模式下悬浮窗无法置顶显示。

### 方案 1：Windows 安装向导（`Setup.exe`，推荐）
1. 前往 [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) 下载最新 **`PoE2-Exalt-Overlay-Setup.exe`**。
2. 无需管理员权限，默认安装到 `%LOCALAPPDATA%\Programs\PoE2 Exalt Overlay`（纯净无 UPX `--onedir` + Inno Setup 打包）。
3. 悬停物品按 **`Ctrl + D`** 查价，按 **`F9`** 开关主控面板，按 **`F5`** 返回藏身处。
4. **自动更新与更新日志**：启动时（或 **设置 → 检查更新**）通过 `SHA256SUMS.txt` 校验并自动更新重启，同时弹出 **更新日志 / 新功能** 提示。

### 方案 2：便携 ZIP 版（`--onedir`）
- 下载 **`PoE2-Exalt-Overlay-Portable-Windows.zip`**，解压后运行 `PoE2-Exalt-Overlay.exe`。

### 方案 3：从源码运行或本地打包
- **环境要求**：Windows 10/11 与 [Python 3.11 或 3.12+](https://www.python.org/downloads/)（勾选 *"Add Python to PATH"*）。
- **一键启动**：双击 `setup_and_run.bat`。
- **本地打包**：双击 `build_exe.bat` 生成 `dist\PoE2-Exalt-Overlay\`（安装 Inno Setup 6 后同步生成 `Setup.exe`）。

---

## ⌨️ 快捷键说明

| 快捷键 | 功能说明 |
| :--- | :--- |
| **`Ctrl + D`** | 复制悬停物品文本并弹出查价悬浮窗（游戏未聚焦时读取剪贴板）。 |
| **`Ctrl + Alt + D`** | 在浏览器打开带当前筛选条件的官方 `pathofexile.com/trade2` 搜索页。 |
| **`Ctrl + Shift + D`** | 打开**快速搜索**模式悬浮窗查询符文、暗金或通货。 |
| **`F5`** | PoE 2 在前台时发送 `/hideout`（含 `Client.txt` 最近城镇助手）。 |
| **`F9`** | 免切出游戏直接置顶展开或隐藏完整主控面板。 |
| **`Esc`** | 关闭当前查价悬浮窗或隐藏游戏内覆盖面板并交还焦点给 PoE 2。 |

---

## 🛡️ GGG 服务条款合规与可选 `POESESSID`

- **严格遵守规范**：每次快捷键仅发送一次标准复制按键（`Ctrl+Alt+C`，必要时 `Ctrl+C`），绝不读取游戏内存、不修改客户端文件、不含自动点击或无人值守宏。快捷回复与 `/hideout` 均需用户主动触发。
- **智能限流保护**：实时读取 `X-Rate-Limit-Ip` 响应头并预留安全余量，清晰显示官方 HTTP 错误详情。
- **可选 `POESESSID`**：默认免登录 Cookie 使用；遇 `HTTP 403` 时可点 **Trade 网页 ↗** 或在 **设置** 本地填入 Cookie（仅保存于本地磁盘，绝不上传或记入日志）。

## 🧪 开发者测试

```bash
pytest -v
```

*（Linux 或无图形环境请使用 `QT_QPA_PLATFORM=offscreen pytest -v`。）*

## 🔒 安全、校验与开源协议

- **开源与 MIT 协议**：本项目基于 [MIT License](LICENSE) 开源，你可以随时审查源码或通过 `build_exe.bat` 自行构建。
- **纯净打包**：使用 PyInstaller `--onedir`（**无 UPX 压缩**）以减少杀毒软件误报。
- **校验下载（`SHA256SUMS.txt`）**：每个版本均提供 `SHA256SUMS.txt`，可在 Windows PowerShell 中验证哈希：
  ```powershell
  Get-FileHash .\PoE2-Exalt-Overlay-Setup.exe -Algorithm SHA256
  ```
- **VirusTotal 与 SmartScreen**：未签名的开源安装程序可能触发 Windows SmartScreen 提示，你也可以在 [VirusTotal](https://www.virustotal.com/) 上核对安装程序或哈希。
- **反馈与建议**：欢迎前往 [GitHub Discussions](https://github.com/akinba/poe2-exalt-overlay/discussions) 交流或提交 [Issue](https://github.com/akinba/poe2-exalt-overlay/issues)。如果对你有帮助，欢迎点一个 ⭐ **Star**！

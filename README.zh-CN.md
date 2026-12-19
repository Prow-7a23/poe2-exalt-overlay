<div align="center">

<a href="README.md"><img src="docs/images/tabs/en_idle.svg" alt="English" height="40"/></a>&nbsp;<a href="README.tr.md"><img src="docs/images/tabs/tr_idle.svg" alt="Türkçe" height="40"/></a>&nbsp;<a href="README.zh-CN.md"><img src="docs/images/tabs/zh_active.svg" alt="简体中文" height="40"/></a>

# PoE2 Exalt Overlay（简体中文版）

**《流放之路 2》(Path of Exile 2 / PoE 2) Windows 端崇高石 (Exalted Orb) 实时查价悬浮窗、引路石 (Waystone) / Trade2 检索、装备提升查找器、制作建议与商店定价监控工具**

[![Release](https://img.shields.io/github/v/release/akinba/poe2-exalt-overlay?color=E6B84C&label=Release)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/akinba/poe2-exalt-overlay/total?color=3DDC84&label=Downloads)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![UI](https://img.shields.io/badge/UI-PySide6-41CD52)

### ⬇️ [下载 Windows 安装程序 (`PoE2-Exalt-Overlay-Setup.exe`)](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Setup.exe) · [便携版 ZIP](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Portable-Windows.zip) · [全部版本](https://github.com/akinba/poe2-exalt-overlay/releases/latest)

</div>

---

> [!NOTE]
> **多语言界面 (`v1.6.0+`)、`poe2db.tw` 备用数据源 (`v1.6.1+`) 与 悬停物品预览 + 一键传送藏身处 (`v1.7.0+`)：** 整个桌面端原生支持 **简体中文**、**English** 与 **Türkçe（默认）**，可随时在 **设置 → `Dil / Language / 语言`** 实时切换。鼠标悬停任意挂单即可弹出 PoE 2 风格的**物品详情预览窗**（`P#`/`S#` 词缀阶级、彩色攻防属性、符文插槽与金币手续费），配合每行独立的 **`网页 ↗`** 与 **`藏身处` / `密语`** 按钮即可一键直达网页或直飞卖家藏身处；当 **`poe.ninja`** 受限时，程序会自动切换至 **`poe2db.tw`**。

---

## ✨ 核心功能

### 1. 游戏内实时查价悬浮窗 (`Ctrl + D`)
- **混合精准估价引擎**：符文 (Rune)、灵魂核心 (Soul Core)、通货 (Currency)、碎片 (Fragment)、精华 (Essence)、预兆 (Omen) 与暗金装备通过 **`poe.ninja`** PoE 2 经济接口实时获取崇高石均价（`poe.ninja` 不可用时通货及市集分类自动回退至 **`poe2db.tw`**）；稀有/魔法装备、技能宝石及 **引路石 (Waystone)** 直接请求官方 **`/api/trade2`** 实时挂单价格（同步显示神圣石与混沌石换算）。
- **深度装备与 DPS 解析**：自动计算 **20% 品质投影 DPS** (`Total DPS`、`Q20`、`pDPS`、`eDPS`)、暴击率/攻速、护甲/闪避/能量护盾/精魂 (Spirit)、符文插槽以及精确词缀阶级 (`P T2`、`S T1`)。
- **`Grants Skill` 与特殊词缀识别**：完整支持 `Grants Skill: Parry` 等 **210+ 种 PoE 2 `skill.*` 技能**（`SKILL` 标签）、破裂词缀 (`Fractured`) 及降低类词缀反向匹配。
- **引路石 (`Waystone T1–16`) 与魔法物品支持**：自动解析 `Monster Level`、`Revives Available`、`Pack Size`、`Waystone Drop Chance` 并展示在 **地图摘要** 栏中；查询 Trade2 时自动归类至 `map.waystone` 与整数 `map_filters`（`TIER` / `MAP` 标签与 `T{n}` 精确阶级选择），彻底解决如 `Waystone (Tier 1) of Drought` 触发 HTTP 400 的问题。
- **悬停物品预览、`网页 ↗` 与一键 `藏身处` (`v1.7.0+`)**：将鼠标移至任意实时挂单上，即可显示不抢夺游戏焦点的 PoE 2 风格**物品预览弹窗**（含图标/符文、彩色元素伤害、精准 `P#`/`S#` 前后缀阶级、手续费与账号名）；点击 **`网页 ↗`** 打开官网挂单页，或点击 **`藏身处` / `密语`**（设置中配置 `POESESSID` 后可直接调用 `/api/trade2/whisper` 飞往卖家藏身处，否则自动复制密语或网页回退）。

<div align="center">
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/zh/overlay_rare.png" alt="稀有弓查价悬浮窗预览" width="400"/>
      <br/>
      <sub><b>稀有装备悬浮窗：</b>展示 Q20 DPS 汇总、词缀阶级 (<code>P T1</code>/<code>P T2</code>) 与带独立 <code>网页 ↗</code> / <code>藏身处</code> 按钮的实时挂单列表。</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/zh/overlay_waystone.png" alt="魔法引路石查价悬浮窗预览" width="400"/>
      <br/>
      <sub><b>魔法引路石悬浮窗：</b>顶部地图摘要栏、精确 <code>T1</code> 阶级过滤 (<code>map_filters</code>) 与可选 <code>MAP</code> 加成词缀。</sub>
    </td>
  </tr>
</table>
<br/>
<img src="docs/images/zh/item_preview_popup.png" alt="PoE 2 悬停物品预览弹窗" width="500"/>
<br/>
<sub><b>悬停物品预览窗 (v1.7.0+)：</b>不抢焦点的 PoE 2 物品详情悬浮框，展示图标与符文孔、彩色元素数值、<code>P#</code>/<code>S#</code> 词缀阶级、手续费及卖家账号。</sub>
</div>

### 2. 通货/暗金实时行情与堆叠计算
- **一键市集报价**：鼠标悬停在符文、灵魂核心、通货、碎片或暗金物品上按下 **`Ctrl + D`**，立即显示单价、堆叠总价 (`5个总计 = 31.7 Ex`)、7 天价格走势图以及一键复制一口价备注 (`~b/o`)。
- **未鉴定暗金范围查询**：自动列出同基底所有可能开出的暗金装备及对应崇高石价格区间。

<div align="center">
  <img src="docs/images/zh/overlay_rune.png" alt="符文堆叠行情悬浮窗" width="480"/>
  <br/>
  <sub><b>通货行情悬浮窗：</b>实时崇高石价格、堆叠总价、7 天趋势曲线与一键复制定价备注。</sub>
</div>

### 3. 装备提升搜索 (`装备提升`)
- **分部位保存当前装备**：在游戏中对着身上的武器、副手、胸甲、头盔、手套、鞋子、戒指或护身符按 `Ctrl + C` 复制并点击 **从剪贴板添加 (Ctrl+C)**（或在悬浮窗点击 **查找更佳装备**）导入配置。
- **按预算、等级与装备/武器名称筛选**：自由设定 **最高预算**（崇高石折合 / 仅限崇高石 / 神圣石 / 混沌石）、**等级上限**、**最小提升幅度**（`+10%` / `+20%` / `+35%`），并可通过 **装备 / 武器名称** 自动补全直接检索 `Flourished Longsword`、`Balanced Longsword`、暗金名称或模糊关键字以及带等级的赋予技能词缀。
- **优缺点直观对比 + 悬停预览 & 藏身处**：自动按性价比排序候选装备（如 `+58% 大幅提升`），悬停即可预览候选装备完整词缀与 `P#`/`S#` 阶级，并提供行内与底部 **`网页 ↗`** 及 **`前往选中藏身处`** 快捷按钮。

<div align="center">
  <img src="docs/images/zh/dashboard_upgrade.png" alt="装备提升搜索面板" width="840"/>
  <br/>
  <sub><b>装备提升面板：</b>限制预算与等级上限、保留核心赋予技能（如 <code>Grants Skill: Parry</code>），悬停预览并用 <code>网页 ↗</code> / <code>藏身处</code> 直接下单。</sub>
</div>

### 4. 商店定价监控与自助比价 (`我的商店`)
- **游戏内自查定价 (`Ctrl + D`)**：对准你自己市集摊位或公开仓库页中已标价 (`Note: ~price / ~b/o`) 的物品按 `Ctrl + D`，立即与市场中位价对比并给出直观评级提示（**严重偏低 / 偏低 / 合理 / 略贵 / 偏高**）。
- **全店摊位批量巡检**：输入你的 PoE 账号名（如 `Player#1234`），一键拉取所有售卖页签的在售物品，自动对比市价（Trade2 查询时自动排除你自己），标记超过 48 小时的滞销挂单，并在物品极快售出时提醒是否标价过低。

<div align="center">
  <img src="docs/images/zh/dashboard_shop.png" alt="商店定价监控面板" width="840"/>
  <br/>
  <sub><b>我的商店监控面板：</b>批量审计所有货架页签，一眼定位低价漏卖、高价滞销与快速成交物品。</sub>
  <br/><br/>
  <img src="docs/images/zh/overlay_shop_compare.png" alt="个人标价与市场中位价对比横幅" width="400"/>
  <br/>
  <sub><b>自查比价横幅：</b>直接将你的当前标价 (<code>95.0 Ex</code>) 与市场中位价进行对比并给出建议标价。</sub>
</div>

### 5. 实时市集浏览器与可自定义布局 (`市集浏览`)
- **PoE 2 全品类行情浏览**：快速检索通货、符文、灵魂核心、碎片、精华、预兆、深渊骨头与暗金装备分类，查看 7 日涨跌幅与交易量。
- **自由调整界面布局**：所有表格列宽、分栏分隔条 (Splitter) 及窗口大小均可拖拽调节并自动保存，点击顶部 **重置布局** 可随时一键恢复默认布局。

<div align="center">
  <img src="docs/images/zh/dashboard_market.png" alt="PoE 2 市集浏览器界面" width="840"/>
  <br/>
  <sub><b>市集浏览器：</b>实时崇高石/神圣石/混沌石汇率与可检索的 PoE 2 全品类行情表。</sub>
</div>

### 6. 制作建议 (`制作建议`) — 分步通货、深渊与预兆规划
- **一键分析装备潜力**：通过游戏内 `Ctrl + C` 粘贴（或直接点击 `Ctrl + D` 悬浮窗 / **装备提升** 中的 **制作建议** 按钮），自动识别当前装备剩余前后缀空位、缺失品质（`%20`）、空余符文插槽以及**未揭示的亵渎词缀**（`Well of Souls`）与锁定状态（`Sanctified` / `Corrupted`）。
- **实时崇高石成本与风险过滤**：自动将零成本与安全步骤（`Well of Souls` 揭示、磨刀石/护甲片、工匠石、高性价比符文、崇高石、深渊骨头）排在前面，同时结合实时报价列出高成本/高风险选项（`Perfect Essence`、`Chaos Orb`、`Omen of Abyssal Echoes`、`Omen of Light`、`Vaal Orb`）并对练级过渡装备发出防浪费提示。

<div align="center">
  <img src="docs/images/zh/dashboard_craft.png" alt="制作建议界面预览" width="840"/>
  <br/>
  <sub><b>制作建议面板：</b>前后缀空位统计、品质与插槽缺口、灵魂之井检测、安全基础成本及实时通货/预兆推荐表。</sub>
</div>

### 7. 免 Alt+Tab 游戏内覆盖控制面板 (`F9` / `Esc`) 与悬浮快捷工具条
- **游戏内覆盖模式 (`覆盖模式: 开`)**：在《流放之路 2》（**无边框窗口** / **窗口模式**）中按下 **`F9`** 即可直接在游戏画面上方置顶弹出完整主控面板（市集浏览、我的商店、装备提升、制作建议），支持在设置页调节透明度；按 **`Esc`** 或点击 **`返回游戏 (Esc)`** 可隐藏面板并将焦点立即交还游戏窗口。
- **可拖动悬浮快捷条 (Floating Mini Bar)**：当《流放之路 2》处于前台时自动浮现在屏幕上方，切到浏览器或其他桌面软件时自动隐藏；可单手点击直达各个功能页 (`市集`、`商店`、`提升`、`制作`、`F9`)，支持拖动定位以及 **`« / »`** 折叠收起。

<div align="center">
  <img src="docs/images/zh/ingame_dock.png" alt="游戏内悬浮快捷条预览" width="520"/>
  <br/>
  <sub><b>游戏内悬浮快捷条：</b>仅在 PoE 2 处于前台时自动显示 — 一键呼出 <code>市集</code>、<code>商店</code>、<code>提升</code>、<code>制作</code> 与 <code>F9</code> 面板开关。</sub>
</div>

### 8. 实时多语言界面切换 (`Türkçe / English / 简体中文`)
- 在 **设置 → `Dil / Language / 语言`** 中即可随时在 **Türkçe（默认）**、**English** 与 **简体中文** 之间无缝切换；所有面板标签、悬浮窗卡片、快捷条、系统托盘菜单与制作/商店/提升分析引擎均会立即同步刷新，无需重启程序。

<div align="center">
  <img src="docs/images/zh/dashboard_settings.png" alt="多语言设置面板预览" width="840"/>
  <br/>
  <sub><b>设置面板：</b>实时语言切换、自定义快捷键、悬浮窗/主控面板透明度调节以及账号与赛季配置。</sub>
</div>

---

## 🚀 快速开始 (Windows 10 / 11)

> [!IMPORTANT]
> 请务必将《流放之路 2》的显示模式设置为 **无边框窗口模式 (Windowed Fullscreen)** 或 **窗口模式 (Windowed)**。独占全屏模式下任何桌面悬浮窗都无法显示在游戏画面之上。

### 方案 1：Windows 安装向导（`Setup.exe`，推荐）
1. 前往 [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) 下载最新的 **`PoE2-Exalt-Overlay-Setup.exe`**。
2. 运行安装向导：默认安装到 `%LOCALAPPDATA%\Programs\PoE2 Exalt Overlay`（无需管理员权限，采用无 UPX 压缩的纯净 **`--onedir` + Inno Setup** 打包，显著降低杀毒软件误报，并提供开始菜单 / 桌面快捷方式与完整卸载程序）。
3. 在游戏中将鼠标悬停在任意物品上按 **`Ctrl + D`** 查价，或按 **`F9`** 在游戏上方随时开关完整控制面板。
4. **自动更新与更新日志**：启动时（或在 **设置 → 检查更新**）自动检测 GitHub Releases 新版本，通过 `SHA256SUMS.txt` 校验后自动安装并重启，并弹出 **更新日志 / 新功能** 说明窗口。

### 方案 2：便携 ZIP 版（`--onedir`）
- 下载 **`PoE2-Exalt-Overlay-Portable-Windows.zip`**，解压到任意目录后运行 `PoE2-Exalt-Overlay.exe`。

### 方案 3：从源码运行或本地打包
- **环境要求**：Windows 10/11 与 [Python 3.11 或 3.12+](https://www.python.org/downloads/)（安装时勾选 *"Add Python to PATH"*）。
- **一键启动**：双击 `setup_and_run.bat`，脚本会自动创建 `.venv`、安装 `PySide6` 与 `httpx` 并启动程序。
- **本地生成安装包**：双击 `build_exe.bat` 即可生成 `dist\PoE2-Exalt-Overlay\`；若已安装 Inno Setup 6，还会同时生成 `dist\PoE2-Exalt-Overlay-Setup.exe`。

---

## ⌨️ 快捷键说明

| 快捷键 | 功能说明 |
| :--- | :--- |
| **`Ctrl + D`** | 在游戏内复制鼠标悬停物品文本并弹出查价悬浮窗（若游戏未处于前台，则直接查询剪贴板文本）。 |
| **`Ctrl + Alt + D`** | 根据当前勾选的词缀条件，直接在浏览器打开官方 `pathofexile.com/trade2` 搜索页面。 |
| **`Ctrl + Shift + D`** | 打开**快速搜索**模式悬浮窗，无需切出游戏即可查询符文、暗金或通货价格。 |
| **`F9`** | 免切出游戏直接置顶展开或隐藏完整主控面板（市集浏览、我的商店、装备提升、制作建议）。 |
| **`Esc`** | 关闭当前查价悬浮窗或隐藏游戏内覆盖主控面板，并将焦点返回给 PoE 2 窗口。 |

---

## 🛡️ GGG 服务条款合规与可选 `POESESSID`

- **严格遵守 GGG 开发者规范**：每次按下快捷键仅发送一次标准复制按键（`Ctrl+Alt+C`，必要时回退为 `Ctrl+C`）。绝不读取游戏内存、绝不修改客户端文件、不包含任何自动点击或宏操作。
- **智能限流保护**：实时读取官方 API 返回的 `X-Rate-Limit-Ip` 限流头并预留安全余量，同时在发生 HTTP 错误时直接展示官方详细报错原因。
- **可选 `POESESSID`**：默认无需任何登录 Cookie 即可使用。仅当 Cloudflare/GGG 对你的 IP 限制匿名 `/api/trade2` 请求（返回 `HTTP 403`）时，才可在 **设置** 页面本地填入浏览器 Cookie 或点击 **Trade 网页 ↗** 直接跳转官方搜索（Cookie 仅保存在本地配置文件中，绝不上传或写入日志）。

## 🧪 开发者测试

```bash
pytest -v
```

*（在 Linux 或无图形界面环境下运行测试请使用 `QT_QPA_PLATFORM=offscreen pytest -v`。）*

<div align="center">

<a href="README.md"><img src="docs/images/tabs/en_idle.svg" alt="English" height="40"/></a>&nbsp;<a href="README.tr.md"><img src="docs/images/tabs/tr_idle.svg" alt="Türkçe" height="40"/></a>&nbsp;<a href="README.zh-CN.md"><img src="docs/images/tabs/zh_active.svg" alt="简体中文" height="40"/></a>

# PoE2 Exalt Overlay（简体中文版）

**《流放之路 2》(Path of Exile 2 / PoE 2) Windows 端实时物品监控与零延迟自动藏身处抢购、Endgame 异界天赋树工作室、崇高石 (Exalted Orb) 查价悬浮窗、免 Client ID 角色同步、做装插槽物模拟与商店定价监控工具**

[![官方网站](https://img.shields.io/badge/%E5%AE%98%E6%96%B9%E7%BD%91%E7%AB%99-akinba.github.io-D4A84B?logo=githubpages&logoColor=white)](https://akinba.github.io/poe2-exalt-overlay/)
[![Release](https://img.shields.io/github/v/release/akinba/poe2-exalt-overlay?color=E6B84C&label=Release)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/akinba/poe2-exalt-overlay/total?color=3DDC84&label=Downloads)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![UI](https://img.shields.io/badge/UI-PySide6-41CD52)
[![License: MIT](https://img.shields.io/github/license/akinba/poe2-exalt-overlay?color=blue)](LICENSE)
[![Discussions](https://img.shields.io/github/discussions/akinba/poe2-exalt-overlay?color=purple&label=Discussions)](https://github.com/akinba/poe2-exalt-overlay/discussions)

### 🌐 [官方网站](https://akinba.github.io/poe2-exalt-overlay/) · ⬇️ [下载 Windows 安装程序 (`PoE2-Exalt-Overlay-Setup.exe`)](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Setup.exe) · [便携版 ZIP](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Portable-Windows.zip) · [全部版本](https://github.com/akinba/poe2-exalt-overlay/releases/latest)

</div>

---

> [!NOTE]
> **`v1.67.0` 功能总览：**
> - **实时物品监控 & 零延迟自动藏身处抢购 (`⚡ Auto-Hideout`)**：后台热连接直发 `/whisper` 抢先官方网页延迟、自动确认抢手物品 (`in-demand` / `continue`)、6 秒传送后防重触发保护罩、左侧竖向实时监控快捷条（5 项即时开关）、持久化保存监控列表、3 秒声光闪烁提醒与实时 `POESESSID` Trade2 探针校验。
> - **Endgame 工作室 & PoE 2 `1.0.1` 交互式异界天赋树**：完整 7 套交互式异界天赋树（含 **瓦尔克拉斯征服者 Conquerors of Wraeclast**）、左侧 35% / 右侧 65% 响应式分栏、异界大师（**Doryani / Hilda / Jado**）专属遭遇页签与 **79 件可视化异界掉落图鉴**。
> - **免 Client ID 角色同步 & 角色独立装备配置**：支持 **`poe.ninja`**、**PoB2 `.xml`**、**`.build`** 与 `Client.txt` 实时角色/等级自动切换、按角色完全隔离穿戴装备、11 种客户端语言剪贴板标准化、PoE 2 1.0 纸娃娃原画图标与 **项链涂油可视化天赋树选择器**。
> - **Build DNA、做装与插槽物模拟器**、**12 种实时界面语言**、**PoE 2 实时新闻/维护跑马灯**、**免重装热数据更新**、**Windows 安全模式 (`--safe-mode --dashboard`)** 与完整排障日志体系。

---

## ✨ 核心功能

### 1. 实时物品监控 & 零延迟自动藏身处抢购 (`⚡ Auto-Hideout`)
在热门暗金、高性价比稀有装备或低价引路石上架的瞬间，官方 Trade2 网页端往往存在列表渲染与手动点击延迟。**实时物品监控** 通过持久化后台热连接直接监听 Trade2 实时流，抢先一步锁定目标：
- **零延迟后台热连接 (`/whisper`)**：收到新上架推送后，立即通过常驻热连接向官方 Trade2 接口发起藏身处传送 / 密语请求，跳过浏览器渲染与手工点击等待，大幅领先网页端抢购。
- **抢手物品自动二次确认 (`in-demand` / `continue`)**：当热门商品触发官方 `in-demand` 拥堵提示时，自动发送 `continue` 确认，不再因弹窗耽误宝贵的毫秒窗口。
- **6 秒传送后保护罩 (Post-Teleport Shield)**：成功触发传送或抢购后自动启用 **6 秒冷却保护罩**，避免连续多条命中导致重复跳转藏身处或误抢多件。
- **左侧竖向实时监控快捷条 (Left Vertical Live Mini-Bar)**：贴靠游戏屏幕左侧的紧凑竖向停靠栏，提供 **5 项即时开关**（监控总开关、`⚡ Auto-Hideout` 抢购开关、声音提醒、闪烁提示、展开面板/状态切换），无需切出游戏即可单手操控。
- **持久化监控列表与 3 秒声光闪烁提醒**：所有自定义 Live Search 监控项自动持久化保存，重启即用；命中目标时触发 **3 秒高辨识度音效 + 视觉闪烁提醒**。
- **实时 `POESESSID` Trade2 有效性验证**：内置真实 Trade2 探针校验，输入后自动验证并保存 `POESESSID`，提前发现失效或过期 Cookie，避免关键时刻抢购失败。

<div align="center">
  <img src="docs/images/showcase/live_auto_hideout_snipe.png" alt="实时物品监控与零延迟自动藏身处抢购界面" width="840"/>
  <br/>
  <sub><b>实时物品监控与 <code>⚡ Auto-Hideout</code> 抢购：</b>后台热连接直发 <code>/whisper</code>、自动确认 <code>in-demand</code>、6 秒传送后保护罩与持久化保存监控列表。</sub>
  <br/><br/>
  <img src="docs/images/showcase/live_vertical_dock_and_settings.png" alt="左侧竖向实时监控快捷条与 POESESSID 实时校验设置" width="840"/>
  <br/>
  <sub><b>左侧竖向实时快捷条 &amp; <code>POESESSID</code> 探针校验：</b>5 项游戏内即时开关、3 秒声光闪烁配置与 Trade2 会话有效性一键验证。</sub>
</div>

---

### 2. Endgame 工作室 & PoE 2 `1.0.1` 交互式异界天赋树
专为《流放之路 2》终局玩法打造的 **Endgame 工作室**，全面升级至 **PoE 2 `1.0.1`**：
- **7 套完整交互式异界天赋树**：还原游戏内石碑底图、弧形轨道连线与节点图标，涵盖主异界天赋树、**瓦尔克拉斯征服者 (Conquerors of Wraeclast)** 以及各大机制专精天赋树，支持点击加点、路径规划与攻略对照。
- **35% / 65% 响应式分栏布局**：左侧 **35%** 交互式天赋树画布 + 右侧 **65%** 节点详解、机制说明与构筑建议，支持自由拖拽分隔条并在窄屏窗口下自动响应式重排。
- **异界大师专属遭遇页签 (Atlas Masters)**：内置 **多里亚尼 (Doryani)**、**希尔达 (Hilda)**、**雅多 (Jado)** 专属机制与遭遇战页签，快速查阅解锁条件、词缀策略与收益重点。
- **79 件可视化异界掉落图鉴**：收录 **79 件**终局核心掉落物品及原画图标，清晰标注掉落来源、Boss 归属与刷图价值。

<div align="center">
  <img src="docs/images/showcase/endgame_atlas_tree_studio.png" alt="Endgame 工作室与 PoE 2 1.0.1 交互式异界天赋树" width="840"/>
  <br/>
  <sub><b>Endgame 工作室（7 套交互式异界天赋树）：</b>PoE 2 <code>1.0.1</code> 完整天赋树、35%/65% 响应式分栏布局与瓦尔克拉斯征服者规划。</sub>
  <br/><br/>
  <img src="docs/images/showcase/endgame_atlas_masters.png" alt="异界大师 Doryani / Hilda / Jado 与 79 件掉落图鉴" width="840"/>
  <br/>
  <sub><b>异界大师与掉落图鉴：</b>Doryani、Hilda、Jado 专属遭遇攻略及 79 件可视化终局掉落物品一览。</sub>
</div>

---

### 3. 免 Client ID 角色同步、角色独立装备配置与项链涂油选择器
无需繁琐的 OAuth Client ID 申请流程，即可实现多角色装备管理与升级对比：
- **免 Client ID 多源角色同步**：直接从 **`poe.ninja`** 绕过过期缓存实时拉取角色数据，或一键导入 **PoB2 `.xml`**、**PoB2 分享码** 与 **`.build`** 文件（支持 3 套武器组、`-60%` 元素抗性惩罚与 `0%` 混沌惩罚）。
- **`Client.txt` 实时角色与等级自动切换**：监听 `Client.txt` 登录与升级事件，切号或升级时自动切换到对应角色配置并刷新等级上限。
- **按角色独立隔离装备配置**：每位角色拥有完全独立的穿戴装备档案（含等级感知迁移机制），切换角色时纸娃娃与对比数据干净切换、互不污染。
- **11 种客户端语言标准化 & PoE 2 1.0 纸娃娃原画**：自动识别并标准化 **英、土、法、德、葡、俄、泰、繁中、西、韩、日** 客户端复制的装备文本，搭配刷新后的 **PoE 2 1.0 纸娃娃装备原画图标**。
- **项链涂油可视化天赋树选择器 (Amulet Anoint Picker)**：直接在交互式天赋树中浏览与筛选核心大点涂油效果，查看所需蒸馏情绪组合及实时市集造价。
- **装备提升搜索 (Upgrade Finder)**：内置 6 套构筑预设（`Deadeye Lightning`、`Titan Slam`、`Witch Minions`、`Stormweaver ES`、`Invoker Crit`、`Custom`），按 **最高预算**、**等级上限**、**最小提升幅度**、**装备名称自动补全** 与双模式 **自定义词缀工作室** 查找提升，实时提示破抗/缺属性/缺精魂，支持悬停预览与一键 `Trade ↗` / `藏身处`。

<div align="center">
  <img src="docs/images/showcase/amulet_anoint_tree_picker.png" alt="项链涂油可视化天赋树选择器" width="840"/>
  <br/>
  <sub><b>项链涂油可视化天赋树选择器：</b>直观挑选关键大点涂油配方，同步显示属性收益与实时蒸馏通货成本。</sub>
  <br/><br/>
  <img src="docs/images/zh/dashboard_upgrade.png" alt="装备提升搜索面板" width="840"/>
  <br/>
  <sub><b>装备纸娃娃与提升搜索面板：</b>角色独立装备管理、预算/等级/抗性安全约束、保留核心赋予技能（如 <code>Grants Skill: Parry</code>）并一键下单。</sub>
</div>

---

### 4. Build DNA、做装建议与插槽物模拟器 (`制作建议`)
- **Build DNA 与做装插槽物工作室**：结合当前角色的 **Build DNA** 权重与抗性/属性缺口，直观模拟不同 **符文 (Runes)** 与 **灵魂核心 (Soul Cores)** 插入空槽后的真实面板变化与性价比，告别凭感觉插符文。
- **一键分析装备潜力**：识别前后缀空位、缺失品质（`%20`）、空符文槽、**未揭示亵渎词缀**（`Well of Souls`）及锁定状态（`Sanctified` / `Corrupted`）。
- **Craft EV 对比与引路石/碑牌评级**：按实时市价对比 `普通 / 高阶 (ilvl 35+) / 完美 (ilvl 50+) 崇高石` 与现行预兆（未公开/亵渎权重明确标注 `Est./?`），对 `混沌/剥离/瓦尔` 与低 `ilvl <= 35` 强化发出风险警示，并提供 **引路石与先驱碑牌** 收益/安全性评级（`Exalt / Desecrate / Vaal / Run As-Is / Bulk-Sell`，含 T15–T16 与 4 词缀腐化枢纽检查）。

<div align="center">
  <img src="docs/images/showcase/craft_socketables_studio.png" alt="Build DNA、做装与插槽物模拟器工作室" width="840"/>
  <br/>
  <sub><b>Build DNA &amp; 做装插槽物工作室：</b>基于构筑权重实时模拟符文/灵魂核心插槽收益与做装方案对比。</sub>
  <br/><br/>
  <img src="docs/images/zh/dashboard_craft.png" alt="制作建议界面预览" width="840"/>
  <br/>
  <sub><b>制作建议面板：</b>前后缀空位、Craft EV 对比、引路石/碑牌评级、灵魂之井检测及实时通货成本。</sub>
</div>

---

### 5. 游戏内实时查价悬浮窗 (`Ctrl + D`) 与通货行情计算
- **混合精准估价引擎**：符文、灵魂核心、通货、碎片、精华、预兆与暗金通过 **`poe.ninja`** 实时报价（不可用时自动回退 **`poe2db.tw`**）；稀有/魔法装备、技能宝石及引路石直接请求官方 **`/api/trade2`** 实时挂单（同步神圣石/混沌石换算）。
- **深度装备与 DPS 解析**：计算 **Q20 投影 DPS** (`Total DPS`、`Q20`、`pDPS`、`eDPS`)、暴击/攻速、护甲/闪避/护盾/精魂、符文插槽、词缀阶级 (`P T2`/`S T1`)、同词缀前后缀合并 (`P+S`) 及装备/地图词缀消歧。
- **`S/A/B/C` 评分与 `▲/▼` D4 对比**：显示 `S/A/B/C` 装备评分及与当前角色穿戴装备的 **`▲/▼` 差值**，并在下方提供单行 **抗性/属性/精魂** 校验条（`CAP BREAK!`、`REQ FAIL` 或 `All Caps OK`）。
- **`< | = | >` 比较切换与窗口位置记忆**：每个筛选行可在 `>` / `=` / `<` 间切换；完整支持 **210+ `Grants Skill`**、陷阱 (`weapon.trap`)、`fractured`/`desecrated`/`rune`/`enchant`/`crafted`/`sanctum` 词缀与反向词缀，并自动记忆上次悬浮窗位置。
- **引路石 (`T1–16`)、魔法物品与堆叠计算**：解析 `Monster Level`、`Revives Available`、`Pack Size`、`Waystone Drop Chance` 并使用 `map.waystone` + 整数 `map_filters` (`TIER` / `MAP` 标签)；通货/暗金支持堆叠总价、7 天趋势图、未鉴定暗金区间与一键复制 `~b/o` 备注。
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
<br/><br/>
<img src="docs/images/zh/overlay_rune.png" alt="符文堆叠行情悬浮窗" width="480"/>
<br/>
<sub><b>通货行情悬浮窗：</b>实时崇高石价格、堆叠总价、7 天趋势曲线与一键复制定价备注。</sub>
</div>

---

### 6. 商店监控、仓库热力图、改价阶梯与利润账本 (`我的商店`)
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

---

### 7. 实时市集浏览器 (`市集浏览`)、250 字符 RegEx 构建器与掉落提醒
- **PoE 2 全品类行情浏览**：检索通货、符文、灵魂核心、碎片、精华、预兆、深渊骨头与暗金分类，查看 7 日涨跌与交易量；列宽、分栏与窗口大小自动保存，支持一键 **重置布局**。
- **RegEx 构建器 (`RegEx`)**：用危险/掉落词条标签快速生成符合游戏内 **250 字符** 上限的搜索正则（支持从 **Build 预设** 一键同步）。
- **高价值提醒与可选快捷回复**：对高价值掉落或密语触发声光提醒，并提供纯手动/可选的快捷回复模板。

<div align="center">
  <img src="docs/images/zh/dashboard_market.png" alt="PoE 2 市集浏览器界面" width="840"/>
  <br/>
  <sub><b>市集浏览器：</b>实时崇高石/神圣石/混沌石汇率与可检索的 PoE 2 全品类行情表。</sub>
</div>

---

### 8. `Client.txt` 会话追踪、`F5` 回藏身处、游戏内覆盖面板 (`F9`) 与实时新闻跑马灯
- **会话追踪 (`会话`)**：以字节偏移增量读取 `Client.txt`（支持日志轮转/截断与多语言/区域 ID 回退，传送门重进防重复计数），统计 **当前地图耗时、图/时、Div/时、藏身处占比、死亡次数、升级数**，并自动同步当前活跃角色与等级。
- **游戏内覆盖面板 (`F9` / `Esc`) & 悬浮 Mini-HUD**：在 **无边框窗口 / 窗口模式** 下按 **`F9`** 置顶呼出主控面板；悬浮 **Mini Bar** 提供紧凑会话遥测芯片（`1 Div`、`地图耗时`、`图/时`、`最近成交`）。
- **PoE 2 实时新闻 / 维护跑马灯**：主控面板顶部集成官方 **PoE 2 实时新闻与服务器维护跑马灯**，无需切出游戏即可第一时间获知热修补丁、停服倒计时与赛季公告。
- **`F5` 回藏身处快捷键**：游戏处于前台时一键发送 `/hideout`，并结合 `Client.txt` 记录最后所在城镇。

<div align="center">
  <img src="docs/images/zh/ingame_dock.png" alt="游戏内悬浮快捷条预览" width="520"/>
  <br/>
  <sub><b>游戏内悬浮快捷条：</b>仅在 PoE 2 处于前台时自动显示 — 一键切换功能页、<code>F9</code> 面板与可选 Session Mini-HUD。</sub>
</div>

---

### 9. 12 种实时界面语言与免重装热数据更新
- **12 种实时界面语言**：在 **设置 → `Dil / Language / 语言`** 中实时切换 **简体中文、繁體中文、English、Türkçe、Français、Deutsch、Português (Brasil)、Русский、ไทย、Español、한국어、日本語**（覆盖全部 11 种官方 PoE 2 客户端语言 + 简体中文），所有面板、悬浮窗、托盘菜单与解析引擎即时生效，无需重启。
- **免重装热数据更新 (Hot Data Updates)**：PoE 2 补丁更新或新增物品/异界节点/词缀翻译时，应用可在后台静默拉取最新数据包并即时生效，**无需重新下载安装程序**。

<div align="center">
  <img src="docs/images/zh/dashboard_settings.png" alt="多语言设置面板预览" width="840"/>
  <br/>
  <sub><b>设置面板：</b>12 种界面语言实时切换、快捷键、<code>POESESSID</code> 验证、<code>Client.txt</code> 路径、Session Mini-HUD 开关与账号设置。</sub>
</div>

---

## 🚀 快速开始 (Windows 10 / 11)

> [!IMPORTANT]
> 请将《流放之路 2》显示模式设为 **无边框窗口 (Windowed Fullscreen)** 或 **窗口模式 (Windowed)**。独占全屏模式下悬浮窗无法置顶显示。

### 方案 1：Windows 安装向导（`Setup.exe`，推荐）
1. 前往 [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) 下载最新 **`PoE2-Exalt-Overlay-Setup.exe`**。
2. 无需管理员权限，默认安装到 `%LOCALAPPDATA%\Programs\PoE2 Exalt Overlay`（纯净无 UPX `--onedir` + Inno Setup 打包，附带开始菜单快捷方式与 **安全模式** 入口）。
3. 悬停物品按 **`Ctrl + D`** 查价，按 **`F9`** 开关主控面板，按 **`F5`** 返回藏身处。
4. **自动更新与热数据更新**：启动时（或 **设置 → 检查更新**）通过 `SHA256SUMS.txt` 校验并自动更新重启，同时弹出 **更新日志 / 新功能** 提示；游戏数据补丁则自动免重装热更新。

### 方案 2：便携 ZIP 版（`--onedir`）
- 下载 **`PoE2-Exalt-Overlay-Portable-Windows.zip`**，解压后运行 `PoE2-Exalt-Overlay.exe`。

### 方案 3：从源码运行或本地打包
- **环境要求**：Windows 10/11 与 [Python 3.11 或 3.12+](https://www.python.org/downloads/)（勾选 *"Add Python to PATH"*）。
- **一键启动**：双击 `setup_and_run.bat` 自动创建 `.venv`、安装依赖并启动。
- **本地打包**：双击 `build_exe.bat` 生成 `dist\PoE2-Exalt-Overlay\`（安装 Inno Setup 6 后同步生成 `Setup.exe`）。

---

## 🩹 Windows 稳定性、安全模式与办公电脑排障指南

如果你在 Windows 10/11 或装有企业安全策略的办公电脑上遇到启动异常、窗口不可见或拦截提示，请按以下步骤排查：

1. **解除网络下载标记 (`Unblock-File`)**
   Windows 可能会对从浏览器下载的 `.exe` / `.zip` 附加“来自其他计算机”的 Mark-of-the-Web 标记导致 DLL 加载失败或被静默阻止。解压便携版或运行安装程序前，可在 PowerShell 中执行：
   ```powershell
   Unblock-File -Path .\PoE2-Exalt-Overlay-Setup.exe
   # 若使用便携 ZIP，请在解压目录执行：
   Get-ChildItem -Path .\PoE2-Exalt-Overlay -Recurse | Unblock-File
   ```
2. **开始菜单「安全模式」启动 (`--safe-mode --dashboard`)**
   若遇多屏坐标偏移、显卡驱动兼容问题或托盘/快捷键初始化异常，请点击 Windows 开始菜单中的 **PoE2 Exalt Overlay (Safe Mode)**，或在命令行执行：
   ```powershell
   PoE2-Exalt-Overlay.exe --safe-mode --dashboard
   ```
   安全模式会强制在主屏直接显示主控面板，并绕过可能导致冲突的悬浮窗扩展钩子，方便你在 **设置** 中重置布局或排查问题。
3. **查看启动诊断日志 (`startup.log`)**
   每次启动的完整环境信息、异常堆栈与初始化阶段都会写入本地日志：
   ```text
   %LOCALAPPDATA%\PoE2ExaltOverlay\logs\startup.log
   ```
   反馈 Bug 或提交 [Issue](https://github.com/akinba/poe2-exalt-overlay/issues) 时附上该日志，可大幅加快定位速度（日志绝不包含你的 `POESESSID`）。
4. **企业 SmartScreen / EDR 拦截与源码回退方案 (`setup_and_run.bat`)**
   由于本项目是未购买商业代码签名证书的开源工具，部分企业终端安全软件（Defender SmartScreen、CrowdStrike、SentinelOne 等 EDR）可能会拦截未签名的 PyInstaller `.exe`。
   - 个人电脑可在 SmartScreen 弹窗中点击 **更多信息 → 仍要运行**，并用 `SHA256SUMS.txt` 核验文件完整性。
   - **办公/受管电脑若策略禁止运行未签名 `.exe`**，请直接下载源码并双击 **`setup_and_run.bat`**（由官方签名的系统 `python.exe` 直接解释运行源码，可彻底规避打包可执行文件误报）。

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

- **严格遵守规范**：每次快捷键仅发送一次标准复制按键（`Ctrl+Alt+C`，必要时 `Ctrl+C`），绝不读取游戏内存、不修改客户端文件、不含自动点击或无人值守按键宏。快捷回复与 `/hideout` 均需用户主动触发；实时监控及藏身处传送仅通过官方 Trade2 WebSocket 与 HTTP API 完成。
- **智能限流保护**：实时读取 `X-Rate-Limit-Ip` 响应头并预留安全余量，清晰显示官方 HTTP 错误详情。
- **可选 `POESESSID`（实时监控与防 403）**：常规查价默认免 Cookie 使用；使用 **实时物品监控 (`Live Search` / `⚡ Auto-Hideout`)** 或遇 `HTTP 403` 时，可在 **设置** 中本地填入浏览器 `POESESSID` 并点击一键校验（仅保存于本地磁盘，绝不上传或记入日志）。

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

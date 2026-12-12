<div align="center">

<img src="server/static/icon-192.png" width="88" height="88" alt="PicTune Icon" />

# PicTune

**把尼康 Z30 的照片直传到安卓手机，离线挑片、调色、排版。回到电脑，还能做 RAW 显影和 AI 后期。**

[![Release APK](https://img.shields.io/github/v/release/LameGz/pictune?label=下载%20APK&color=3DDC84&logo=android&logoColor=white)](https://github.com/LameGz/pictune/releases/latest)
[![Build Android APK](https://github.com/LameGz/pictune/actions/workflows/build-android-apk.yml/badge.svg)](https://github.com/LameGz/pictune/actions/workflows/build-android-apk.yml)
![Offline Filters](https://img.shields.io/badge/离线滤镜-65%20全彩%20+%20121%20机身曲线-0ea5e9)
![License](https://img.shields.io/badge/License-MIT-blue)
[![Tests](https://img.shields.io/badge/Tests-222%20Passing-22c55e)](CHANGELOG.md#验证记录)
[![LINUX DO](https://img.shields.io/badge/LINUX_DO-友情链接-ffb000?logo=linux&logoColor=white)](https://linux.do)

[下载安卓 APK](https://github.com/LameGz/pictune/releases/latest) · [快速开始](#快速开始) · [照片排版](#照片排版) · [更新日志](#更新日志)

[界面与相框预览](#-界面与-exif-相框效果预览) · [Z30 无线与 USB 直连](#-尼康-z30-无线直连与相机同步) · [65 套内置滤镜](#-65-套离线内置滤镜全家桶) · [桌面工作台](#-桌面专业工作台亮点)

</div>

---

## 更新日志

| 日期 | 版本 | 主要变化 |
| --- | --- | --- |
| 2026-12-12 | **开发中** | [跨页拼贴](#跨页拼贴)可以把 16 张照片排成 9 页，左右滑动时画面连续。新增 6 套拼图、4 款跨页相框和照片实时预览。 |
| 2026-12-12 | **开发中** | Pocket 和桌面工作台新增[照片排版](#照片排版)。调好色就能展示机身、添加胶卷片边、拼图或切图，也可以保留实况。 |
| 2026-12-04 | [v1.0.0](https://github.com/LameGz/pictune/tree/v1.0.0) | 安卓端支持 Z30 直传、连拍挑片、65 套离线滤镜、121 套机身预设和四款 EXIF 相框。 |

照片排版尚未随正式 APK 发布。想提前体验，可下载 [开发分支源码](https://github.com/LameGz/pictune/tree/feat/photo-composer)，然后[在本地预览](#本地预览排版)。

[查看完整更新日志与验证记录 →](CHANGELOG.md)

## 📸 界面与 EXIF 相框效果预览

<p align="center">
  <img src="docs/images/pocket-ui-showcase.jpg" alt="PicTune Pocket 手机端工作台、EXIF 相框与一键存进 Z30 界面" width="100%" />
</p>

<p align="center">
  <img src="docs/images/exif-frames-showcase.jpg" alt="经典白框、光影边框、拍立得、35mm 胶片全尺寸 EXIF 相框实测样张" width="100%" />
</p>

---

## 为什么做 PicTune？

外拍结束，你可以在手机上从一组连拍里挑出最清楚的一张，套上喜欢的颜色，再把拍摄参数和照片一起发出去。回到电脑前，PicTune 还能帮你归档原片、精调色彩。

| 模块 | 核心体验 | 适用场景 |
|---|---|---|
| **📱 PicTune Pocket** | 离线预览 **65 套尼康云创、理光 GR 和胶片滤镜**。在滤镜页加光影、拍立得、35mm 胶片或经典白框，保存高清图。 | 外拍调色、快速加框 |
| **[照片排版](#照片排版)** | 手机和桌面共用一套编辑器。支持 **95 款机身、25 种胶卷片边、15 套拼图、3 套切图和跨页拼贴**，可保存本机草稿。 | 展示器材、制作组照、发布九宫格 |
| **⚡ USB-C / Wi-Fi 直传 + 智能挑片** | **USB-C OTG 流式原片直传** + 净室 **ISO 15740 Wi-Fi PTP/IP 边拍边传** + **SD 读卡器 SAF**；自带 **NEF+JPG 自动配对**、连拍清晰度优选、`.NEF` 内嵌 JPEG 秒开与 Z30 快门次数查询。 | 无电脑快速拉图、连拍去糊挑片、回家插线增量归档 |
| **🎞️ 一键「存进 Z30」机身槽位** | 滤镜页一键呼出精简 **3×3 `C1–C9` 槽位面板**，通过 USB-C OTG 写入 121 套机身预设、当前滤镜转换曲线或「参考图提取影调」（写前自动备份 + 防误覆盖确认 + 逐字节校验）。 | 机身直出影调、离线预览与配方分享 |
| **🖥️ 桌面专业工作台（可选增强）** | 回家连上 Windows 后端即可解锁：**16-bit 相机 RAW 显影（`rawpy` -2 EV 高光预留）**、**HuiZeng AI 一键变好看**、**参考图一键抄色**、**一句话 AI 修图（OpenAI 兼容 / Ollama）**、**5 套创意设计海报**与 **S0–S6 商业同轴光影质检**。 | RAW 精修、16-bit 无损 TIFF 交付、商业级暗调后期 |

---

## 快速开始

### 📱 方式一：直接装安卓手机 APK（推荐，免配任何环境）

1. 打开本仓库的 **[GitHub Releases 最新版本](https://github.com/LameGz/pictune/releases/latest)**，直接点击下载 **`PicTune-Pocket-Android.apk`** 并安装到安卓手机（无需登录 GitHub）。
2. 如需最新开发版构建，也可在 [GitHub Actions · Build PicTune Pocket APK](https://github.com/LameGz/pictune/actions/workflows/build-android-apk.yml) 的 **Artifacts** 下载。
3. 底部是 **滤镜 / 同步 / 导出**，顶部「云创库」支持搜索、收藏与离线导入 `.NP3`、`.NCP`、`.cube`、`.zip`。离线内置 65 套全彩滤镜与 121 套 Z30 机身预设，选取 `.NEF` 时自动打开最大有效内嵌 JPEG。

> 如需本地自行编译 APK、配置 GitHub Pages 静态部署或 PWA 安装到主屏，请看 [android_shell/README.md](android_shell/README.md)。

---

### 💻 方式二：本机 Windows 启动完整工作台（兼做手机局域网主机）

**环境要求**：Python 3.11+（已在 Windows + Python 3.13 + CPU / 2 GB 显存实测通过）。

```powershell
# 1. 安装依赖（相机 RAW 支持可选安装 rawpy）
python -m pip install -r requirements.txt
python -m pip install rawpy

# 2. 一键启动服务（默认监听 8765，支持 -Port 指定端口）
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start_studio.ps1
```

启动后即可访问：
- **极简手机滤镜版**：`http://127.0.0.1:8765/mobile/`（同 Wi-Fi 下手机访问 `http://<电脑局域网IP>:8765/mobile/`）
- **桌面全功能专业版**：`http://127.0.0.1:8765/`（或 `/studio`）
- **交互式 S0–S6 商业流水线架构图**：`http://127.0.0.1:8765/architecture`

<details>
<summary>可选：启用本机 AI 一键变好看（HuiZeng Image-Adaptive-3DLUT，约 2.3 MB 权重）</summary>

```powershell
python -m pip install torch
python scripts/download_ai_lut.py
```

权重默认保存在 `.gitignore` 忽略的 `models/adaptive_3dlut/`，应用运行时不联网；未下载权重或未安装 PyTorch 时自动无缝切换为纯本地 Auto 测光闭环。

</details>

---

### 🌐 方式三：零后端纯静态离线部署（GitHub Pages / Cloudflare Pages）

```bash
python scripts/build_mobile_app.py
# 默认生成小于 4 MB 的 dist_mobile/，机身图片和附加字体可按需安装
python -m http.server 8890 --directory dist_mobile
```

---

## 照片排版

手机点顶部 **「排版」**，桌面点 **「照片排版」**。选中的照片会带上当前调色效果和可用的拍摄信息。也可以直接点「试用样片」，先看看效果。

### 六套精选拼图

![同一组照片套用漫游画报、纸上来信、落日拱廊、留白展签、银盐印样和宽银幕后的成片](docs/images/composer-gallery.jpg)

进入 **「拼图 → 拼图与切图」**，模板缩略图会换成你自己的照片。把最喜欢的照片移到第一位，选「漫游画报」或「落日拱廊」突出主图。想保留手帐感，可以试试「纸上来信」。标题可以改成旅行地名，也可以关闭。查看[每套版式能放几张照片](docs/photo-composer.md#精选版式)。

### 跨页拼贴

把 16 张照片放进朋友圈九宫格。下面从左到右展示第 1 页、滑到一半时的完整山路和第 2 页。

<p align="center">
  <img src="docs/images/pocket-swipe-reader.jpg" alt="第 1 页右侧显示山路的左半张" width="31%" />
  <img src="docs/images/pocket-swipe-middle.jpg" alt="在两页之间停住时两边合成同一张山路照片" width="31%" />
  <img src="docs/images/pocket-swipe-right.jpg" alt="第 2 页左侧显示山路的右半张" width="31%" />
</p>

1. 点「＋ 添加」选 16 张照片，进入 **「拼图 → 跨页拼贴」**。默认生成 9 页正方形图片，选「左右各半」时照片横跨相邻两页。
2. 选「原片无边」「月白画册」「暗房胶卷」或「手帐相纸」。点按选图，拖动取景，点「连滑预览」检查 8 处接缝。
3. 在「导出作品」保存 9 张 JPG。发朋友圈时按文件名末尾 **01 到 09** 的顺序选图。九宫格分三行显示，点开大图后按顺序左右滑动，第 3 到 4 页和第 6 到 7 页也连续。

跨页使用实况照片的静态封面。推荐保留正方形原尺寸，避免发布时单独裁剪某一页。详见[跨页构图与导出](docs/photo-composer.md#跨页构图与导出)。

### 其他排版方式

<p align="center">
  <img src="docs/images/pocket-film.jpg" alt="水印页为街景加上 Kodak Portra 400 胶卷片边" width="31%" />
  <img src="docs/images/pocket-triptych.jpg" alt="电影三联把三张照片横向取景后纵向拼成一张组照" width="31%" />
  <img src="docs/images/pocket-slice9.jpg" alt="九宫格切图预览显示单张风光照片的九个分区和导出顺序" width="31%" />
</p>

<p align="center">胶卷片边　·　电影三联　·　九宫格切图</p>

| 想做什么 | 在排版里怎么操作 |
| --- | --- |
| 展示拍摄器材 | 在「机身」搜索 Z30 等型号。可选 81 款数码机身和 14 款胶片机身，竖图可旋转机身或交换左右位置。 |
| 给一组照片统一署名 | 在「水印」选择居中或左右分栏，编辑 EXIF 显示内容和签名。在「导出作品」选择全部照片。原文件的 EXIF 保持不变。 |
| 做一张胶片风格的照片 | 进入「水印 → 胶卷片边」，从 25 种片边中选择一款，再选 135、半格、XPan 或 120 画幅。可叠加 LCD 或 LED 日期。 |
| 把多张照片拼成一张 | 进入「拼图」选电影三联、九宫格、长图或对比模板。拖动单格调整取景，双击复位。 |
| 把一张照片切成多张 | 在「拼图 → 社交切图」选九宫格、三联横切或四宫格。分别得到 9、3 或 4 张独立 JPG，预览线和编号不会印在照片上。 |

**导出时**，JPG 宽度可选 1440、2160 或 4096 像素。切图按每张的宽度计算。例如，九宫格切图选 1440，会得到 9 张宽度各为 1440 像素的图片。桌面工作台仍可单独导出 16 位 TIFF。

**保留实况**时，导入带视频的 Motion Photo，或同时选中同名的照片与 MOV / MP4。在「拼图与切图」点「预览实况」，在导出面板勾选「保留实况照片」。视频最长 3 秒，默认静音，可选择保留首张实况原声。播放效果取决于设备编解码能力和相册支持。

### 本地预览排版

在仓库根目录运行以下命令，只需 Python 3.11 及以上版本。

```bash
python scripts/build_offline_web.py
python -m http.server 8890 --bind 127.0.0.1 --directory dist_offline
```

用浏览器打开 [桌面工作台](http://127.0.0.1:8890/) 或 [Pocket](http://127.0.0.1:8890/mobile/)。水印、胶卷片边、拼图和切图可以直接试用。机身图片和三套附加字体约 30 MB，在「排版 → 偏好」选择「下载素材」或「导入 .ptgear」。安装后可离线使用。

[排版操作与快捷键](docs/photo-composer.md) · [预装离线素材](docs/photo-composer.md#本地安装素材) · [安卓实况导出](android_shell/README.md#照片排版与实况导出) · [截图样片署名](server/static/mobile/samples/NOTICE.md)

---

## 📶 尼康 Z30 无线直连与相机同步

### 1. 手机 Wi-Fi 无线直连 Z30（出门免线、免读卡器）
1. 在 Z30 机身菜单开启 **「连接至智能设备 → Wi-Fi 连接 → 建立 Wi-Fi 连接」**。
2. 安卓手机连接相机热点（提示“当前网络无法访问互联网”时选择**保持连接**）。
3. 打开 PicTune Pocket 进入 **「同步」**，点击 **「连接 Z30 相机」**（默认 `192.168.1.1:15740`，内置 Android `Network.bindSocket()` 强制绑卡与 8 秒保活心跳）。
4. 按拍摄日期浏览缩略图，点选照片自动拉取 FullHD 预览（或切换拉取 JPG 原图）直进滤镜页；开启 **「⚡ 边拍边传」** 后，相机每按一次快门即自动在手机弹出套色。

### 2. 安卓 USB-C 直连 Z30 与离线挑片

- 用支持 OTG 的 USB-C 数据线接上 Z30，在「同步 → USB-C 直连拉图（Z30）」授权后按拍摄日浏览。点缩略图把 JPG 或 NEF 原片拉入滤镜页，NEF 自动打开内嵌 JPEG。可多选原片批量保存。
- USB-C 直连、Wi-Fi 和读卡器共用挑片工具。同一天同名的 NEF 与 JPG 合成一张卡片，可优先选 JPG、优先选 NEF 或保存两者。已加载缩略图用于识别间隔不超过 3 秒的相似连拍和推荐最清晰帧。支持只看推荐、星标、隐藏模糊和一键选中推荐。星标保存在本机。
- 「滤镜 → 相框」提供经典白框、光影、拍立得和胶片，可与滤镜一起实时预览，用「存高清图」导出。各款均可显示日期和滤镜名，拍立得支持题词，胶片可加橙色日期。「导出 → 快门数 / EXIF 信息」显示有记录的总拍摄次数和机械快门次数。

### 3. USB-C 读卡器与 Windows 电脑同步
- **手机外拍插读卡器**：APK 内置原生 `CameraFolderPicker`（Android SAF），直接选中 SD 卡 `DCIM/` 目录按拍摄日选片套滤镜。
- **回家插线连电脑**：在电脑端「同步」页一键扫描 Windows USB MTP 相机（免驱兼容 Z30，采用独立暂存目录 + 预期字节/句柄校验彻底避免重名误删与大图截断，按 EXIF 拍摄日归档、按大小+逐字节幂等去重、自动配对 NEF+JPG）。
- **新款 Z 机身（Z8 / Z9 / Zf / Z6III / Z50II）**：后端内置轻量 `pyftpdlib`（MIT）FTP/FTPS 收件箱，支持机内原生无线自动传图并通过 SSE 实时推上屏。

---

## 🎞️ 65 套离线内置滤镜全家桶

所有 30 卷 33³ 胶片色表均以 **12-bit 定点 + 16-bit 差分 gzip（`.lut3d.gz`）** 紧凑打包，总计仅 **1.77 MB**（与原始 ASCII `.cube` 最大误差仅 `0.00012`，浏览器解码 `< 4.2 ms`）：

| 分类 | 数量 | 包含代表风格 | 来源与许可 |
|---|---:|---|---|
| **尼康云创 `.NP3`** | 32 | `AirGreen_Gunji`、`Japanesque_Arashida`、`24Look`、`Filmic_Fabio`、`MOSS_Nagisa`、`QUIET_Nagisa`、`VINTAGEPort_Fuji`、`Hidamari_Haruka` 等 | [Timor88/NikonNP3](retouch_pipeline/assets/nikon_cloud_pack/NOTICE.md)（个人离线自用） |
| **理光 GR `.NP3`** | 3 | `GR Positive Film（正片）`、`GR Negative Film（负片）`、`GR Bleach Bypass（漂白）` | [yunmin311/nikon-np3-recipes](retouch_pipeline/assets/nikon_gr_pack/ATTRIBUTION.md)（署名可用） |
| **富士胶片 33³** | 7 | `富士业务卷 Industrial 100`、`Pro 400H`、`Superia X-TRA 400`、`Provia 100F`、`Velvia 50/100`、`Acros 100 II` | [GlassMeter](retouch_pipeline/assets/film_pack/ATTRIBUTION.md)（CC BY 4.0） |
| **柯达胶片 33³** | 13 | `Portra 160/400/800`、`Gold 200`、`ColorPlus 200`、`UltraMax 400`、`Ektar 100`、`Ektachrome E100`、`Tri-X 400`、`T-Max`、`Double-X` | [GlassMeter](retouch_pipeline/assets/film_pack/ATTRIBUTION.md)（CC BY 4.0） |
| **CineStill 33³** | 3 | `CineStill 50D`、`CineStill 400D`、`CineStill 800T` | [GlassMeter](retouch_pipeline/assets/film_pack/ATTRIBUTION.md)（CC BY 4.0） |
| **伊尔福黑白 33³** | 7 | `HP5 Plus 400`、`FP4 Plus 125`、`Delta 100/400/3200`、`Pan F 50`、`XP2 Super 400` | [GlassMeter](retouch_pipeline/assets/film_pack/ATTRIBUTION.md)（CC BY 4.0） |

### 导出给尼康 Z30 机内直出
在「滤镜」选好效果后点「存进 Z30」。应用自动复用机身预设或把当前滤镜转换成机身影调，也可以先用「参考图提取影调」。手机上保留完整滤镜色彩。「高级选项」提供拟合指标、曲线和文件导出，「导出 → 管理 Z30 槽位」也可进入这些选项。

Android 上用 USB-C 数据线连接 Z30，选槽位后点「USB-C 写入 Z30」。应用按需请求授权并读取槽位。读取前推荐 C9，读取后优先推荐编号最大的空槽。覆盖需在面板内确认，应用备份原载荷并逐字节校验读回结果。Wi-Fi 直写属于实验功能。PicTune 的 USB-C 和 Wi-Fi 写入仍待真机核验。 [Android 使用说明](android_shell/README.md)

网页和 APK 均可导出 614 字节的 `.z30` 或 `.bin`。`PICCON01.NP3` 仍可复制到 SD 卡的 `NIKON/CUSTOMPC/`，再从 Z30 的「管理优化校准」载入。Z30 通过 SD 卡导入时只保留基础参数，曲线会被丢弃。

FastAPI 提供 `GET /api/z30/presets`，以及 multipart 表单接口 `POST /api/z30/fit-filter` 和 `POST /api/z30/fit-photo`。滤镜接口接受 `filter_id` 或 `curve` 文件，参考图接口接受 `image`，两者均返回曲线数据和 Base64 载荷。

---

## 🖥️ 桌面专业工作台亮点

当你在电脑打开 `/`（或 `/studio`）时，除了 65 套滤镜外还提供完整非破坏性后期工具链：
- **真 16-bit 相机 RAW 显影**：基于 `rawpy` / LibRaw，支持 `NEF / CR2 / CR3 / ARW / DNG / RAF / ORF / RW2`，解码时预留 `-2 EV` 浮点高光余量，经场景参考 Sigmoid / Filmic 平滑压缩；普通 JPG 严格保持原始白点绝不压灰。
- **零术语小白调色 + 专业抽屉**：默认仅露风格卡、3 滑块、参考图一键抄色（OKLab MKL 最优传输 + 肤色保护）和一句话修图；右上角可展开 8 通道 HSL、四区影调、双色轮、风光分区、人像三频（1.0× 毛孔锁定）与 `.cube` LUT。
- **可插拔 AI API（三档隐私保护）**：兼容 OpenAI / DeepSeek / 通义千问 / Gemini 兼容代理 / 本地 Ollama，支持 **纯本地离线 / 仅发直方图统计 / 发去 EXIF 的 768px 预览**；顶部 **「🎨 创意海报」** 内置 5 套海报风格模板并支持接入 Image 2.5 中转站出图。
- **S0–S6 商业同轴大光影流水线**：支持命令行单张/批处理及 13 条红线自动化质检与最多 3 次参数回调。

---

## 🏗️ 系统架构与项目结构

```mermaid
flowchart LR
  subgraph Camera["相机与素材来源"]
    Z30W["尼康 Z30 Wi-Fi\n(ISO 15740 PTP/IP)"]
    SD["USB-C SD 读卡器\n(Android SAF)"]
    USB["Windows USB / FTP\n(修复版 CameraSync)"]
  end

  subgraph Mobile["PicTune Pocket · 安卓 APK / 离线 PWA"]
    MUI["极简 3-Tab 手机端\n滤镜 · 云创库 · 同步"]
    JSE["纯前端离线引擎\n33³ .lut3d.gz · NP3/NCP 解析\nIndexedDB · 8ms 实时预览"]
    NAT["Capacitor 原生桥\nNikonPtpWifi · PhotoExport\nCameraFolderPicker · MotionMuxer"]
  end

  subgraph Desktop["可选：Windows / NAS 增强后端 (FastAPI)"]
    LIB["SQLite 持久照片库\nEXIF 归档 · 逐字节去重 · SSE"]
    ENG["32-bit 线性光引擎\nrawpy RAW · HuiZeng AI LUT\n暗房 · 人像三频 · S0-S6 QA"]
    NP3["Python 尼康 NP3 双向引擎\n0310 / 0300 / NCP"]
  end

  LAYOUT["手机与桌面共用照片排版\n机身 · 水印 · 拼图 · 切图"]
  JSE --> LAYOUT
  ENG -->|PNG| LAYOUT
  LAYOUT -->|安卓保存| NAT
  Z30W --> NAT
  SD --> NAT
  NAT <--> MUI
  MUI <--> JSE
  USB --> LIB
  Z30W -.-> LIB
  MUI -. "局域网 / Tailscale 可选联机" .-> LIB
  LIB <--> ENG
  LIB <--> NP3
```

<details>
<summary>📂 目录结构一览</summary>

```text
pictune/
├── retouch_pipeline/          # 核心 Python 引擎
│   ├── nikon_ptpip.py         # 净室 ISO 15740 尼康 Wi-Fi PTP/IP 客户端
│   ├── camera_sync.py         # 修复版 Windows Shell USB MTP + 目录 + FTP 同步
│   ├── library.py             # SQLite 持久照片库、逐字节去重与 SSE 广播
│   ├── nikon_np3.py           # 尼康 .NP3 (0310/0300) & .NCP 双向编解码与拟合
│   ├── raw_io.py / color.py   # rawpy -2EV 显影、OKLab、CubeLUT / .lut3d.gz
│   ├── darkroom.py            # 四区影调、8 通道 HSL、双色轮、去灰与清晰度
│   ├── adaptive_lut.py        # HuiZeng Image-Adaptive-3DLUT 推理封装
│   ├── color_transfer.py      # 纯 NumPy OKLab MKL 参考图抄色
│   ├── creative_posters.py    # 5 套创意海报模板与 Image 2.5 中转客户端
│   ├── stage0..stage6_*.py    # S0–S6 商业同轴光影与 13 条红线 QA 闭环
│   └── assets/                # 30 卷紧凑胶片 LUT + 3 套 GR + 32 套尼康云创 NP3
├── server/
│   ├── app.py / studio.py / sync_cloud.py   # FastAPI 服务与全量 REST/SSE 接口
│   └── static/
│       ├── mobile/            # 极简 3-Tab 手机版前端（APK & PWA 首页）
│       ├── composer/          # 手机与桌面共用的排版编辑器、胶卷片边和实况导出
│       ├── np3_browser.js     # 纯浏览器端 .NP3/.NCP/ZIP 解析与 Z30 导出
│       ├── offline_engine.js  # 纯浏览器端 .lut3d.gz 与 NP3 8ms 实时渲染
│       └── index.html         # 桌面全功能专业工作台
├── android_shell/             # 极简 Capacitor Android 壳与原生 Java 插件
│   └── native/                # 相机传图、相册保存和实况视频封装
├── scripts/                   # 离线打包、胶片压缩、预览烘焙与实拍对照脚本
│   └── gear_pack.py           # 生成并校验可选的机身与字体素材包
├── .github/workflows/         # 自动构建 Android APK & 部署 GitHub Pages
├── docs/                      # 技术调研、架构蓝图与审计报告
├── CHANGELOG.md               # 开发中功能、版本记录与验证范围
└── tests/                     # 后端、相机协议、排版与浏览器离线测试
```

</details>

<details>
<summary>⌨️ CLI 命令行与核心 REST API 速查</summary>

```powershell
# 运行全量测试，或单独验证排版
python -m pytest -q
python -m pytest -q tests/test_composer.py

# 打包极简手机纯静态离线包 dist_mobile/
python scripts/build_mobile_app.py

# 商业同轴 S0–S6 命令行单张 / 批量处理
python -m retouch_pipeline run "照片.tif" -o runs/out --theta-deg auto
python -m retouch_pipeline batch "输入目录" -o runs/batch
```

| 路由分组 | 关键端点（前缀 `/api/v2`） |
|---|---|
| **Z30 无线与同步** | `POST /sync/ptpip/connect` · `GET /sync/ptpip/photos` · `POST /sync/ptpip/import` · `GET /sync/usb/devices` · `POST /sync/usb/import` · `POST /sync/folder` · `GET /sync/events` (SSE) |
| **持久照片库** | `GET/POST /library/assets` · `GET /library/dates` · `POST /library/assets/{id}/open` · `PATCH/DELETE /library/assets/{id}` |
| **尼康云创配方** | `GET /nikon/recipes` · `POST /nikon/recipes/import` · `POST /session/{sid}/apply-np3/{id}` · `POST /session/{sid}/export-np3` |
| **工作台调色** | `POST /session` · `POST /session/{sid}/update` · `POST /session/{sid}/instruct` · `POST /session/{sid}/reference` · `POST /session/{sid}/export?format=jpg\|png\|tiff16` |
| **创意海报** | `GET /creative/styles` · `POST /creative/prompt` · `POST /creative/generate` |

</details>

---

## 致谢与开源授权边界

本项目的核心代码与第三方素材分别遵循各自的授权说明。

- **照片排版**采用 [GearLab 1.1.7](https://github.com/vacate0506/GearLab/tree/7c73eb80d2f092665b7a84c3e5c9ad78092ffcfd) 的机身目录、屏幕坐标和胶卷参数。默认构建不含上游机身图片和字体。请在分发带素材的安装包前核对[素材来源和授权说明](docs/photo-composer.md#来源与校验)。
- **核心工程与算法**：本仓库自研代码、净室 ISO 15740 PTP/IP 实现、暗房/MKL 迁移与 `.NP3` 编解码器均为开源实现；设计参考了 `LUMEN RAW`（MIT）、`LightCraft`（MIT/Apache-2.0）、`ssssota/nikon-flexible-color-picture-control`（MIT）、`b-z/Nikon-Recipes-to-LR-Profiles`（MIT）与 `darktable`。
- **GlassMeter 30 卷胶片 LUT（`retouch_pipeline/assets/film_pack/` & `film_luts/`）**：署名 **TrondW / GlassMeter**，采用 **CC BY 4.0**，详见 [ATTRIBUTION.md](retouch_pipeline/assets/film_pack/ATTRIBUTION.md)。
- **理光 GR 原生 `.NP3`（`retouch_pipeline/assets/nikon_gr_pack/`）**：源自 **yunmin311/nikon-np3-recipes**，保留署名说明，详见 [ATTRIBUTION.md](retouch_pipeline/assets/nikon_gr_pack/ATTRIBUTION.md)。
- **Z30 机身影调预设与 USB 协议实现**源自 MIT 许可的 **haotiandi1011-lgtm/1dlut-z30-filters**，并保留 **laoziocean-code/z-cloud-ai** 的 MIT 许可和 **nikonpc.com** 社区 NCP 数据来源。 [Z30 署名与许可证](retouch_pipeline/assets/z30_tone_pack/ATTRIBUTION.md)
- **尼康云创 32 套 `.NP3`（`retouch_pipeline/assets/nikon_cloud_pack/`）**：整理自 **Timor88/NikonNP3** 社区合集，仅作个人学习与离线体验，详见 [NOTICE.md](retouch_pipeline/assets/nikon_cloud_pack/NOTICE.md)。
- **可选研究权重（不随仓分发）**：`HuiZeng/Image-Adaptive-3DLUT` 代码遵循 [Apache-2.0](retouch_pipeline/assets/Image-Adaptive-3DLUT-LICENSE.txt)，其 FiveK 预训练权重由 `scripts/download_ai_lut.py` 按需下载至 `.gitignore` 忽略的 `models/` 目录；OpenCV Zoo YuNet 人脸模型遵循 [MIT](retouch_pipeline/YuNet-LICENSE.txt)。

---

## 🔗 友情链接

- **[LINUX DO](https://linux.do)** — 真诚、友善、团结、专业，共建你我引以为荣之社区。

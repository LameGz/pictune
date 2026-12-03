<div align="center">

<img src="server/static/icon-192.png" width="88" height="88" alt="PicTune Icon" />

# PicTune

**专为尼康 Z30 与安卓摄影玩家打造的一体化「离线滤镜 APK · 无线传图 · 自建尼康云创 · AI 后期工作台」**

[![Build Android APK](https://github.com/LameGz/pictune/actions/workflows/build-android-apk.yml/badge.svg)](https://github.com/LameGz/pictune/actions/workflows/build-android-apk.yml)
![Android APK](https://img.shields.io/badge/Android%20APK-~8.08%20MB%20离线可用-3DDC84?logo=android&logoColor=white)
![Offline Filters](https://img.shields.io/badge/内置离线滤镜-65%20套%20(8ms%20切换)-0ea5e9)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-173%20Passing-22c55e)

[下载安卓 APK](#-方式一直接装安卓手机-apk推荐) · [Z30 Wi-Fi 无线直连](#-尼康-z30-无线直连与相机同步) · [65 套内置滤镜](#-65-套离线内置滤镜全家桶) · [桌面专业工作台](#-方式二本机-windows-启动完整工作台) · [架构与开发](#-系统架构与项目结构)

</div>

---

## 为什么做 PicTune？

用尼康 Z30 外出拍照时，痛点往往非常集中：官方传输偶尔掉线、Z30（EXPEED 6）机内刷不进新款尼康云创 `0310` 灵活颜色配方、传统专业修图软件滑块太多太重、外拍没有电脑和网络时没法快速出片。

**PicTune** 把原本分散的三个工作流合而为一：

| 模块 | 核心体验 | 适用场景 |
|---|---|---|
| **📱 PicTune Pocket（极简手机 APK）** | 仅 **~8 MB**、**100% 离线可用**。选图 → 刷 **65 套尼康云创 / 理光 GR / 真胶片滤镜**（中位 **8 ms** 切换）→ 长按看原图 → 调浓淡 → 原尺寸高清直存系统相册。 | 外拍随手出片、断网离线修图、小红书/朋友圈极速发图 |
| **📶 Z30 无线直连 + 多通道同步** | 净室实现 **ISO 15740 PTP/IP** 安卓原生直连（强制绑定 Wi-Fi 网卡 + 8 秒保活 + 电量读取 + **边拍边传**）；同步整合 **USB-C 读卡器** 与 **修复版 Windows USB 同步**（按 EXIF 日期归档、逐字节去重、NEF+JPG 配对）。 | 无电脑无线拉图、USB-C 读卡器导卡、回家插线增量归档 |
| **🎞️ 尼康优化校准** | Android 可通过 USB-C OTG 写入 Z30 的 C1–C9。支持 121 套机身预设、由当前滤镜或参考照片生成的 256 点曲线，以及兼容 SD 卡导入的 `PICCON01.NP3`。 | 机身直出影调、离线预览与配方分享 |
| **🖥️ 桌面专业工作台（可选增强）** | 回家连上 Windows 后端即可解锁：**16-bit 相机 RAW 显影（`rawpy` -2 EV 高光预留）**、**HuiZeng AI 一键变好看**、**参考图一键抄色**、**一句话 AI 修图（OpenAI 兼容 / Ollama）**、**5 套创意设计海报**与 **S0–S6 商业同轴光影质检**。 | RAW 精修、16-bit 无损 TIFF 交付、商业级暗调后期 |

---

## 快速开始

### 📱 方式一：直接装安卓手机 APK（推荐，免配任何环境）

1. 打开本仓库的 [GitHub Actions · Build PicTune Pocket APK](https://github.com/LameGz/pictune/actions/workflows/build-android-apk.yml)，点击最近一次绿色成功的构建记录。
2. 在页面底部 **Artifacts** 下载 `PicTune-Pocket-Android`，解压得到 `PicTune-Pocket-Android.apk` 并安装到安卓手机。
3. 底部是 **滤镜 / 同步 / 导出**，顶部的「云创库」可搜索、收藏和离线导入 `.NP3`、`.cube`、`.zip`。离线可用 65 套手机滤镜和 121 套 Z30 机身影调预设。选取 NEF 时，编辑器打开文件内最大的有效嵌入 JPEG。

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
# 生成完全自包含的 dist_mobile/（约 3.6 MB），可直接托管到任意 HTTPS 静态站点
python -m http.server 8890 --directory dist_mobile
```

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
- 「导出 → EXIF 相框」有经典底部白框、暗黑影廊框和极简胶片细边三款，可实时预览并按编辑图像尺寸导出带框 JPG。快门信息分别显示总拍摄次数和机械快门次数，有值才显示。相框不显示 GPS。电脑照片库可用 `GET /api/v2/library/assets/{asset_id}/exif` 读取相同字段。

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
在「导出」可以保存原尺寸 JPG，并用「直写 Z30 机身槽位」选择内置机身预设、拟合当前滤镜或离线拟合参考照片。当前滤镜拟合会显示 ΔE₀₀、亮度、RGB 和 Lab 的均值与 P95。单条 1D 曲线只能近似影调，分色相与分离色调保留在手机端。照片拟合基于亮度分位数，可使用 JPG、PNG、WebP、受设备解码支持的 HEIC 或 NEF 内嵌 JPEG。

Android 上用 USB-C 数据线连接 Z30，授权后读取 C1–C9。默认选中 C9。写入前会先读取和保留原槽位的二进制备份，占用槽位需要确认。成功以读回 614 字节完全一致为准。36 字节仅参数备份由应用保留，机身完整曲线写入接口只能恢复 614 字节备份。Wi-Fi 直写属于实验功能。上游验证使用 Z30 C 1.20，PicTune 的 USB-C 和 Wi-Fi 写入仍待真机核验。 [Android 使用说明](android_shell/README.md)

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

  subgraph Mobile["PicTune Pocket · 安卓 APK / 离线 PWA (~8 MB)"]
    MUI["极简 3-Tab 手机端\n滤镜 · 云创库 · 同步"]
    JSE["纯前端离线引擎\n33³ .lut3d.gz · NP3/NCP 解析\nIndexedDB · 8ms 实时预览"]
    NAT["Capacitor 原生桥\nNikonPtpWifi · PhotoExport\nCameraFolderPicker"]
  end

  subgraph Desktop["可选：Windows / NAS 增强后端 (FastAPI)"]
    LIB["SQLite 持久照片库\nEXIF 归档 · 逐字节去重 · SSE"]
    ENG["32-bit 线性光引擎\nrawpy RAW · HuiZeng AI LUT\n暗房 · 人像三频 · S0-S6 QA"]
    NP3["Python 尼康 NP3 双向引擎\n0310 / 0300 / NCP"]
  end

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
│       ├── np3_browser.js     # 纯浏览器端 .NP3/.NCP/ZIP 解析与 Z30 导出
│       ├── offline_engine.js  # 纯浏览器端 .lut3d.gz 与 NP3 8ms 实时渲染
│       └── index.html         # 桌面全功能专业工作台
├── android_shell/             # 极简 Capacitor Android 壳与原生 Java 插件
│   └── native/                # NikonPtpWifi.java / PhotoExport.java / CameraFolderPicker.java
├── scripts/                   # 离线打包、胶片压缩、预览烘焙与实拍对照脚本
├── .github/workflows/         # 自动构建 Android APK & 部署 GitHub Pages
├── docs/                      # 技术调研、架构蓝图与审计报告
└── tests/                     # 173 项全栈自动化测试（含无头手机断网实测）
```

</details>

<details>
<summary>⌨️ CLI 命令行与核心 REST API 速查</summary>

```powershell
# 运行全部 173 项自动化测试（含后端、PTP/IP 模拟相机、离线浏览器实测）
python -m pytest -q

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
| **工作台调色** | `POST /session` · `POST /session/{sid}/update` · `POST /session/{sid}/instruct` · `POST /session/{sid}/reference` · `POST /session/{sid}/export?format=jpg\|tiff16` |
| **创意海报** | `GET /creative/styles` · `POST /creative/prompt` · `POST /creative/generate` |

</details>

---

## 致谢与开源授权边界

本项目严格区分核心代码与第三方素材授权，便于个人自用与后续合规裁剪：

- **核心工程与算法**：本仓库自研代码、净室 ISO 15740 PTP/IP 实现、暗房/MKL 迁移与 `.NP3` 编解码器均为开源实现；设计参考了 `LUMEN RAW`（MIT）、`LightCraft`（MIT/Apache-2.0）、`ssssota/nikon-flexible-color-picture-control`（MIT）、`b-z/Nikon-Recipes-to-LR-Profiles`（MIT）与 `darktable`。
- **GlassMeter 30 卷胶片 LUT（`retouch_pipeline/assets/film_pack/` & `film_luts/`）**：署名 **TrondW / GlassMeter**，采用 **CC BY 4.0**，详见 [ATTRIBUTION.md](retouch_pipeline/assets/film_pack/ATTRIBUTION.md)。
- **理光 GR 原生 `.NP3`（`retouch_pipeline/assets/nikon_gr_pack/`）**：源自 **yunmin311/nikon-np3-recipes**，保留署名说明，详见 [ATTRIBUTION.md](retouch_pipeline/assets/nikon_gr_pack/ATTRIBUTION.md)。
- **Z30 机身影调预设与 USB 协议实现**源自 MIT 许可的 **haotiandi1011-lgtm/1dlut-z30-filters**，并保留 **laoziocean-code/z-cloud-ai** 的 MIT 许可和 **nikonpc.com** 社区 NCP 数据来源。 [Z30 署名与许可证](retouch_pipeline/assets/z30_tone_pack/ATTRIBUTION.md)
- **尼康云创 32 套 `.NP3`（`retouch_pipeline/assets/nikon_cloud_pack/`）**：整理自 **Timor88/NikonNP3** 社区合集，仅作个人学习与离线体验，详见 [NOTICE.md](retouch_pipeline/assets/nikon_cloud_pack/NOTICE.md)。
- **可选研究权重（不随仓分发）**：`HuiZeng/Image-Adaptive-3DLUT` 代码遵循 [Apache-2.0](retouch_pipeline/assets/Image-Adaptive-3DLUT-LICENSE.txt)，其 FiveK 预训练权重由 `scripts/download_ai_lut.py` 按需下载至 `.gitignore` 忽略的 `models/` 目录；OpenCV Zoo YuNet 人脸模型遵循 [MIT](retouch_pipeline/YuNet-LICENSE.txt)。

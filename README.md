<div align="center">

<img src="server/static/icon-192.png" width="76" height="76" alt="PicTune 光圈图标" />

# PicTune

**手机离线修图、拼图，支持尼康 Z30 直传。**

[![Android APK](https://img.shields.io/github/v/release/LameGz/pictune?label=Android&color=3d7c55&logo=android&logoColor=white)](https://github.com/LameGz/pictune/releases/latest)
[![Android 构建](https://github.com/LameGz/pictune/actions/workflows/build-android-apk.yml/badge.svg)](https://github.com/LameGz/pictune/actions/workflows/build-android-apk.yml)
[![代码许可 MIT](https://img.shields.io/badge/License-MIT-386850)](LICENSE)
[![LINUX DO](https://img.shields.io/badge/LINUX_DO-友情链接-ffb000)](https://linux.do)

**[下载 v1.0.0 APK](https://github.com/LameGz/pictune/releases/download/v1.0.0/PicTune-Pocket-Android.apk)** · **[体验内测版](#快速开始)** · [桌面版](#桌面工作台) · [更新日志](CHANGELOG.md)

</div>

**安卓免费内测已开启。** 可从[内测分支](https://github.com/LameGz/pictune/tree/feat/photo-composer)体验新版「修图」首页、拼图和排版。[正式版 v1.0.0](https://github.com/LameGz/pictune/releases/tag/v1.0.0) 支持传图、挑片、调色和相框，尚未包含这次更新。

![PicTune Pocket 内测版实录，从修图首页到滤镜预览、拼图选版和导出的漫游画报](docs/images/pocket-workflow.jpg)

上图用 **PicTune Pocket** 给电车照片套上 40% 的 Air Green，再加两张细节照，拼成一页旅行画报。用手机相册里的照片就能试。需要显影 RAW、管理照片库或导出 16 位 TIFF 时，可以用电脑上的[桌面工作台](#桌面工作台)。

[修图与滤镜](#修图与滤镜) · [拼图与排版](#照片排版) · [传图](#相机传图) · [免费版与 Pro](#免费版与-pro-计划) · [开发指南](docs/development.md)

## 快速开始

| 想做什么 | 从哪里开始 |
| --- | --- |
| 在安卓手机上修图、传图 | 打开 [Releases](https://github.com/LameGz/pictune/releases/latest)，下载并安装 `PicTune-Pocket-Android.apk`。只修相册里的照片时，无需连接相机或电脑。 |
| 体验新版首页、拼图和排版 | 已有内测版可直接[试做画报](#试做一张旅行画报)。也可下载 [内测分支 ZIP](https://github.com/LameGz/pictune/archive/refs/heads/feat/photo-composer.zip)，解压后[本地预览](#本地预览)或[构建安卓 APK](android_shell/README.md#本地构建)。 |
| 在电脑上精修、批量处理 | [启动桌面工作台](#桌面工作台)，用浏览器打开本机服务。 |

### 试做一张旅行画报

1. 在新版 **修图 → 拼图** 点 **试用样片**。也可以点 **选择多张照片**，从相册挑一张主图和两张细节照。
2. 选 **漫游画报**，把主图移到第一位。拖动画面调整取景，在「版式标题」里把 `Wander` 换成旅行地名。
3. 点 **导出作品 → 保存 JPG**。默认宽度 2160 像素，这套版式会得到一张 2160 × 2700 的图片。

在 Android 10 及以上版本，图片默认保存到 `Pictures/PicTune/`，网页版由浏览器下载。[查看其他保存方式](android_shell/README.md#离线套色与导出)

### 本地预览

在内测分支的项目根目录运行以下命令。只需 Python 3.11 或更高版本，构建脚本使用标准库。

```bash
python scripts/build_offline_web.py
python -m http.server 8890 --bind 127.0.0.1 --directory dist_offline
```

打开 [Pocket 手机版](http://127.0.0.1:8890/mobile/) 或 [桌面网页版](http://127.0.0.1:8890/)。这两个静态页面都能试用滤镜和排版。手机直连相机需要安卓 APK，完整 RAW 显影需要[桌面服务](#桌面工作台)。

## 修图与滤镜

内测版底部是 **修图、同步、导出**。日常编辑从「修图」首页开始。

| 首页入口 | 可以做什么 |
| --- | --- |
| **选照片** | 从相册或读卡器打开照片，试滤镜、调明暗和冷暖、加相框。长按画面查看原图，也可分屏对比。 |
| **拼图** | 一次选多张照片，用自己的照片预览不同模板。也可以把一张照片切成多个文件。 |
| **排版** | 添加相机机身、拍摄参数、签名、胶卷片边和日期，给一组照片统一排版。 |
| **云创库** | 搜索、收藏配方，离线导入 `.NP3`、`.NCP`、`.cube` 或 `.zip`。 |

打开照片后，上述入口会留在画面上方。调色后直接点「拼图」或「排版」，当前效果和拍摄信息会一起带过去。临时返回首页后，点「继续修图」可恢复本次调整。

### 65 款离线滤镜

内置 **32 款尼康云创配方、3 款理光 GR 风格配方、30 款胶片模拟**。下图使用同一张示例图，三款滤镜的浓度都设为 100%。

![同一处海边车站的原图、Air Green、Summertime 与柯达 Tri-X 400 对比](docs/images/pocket-filters.jpg)

用「滤镜浓淡」滑杆控制效果。想在照片上留下拍摄参数，可在「相框」选经典白框、光影、拍立得或胶片，再点 **存高清图**。要保留未经调色的 JPG，点 **导出 → 保存原图 JPG**。

<details>
<summary>查看四款 EXIF 相框的横图和竖图效果</summary>

![经典白框、光影、拍立得和胶片相框的横竖构图对照](docs/images/exif-frames-showcase.jpg)

「导出 → 快门数 / EXIF 信息」还能查看照片中有记录的镜头参数、拍摄次数和机械快门次数。

</details>

## 照片排版

手机和桌面共用排版编辑器，提供 **16 套拼图模板**和 **3 套单图切片模板**。「九宫格」把多张照片拼成一张，「九宫格切图」把一张照片拆成九张。

| 手上的照片 | 想得到的成片 | 操作 |
| --- | --- | --- |
| 16 张照片 | 一张 4×4 网格图 | 一次选入 16 张，或选「基础拼图 → 多图网格」。 |
| 9 张照片 | 一张九宫格拼图 | 选「基础拼图 → 九宫格」。 |
| 1 张照片 | 九张可以按顺序发布的独立图片 | 选「社交切图 → 九宫格切图」。也可三联横切或四宫格切图。 |
| 一组照片 | 每张都有相同的签名或参数栏 | 在「排版 → 水印」设置样式，导出时选「全部」。 |

### 六套精选拼图

![同一组照片分别排成漫游画报、纸上来信、落日拱廊、留白展签、银盐印样和宽银幕](docs/images/composer-gallery.jpg)

想突出一张主图，试试「漫游画报」或「落日拱廊」。想按时间讲故事，选「宽银幕」。照片多于模板容量时，切换到「多图网格」可以全部排进去。[查看六套版式的容量和画幅](docs/photo-composer.md#精选版式)

<details>
<summary>查看胶卷片边、电影三联和九宫格切图的操作界面</summary>

<p align="center">
  <img src="docs/images/pocket-film.jpg" alt="水印编辑器中的胶卷片边与日期" width="31%" />
  <img src="docs/images/pocket-triptych.jpg" alt="三张照片拼成一张电影三联" width="31%" />
  <img src="docs/images/pocket-slice9.jpg" alt="一张照片切成九张时的分区和保存顺序" width="31%" />
</p>

</details>

### 机身、水印与实况

- **机身展示**可以从 95 款机身中选择外观。机身图与三套附加字体约 30 MB，在「偏好 → 机身与字体」[按需安装](docs/photo-composer.md#本地安装素材)。相机直连范围见[相机传图](#相机传图)。
- **水印**可显示 EXIF、签名和日期。25 种胶卷片边支持 135、半格、XPan 和 120 画幅，无需额外下载。
- 做**实况拼图**时，直接添加 Motion Photo，或同时选中同名照片和 MOV / MP4。可保留最长 3 秒的动态画面和首张实况原声，播放取决于设备和相册。[实况导出说明](android_shell/README.md#照片排版与实况导出)
- 要在下次打开时**继续编辑**，在「偏好」开启「在此设备保留照片与排版」。

导出 JPG 可选 1440、2160 或 4096 像素宽度，切图按每张计算。[完整排版指南与快捷键](docs/photo-composer.md)

## 相机传图

在安卓 APK 的 **同步** 页选择连接方式。其他相机拍的照片也可以先导入系统相册，再从「选照片」打开。

| 连接方式 | 怎么用 |
| --- | --- |
| [尼康 Z30 · USB-C](android_shell/README.md#usb-c-otg-浏览和保存原片) | 用数据线连接支持 OTG 的手机，点「连接 USB-C 相机」并授权。可按日期浏览，批量保存 JPG、NEF 或两者。 |
| [尼康 Z30 · Wi-Fi](android_shell/README.md#z30-wi-fi-直连) | 手机加入相机热点后，点「连接 Z30 相机」。可开启「边拍边传」。默认先看预览，想用完整 JPG 修图时选择「JPG 原图」。 |
| [读卡器或电脑](android_shell/README.md#读卡器和电脑同步) | 接读卡器后选择 SD 卡的 `DCIM` 目录，或连接已启动服务的电脑浏览照片库。 |

**挑片**时，同一天、同名的 NEF 和 JPG 会合成一张卡片。PicTune 根据已加载的缩略图为相似连拍推荐清晰帧，可以只看推荐或给照片加星。手机打开 NEF 时使用内嵌 JPEG，想调整 RAW 原始数据请用桌面工作台。

除 65 款滤镜外，「Z30 机身」分类另有 **121 套影调预设**。可以选用预设、从参考图提取影调，或将当前滤镜转换为明暗曲线，再点「存进 Z30」选择槽位。写入的曲线只传递影调，完整滤镜色彩保留在手机端。

> PicTune 对 Z30 的 C1–C9 槽位写入仍待真机核验，Wi-Fi 直写为实验功能。准备写入前，请先了解[空槽选择、备份与恢复](android_shell/README.md#usb-c-otg-写入-z30-机身曲线)。

## 免费版与 Pro 计划

**免费版**保留日常传图、挑片、常用滤镜、基础拼图模板和高清保存。从选片到导出一组照片都可以免费完成。

**Pro 是可选升级，尚未上线。** 定价会尽量亲民，具体价格和上线时间还没定。以下功能都在规划中。

- 让不同模板可以混搭拼贴，增加独立相框。
- 增加 PicTune 原生滤镜和胶片模拟，把常用的曝光、色温和曲线调法整理成预设。
- 让更多相机可以直传到手机，提升连续传图的稳定性。

## 桌面工作台

用电脑打开照片库，按拍摄日期归档和去重。工作台支持 RAW 显影、参考图配色、HSL 和影调调整、批量处理与 16 位 TIFF 导出。桌面「专业模式」是现有的调色工具，与上面的 Pro 计划分开。

在项目根目录用 Python 3.11 或更高版本运行以下命令，建议先激活虚拟环境。

```bash
python -m pip install -r requirements.txt
python -m retouch_pipeline serve --host 127.0.0.1 --port 8765
```

打开 [桌面工作台](http://127.0.0.1:8765/studio) 或 [Pocket](http://127.0.0.1:8765/mobile/)。默认只在本机提供服务。AI 调色默认使用本地模式，外部模型和创意海报服务需要另行配置。[开发指南](docs/development.md) 介绍局域网连接、模型、数据流、批处理、API 与测试。

## 更新日志

- **2026-12-12 · 开发分支更新**　修图首页整合四个入口，手机与桌面新增照片排版、实况拼图、本机草稿和批量导出。[完整更新日志与验证范围](CHANGELOG.md)
- **2026-12-04 · [v1.0.0](https://github.com/LameGz/pictune/releases/tag/v1.0.0)**　安卓端提供 Z30 直传、连拍挑片、离线滤镜、机身曲线和四款 EXIF 相框。

遇到问题可[提交 Issue](https://github.com/LameGz/pictune/issues/new)。请写明使用的版本、设备、操作步骤和实际结果。传图问题请附相机型号及连接方式，实况问题请注明相册应用。

## 许可与致谢

PicTune 自研代码采用 [MIT 许可](LICENSE)。第三方配方、预设、图片、字体和模型各自保留原有授权。重新分发或商用前，请逐项核对来源说明。

- 机身目录、屏幕坐标与胶卷参数来自 [GearLab 1.1.7](https://github.com/vacate0506/GearLab/tree/7c73eb80d2f092665b7a84c3e5c9ad78092ffcfd)。默认构建不打包上游机身图和附加字体。[来源与校验](docs/photo-composer.md#来源与校验)
- [尼康云创配方](retouch_pipeline/assets/nikon_cloud_pack/NOTICE.md)仅供个人学习与离线自用。另见 [yunmin311 的理光 GR 配方](retouch_pipeline/assets/nikon_gr_pack/ATTRIBUTION.md)、[TrondW / GlassMeter 胶片色表（CC BY 4.0）](retouch_pipeline/assets/film_pack/ATTRIBUTION.md)和 [Z30 预设与协议署名](retouch_pipeline/assets/z30_tone_pack/ATTRIBUTION.md)。
- 首页演示与滤镜对比中的海边场景为 AI 生成的示例素材。界面来自 Pocket 内测版，画报与滤镜效果由 PicTune 实际导出。[内置样片署名](server/static/mobile/samples/NOTICE.md) · [模型与其他致谢](docs/development.md#模型与其他致谢)

友情链接 · [LINUX DO](https://linux.do)

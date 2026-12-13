# PicTune 开发指南

[返回项目首页](../README.md) · [安卓构建](../android_shell/README.md#本地构建) · [排版编辑器](photo-composer.md) · [更新日志](../CHANGELOG.md)

在仓库根目录执行下面的命令。建议使用 Python 3.11 或更高版本。只需要在浏览器查看新版修图和排版时，先试静态构建。

## 选择运行方式

| 目标 | 构建或启动命令 | 访问方式 |
| --- | --- | --- |
| 仅部署 Pocket | `python scripts/build_mobile_app.py` | 将 `dist_mobile/` 作为站点根目录 |
| 同时预览桌面与 Pocket | `python scripts/build_offline_web.py` | [本地启动静态站点](../README.md#本地预览)，桌面在 `/`，Pocket 在 `/mobile/` |
| 启用照片库、RAW 和后端 API | 安装依赖后运行 `python -m retouch_pipeline serve` | [桌面](http://127.0.0.1:8765/studio) · [Pocket](http://127.0.0.1:8765/mobile/) · [交互式架构图](http://127.0.0.1:8765/architecture) |
| 在安卓设备上验证相机直连 | 在 `android_shell/` 运行 `npm ci` 和 `npm run apk` | [工具链、签名与 APK 路径](../android_shell/README.md) |

两个静态构建脚本都支持 `--output` 指定单独的输出目录。默认构建包含拼图、水印和胶卷片边，机身图和额外字体可在应用内安装。需要预装时，先[生成并校验素材包](photo-composer.md#本地安装素材)，再给构建命令加 `--with-gear`。轻量版 Pocket 的 4 MB 限制针对静态文件，APK 还含有原生应用代码。

[主屏安装和 GitHub Pages](../android_shell/README.md#网页与主屏安装) · [更新滤镜资源](../android_shell/README.md#更新滤镜资源) · [安卓构建工作流](../.github/workflows/build-android-apk.yml)

## 启动本地服务

```bash
python -m pip install -r requirements.txt
python -m retouch_pipeline serve --host 127.0.0.1 --port 8765
```

Windows 也可在安装依赖后运行 `.\start_studio.ps1 -Port 8765`。默认仅监听本机。手机需要连接电脑照片库时，按[读卡器和电脑同步](../android_shell/README.md#读卡器和电脑同步)配置监听地址与 `PICTUNE_WEB_ORIGINS`。在安卓端打开「同步 → 连接家里电脑」，填入电脑的局域网地址并测试连接。

- 在「同步与设置」可导入电脑目录、从 Windows USB/MTP 设备同步照片，或为支持 FTP 的相机启动收件箱。后端也支持配置证书启用 FTPS。照片库按日期归档、去重，用 SSE 推送事件。
- 工作台用 `rawpy` 读取 NEF、CR2、CR3、ARW、DNG、RAF、ORF、RW2。部分 RAW 无法解码时会尝试内嵌 JPEG，可通过 `fallback_embedded_jpeg` 判断。完整显影使用 16 位解码和浮点计算，保留两档高光余量。
- 在「专业模式」可以使用 HSL、分区影调、色轮和 `.cube`。工作台可导出 16 位 TIFF。照片排版使用独立的 8 位画布，保存为 JPG。

### AI 与照片数据

[调色指令](../retouch_pipeline/ai_director.py)默认在本机解释。连接 OpenAI 兼容服务或本地 Ollama 后，按「接入 AI API」里的隐私模式选择发送内容。

| 模式 | 发送到所配置模型服务的数据 |
| --- | --- |
| 纯本地 | 不调用外部模型服务 |
| 仅发统计 | 调色指令、场景统计、直方图和调色参数，不传图片 |
| 允许发送预览 | 在上述内容之外附上重新编码、去除 EXIF 的 JPEG 预览，长边最多 768 像素 |

[创意海报](../retouch_pipeline/creative_posters.py)有独立的服务配置。可以只生成或复制提示词。使用在线生成时，所选照片和提示词会发往配置的图像服务。

如需在本机使用自适应 3D LUT，可选装 PyTorch 并下载 FiveK sRGB 权重。

```bash
python -m pip install torch
python scripts/download_ai_lut.py
```

权重保存在 `models/adaptive_3dlut/`，未随仓库分发。没有权重或 PyTorch 时，工作台仍可使用本地自动调色。

## 代码结构

```mermaid
flowchart LR
  Camera["Z30 / SD 卡"] --> Native["安卓原生插件"]
  Native --> Pocket["Pocket · 修图 / 同步 / 导出"]
  Album["本机照片"] --> Pocket
  Album --> Desktop["桌面网页版"]
  Pocket --> Offline["浏览器离线调色"]
  Desktop --> Offline
  Offline --> Composer["拼图 / 水印 / 机身 / 切图"]
  Desktop --> Host["FastAPI 工作台"]
  Pocket -.->|可选连接| Host
  Host --> Library["照片库与相机同步"]
  Host --> Engine["RAW 显影与调色"]
  Engine -->|PNG| Composer
  Engine --> TIFF["16 位 TIFF"]
  Composer --> Save["浏览器下载 / 安卓相册"]
```

| 要改的功能 | 代码入口 |
| --- | --- |
| Pocket 首页、相机相册与槽位 | [mobile.js](../server/static/mobile/mobile.js) · [sync_album.js](../server/static/mobile/sync_album.js) · [z30_writer.js](../server/static/mobile/z30_writer.js) |
| 安卓 USB、Wi-Fi、相册保存与实况封装 | [android_shell/native](../android_shell/native) |
| 照片排版与模板 | [editor.js](../server/static/composer/editor.js) 负责交互，[looks.js](../server/static/composer/looks.js) 定义精选版式，[render.js](../server/static/composer/render.js) 负责布局与绘制 |
| 滤镜、相框与机身配方 | [offline_engine.js](../server/static/offline_engine.js) · [exif_frame.js](../server/static/exif_frame.js) · [np3_browser.js](../server/static/np3_browser.js) · [z30_curve.js](../server/static/z30_curve.js) |
| 桌面后期 | [studio_engine.py](../retouch_pipeline/studio_engine.py) · [raw_io.py](../retouch_pipeline/raw_io.py) · [darkroom.py](../retouch_pipeline/darkroom.py) · [color_transfer.py](../retouch_pipeline/color_transfer.py) |
| 桌面归档与相机通信 | [library.py](../retouch_pipeline/library.py) · [camera_sync.py](../retouch_pipeline/camera_sync.py) · [nikon_ptpip.py](../retouch_pipeline/nikon_ptpip.py) |

## 命令行处理

[命令行](../retouch_pipeline/cli.py)用 S0–S6 流程处理 JPG、PNG、WebP 和 TIFF。处理 RAW 时先用工作台显影。没有测试照片也可以运行 `demo` 生成样例。

```bash
python -m retouch_pipeline demo -o runs/demo
python -m retouch_pipeline run "照片.tif" -o runs/out --theta-deg auto
python -m retouch_pipeline batch "输入目录" -o runs/batch
```

先检查输出目录的 `qa_report.json`。通过质检时输出 `final_16bit.tif`，需要复核时输出 `proof_review_16bit.tif`。批量模式为每个输入文件建立子目录。[流水线配置](../pipeline_spec.json) · [执行与质检](../retouch_pipeline/runner.py)

## API 速查

服务启动后打开 [交互式接口文档](http://127.0.0.1:8765/docs)，或用 [健康检查](http://127.0.0.1:8765/api/health) 确认服务可用。下表路径以 `/api/v2` 为前缀。

| 功能 | 方法与相对路径 |
| --- | --- |
| [相机同步](../server/sync_cloud.py) | `POST /sync/ptpip/connect` · `GET /sync/ptpip/photos` · `POST /sync/ptpip/import` · `GET /sync/usb/devices` · `POST /sync/usb/import` · `POST /sync/folder` · `GET /sync/events` |
| 照片库 | `GET /library/assets` · `POST /library/assets` · `GET /library/dates` · `POST /library/assets/{asset_id}/open` · `PATCH /library/assets/{asset_id}` · `DELETE /library/assets/{asset_id}` |
| 尼康配方 | `GET /nikon/recipes` · `POST /nikon/recipes/import` · `POST /session/{sid}/apply-np3/{recipe_id}` · `POST /session/{sid}/export-np3` |
| [调色与导出](../server/studio.py) | `POST /session` · `POST /session/{sid}/update` · `POST /session/{sid}/instruct` · `POST /session/{sid}/reference` · `POST /session/{sid}/export`，查询参数 `format` 可选 `jpg`、`png` 或 `tiff16` |
| 创意海报 | `GET /creative/styles` · `POST /creative/prompt` · `POST /creative/generate` |

[Z30 曲线接口](../server/z30.py)使用独立前缀。`GET /api/z30/presets` 读取内置预设。`POST /api/z30/fit-filter` 接受 `filter_id` 或 `curve` 文件，`POST /api/z30/fit-photo` 接受 `image` 文件。两个 POST 接口使用表单数据并返回曲线与 Base64 载荷。文件和槽位操作见 [机身曲线说明](../android_shell/README.md#usb-c-otg-写入-z30-机身曲线)。

## 验证改动

安装 `requirements.txt` 后，浏览器测试在 Windows 使用 Edge，其他系统用 `python -m playwright install chromium` 安装 Chromium。部分测试还会使用 Node.js 和 JDK 17。

```bash
python -m pytest -q tests/test_composer.py
python -m pytest -q
```

可选素材、模型权重或视频编码能力缺失时，相关测试可能跳过。历史测试结果及真机验证范围见[更新日志](../CHANGELOG.md#验证记录)。

## 模型与其他致谢

- [HuiZeng / Image-Adaptive-3DLUT](../retouch_pipeline/assets/Image-Adaptive-3DLUT-LICENSE.txt) 和 [OpenCV Zoo YuNet](../retouch_pipeline/YuNet-LICENSE.txt) 的许可随仓库保留。
- [Nikon LensData 解码表](../server/static/mobile/NikonLensData-MIT.txt) 用于识别镜头。[Z30 预设与协议](../retouch_pipeline/assets/z30_tone_pack/ATTRIBUTION.md) 保留了 1dlut-z30-filters、z-cloud-ai 与 nikonpc.com 社区的数据来源。
- 工程设计还参考了 LUMEN RAW、LightCraft、ssssota/nikon-flexible-color-picture-control、b-z/Nikon-Recipes-to-LR-Profiles 与 darktable。[项目许可与素材署名](../README.md#许可与致谢)

# PicTune Pocket · 尼康滤镜

**安卓 APK**　在 [APK 构建记录](https://github.com/LameGz/pictune/actions/workflows/build-android-apk.yml) 打开成功的运行，下载 Artifacts 下的 `PicTune-Pocket-Android`，解压后在手机上安装 `PicTune-Pocket-Android.apk`。首次安装时允许当前文件管理器安装应用。仓库维护者可用 **Run workflow** 构建当前分支。

**离线套色**　打开照片或试一张样片，从 65 套内置滤镜选一套。内含 32 套尼康云创、3 套理光 GR 配方和 30 卷 GlassMeter 33³ 胶片 LUT。长按看原图，拖动浓淡，保存原尺寸 JPG，或导出 Z30 的 `PICCON01.NP3`。云创库支持分类、收藏、搜索和导入。 [尼康云创](retouch_pipeline/assets/nikon_cloud_pack/NOTICE.md) · [理光 GR](retouch_pipeline/assets/nikon_gr_pack/ATTRIBUTION.md) · [GlassMeter 胶片](retouch_pipeline/assets/film_pack/ATTRIBUTION.md)

**Z30 无线传图**　开启相机 Wi-Fi，手机连上相机热点后，在 APK 的「同步」点「连接 Z30 相机」。点相机缩略图进入滤镜，或开启「边拍边传」，让新照片拍完自动打开。Windows 可在 `/mobile/#sync` 使用运行在本机的 PicTune 服务连接相机。支持 USB-C 读卡器和电脑 USB 同步。 [连接与配对步骤](android_shell/README.md#z30-wi-fi-直连)

**网页入口**　启动现有服务后访问 `/mobile/`。桌面专业版位于 `/studio`。独立静态包用 `python scripts/build_mobile_app.py` 生成到 `dist_mobile/`。安装、PWA、局域网和本地打包步骤见 [安卓使用指南](android_shell/README.md)。

## 桌面专业版 · 光影修图室

拖入照片就能看到第一次调整。选风格、拉滑块、说一句想怎么改，最后用原图尺寸保存。默认「✨ AI 一键变好看」使用 80% 强度，照片和参考图由本机处理，原件始终保留。

## 启动

在本目录打开 PowerShell，运行以下命令，然后打开 [本地工作台](http://127.0.0.1:8765)。按 Ctrl+C 结束服务。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start_studio.ps1
```

可在命令末尾加 `-Port 8877`。当前机器的 Python 3.13 环境已具备依赖。迁移到新环境时先执行 `python -m pip install -r requirements.txt`。也可直接运行 `python -m retouch_pipeline serve --host 127.0.0.1 --port 8765`。

相机 RAW 支持按需安装。Windows Python 3.13 可运行 `python -m pip install rawpy`。未安装时，手机照片与 TIFF 仍可使用。服务启动时会准备三张程序生成的样片。

## V3 光色与本机模型

八张风格卡分别为 AI 一键变好看、柯达 Portra 质感人像、日系清透空气人像、富士 Velvia 电影风光、柯达 Gold 复古胶片、CineStill 青橙电影感、富士 Provia 通透自然和大师同轴商业暗调。另附 Ektar 100，可从专业模式的导入入口选用。

配对 sRGB 分类器按整张照片预测三个有符号系数，融合三张 33³ 基表。在专业模式可查看本版实际使用的引擎。新机器要启用该模型，安装适配本机的 PyTorch，再执行以下命令。此机的两份权重已下载。

```powershell
python -m pip install torch
python scripts/download_ai_lut.py
```

权重保存在 Git 忽略的 `models/adaptive_3dlut/`，应用运行时不联网下载。缺少权重或 PyTorch 时自动使用本地 Auto，通过 P1/P50/P99、对数平均亮度与调色后的二次测光校准黑白场。分类器代码按 Apache-2.0 使用。FiveK 图像有研究使用条款，公开仓库只包含下载器；如需分发模型或用于商业产品，需单独落实权重授权。[HuiZeng 上游](https://github.com/HuiZeng/Image-Adaptive-3DLUT) · [代码许可](retouch_pipeline/assets/Image-Adaptive-3DLUT-LICENSE.txt) · [FiveK 数据说明](https://data.csail.mit.edu/graphics/fivek/)

六张 GlassMeter 显示域胶片表随仓分发，署名 TrondW，采用 CC BY 4.0。暗房自动测光参考 LUMEN RAW 和 LightCraft 的测量思路，四区蒙版和高光校准参考 darktable 的设计。局部影调、OKLCh 八色调节、双色轮与 OKLab 协方差迁色使用本地实现。[胶片来源和许可](retouch_pipeline/assets/film_luts/ATTRIBUTION.md) · [开源调研与实现依据](docs/open_source_wheels_research.md)

已显影 JPG/PNG 沿用原白点。真 RAW 或原始线性峰值超过 1.02 时启用场景显示变换，0.18 中灰保持不变。普通照片的防裁切只作用于调整后超过 0.96 且超过原峰值的像素。胶片、手动影调和参考图仍可按创作意图改变亮度。代理使用 RGB8 三线性查表，TIFF 使用原尺寸 float32 三线性插值，最后量化为 16 位。

## 第一次修照片

1. 拖入或粘贴照片，也可直接点山湖、人像或静物样片。照片打开后就能拖动中间的线比较前后效果。
2. 点一种风格。效果太浓就把「效果浓淡」向左拉，画面太暗就把「整体明暗」向右拉，想要日落的感觉就增加「冷暖氛围」。
3. 展开「🎨 参考图抄色」，拖入样片，用「抄色强度」控制迁移程度。清除、撤销和重做均保留历史版本，点「原图无修」可随时看原片。
4. 点击「天空更蓝」，或输入「天空更有层次，人脸自然红润一点」。每次修改都可撤销、重做。拖动同一滑块，松手算一步。
5. 点「100% 细节」，再点画面上的位置，并排查看原尺寸的同一块纹理。日常分享选「保存高清照片 (JPG)」，继续后期可选 16-bit RGB TIFF。两种格式均采用 sRGB。

相机 RAW 包括 NEF、CR2、CR3、ARW、DNG、RAF、ORF、RW2，具体机型和压缩格式取决于 LibRaw。直接显影会为高光预留约两档浮点空间，画面中的实际高光由素材决定。内嵌 JPEG 回退时，界面会说明高光余量受限，导出尺寸以可读预览为准。

## 专业模式与商业质检

右上角的专业模式包含 AI 查表、四区影调、去灰与清晰度、颗粒、八色调节、双色轮、显影、强制场景、同轴光场、天空/水面/植被分区、三频人像、肤色护栏和显示曲线。可上传标准红色通道最快变化的三维 `.cube`，在显示 sRGB 域调节强度。自动场景依赖本机图像信号，可在识别错误时手动切换；外景人像同时使用两类分区。

会话保留原文件和长边至多 1280px 的线性代理。风光和肤色的大尺度变化在较小分析网格上计算，再应用到当前分辨率；人像细节在当前分辨率以单位增益回注。商业模式先显示交互预览，浏览器随后请求该版本的完整 S0–S6 校样，过时结果自动丢弃。商业导出对原尺寸重新执行全部门禁，需要复核时返回具体指标。CLI 另提供待复核校样。

## 一句话修图与 API 设置

「接入 AI API」可填写兼容 Chat Completions 的 Base URL、模型名称和密钥。可使用 OpenAI、DeepSeek、通义、支持兼容接口的 Gemini / Claude 代理，或本机 Ollama（默认地址 `http://localhost:11434/v1`，模型名填写本机已加载的模型）。保存前可点「测试连通性」。

| 隐私档位 | 模型收到的内容 |
|---|---|
| 纯本地 | 本机规则解释指令，无网络请求 |
| 仅发统计 | 文字指令、当前配方、场景和直方图，不含图片、文件名和 EXIF |
| 768px 预览 | 上述信息加一张重新编码的预览。需使用支持图片输入的模型，可选一次修改后复看 |

密钥保存在页面和本机会话内存，只作为请求头发送至配置的模型服务。模型只返回受限的参数修改，数值越界由本机限幅。超时、错误格式或服务不兼容时，使用本地规则。测试连通性只发简短文字。浏览器刷新会清空页面状态，当前进程按最近使用顺序保留六个活动会话。

### 工作台接口（V3 沿用 /api/v2）

| 方法和路径 | 输入或返回 |
|---|---|
| POST `/api/v2/session` | multipart 字段 `image`，或表单字段 `demo_type=landscape/portrait/commercial`，二选一 |
| POST `/api/v2/session/{sid}/update` | JSON 局部配方，如 `{"preset_id":"film_warm","warmth":15}` |
| POST `/api/v2/session/{sid}/preview?revision=N` | 拖动中的临时预览，输入同上，松手后由 update 提交一步历史 |
| POST `/api/v2/session/{sid}/instruct` | `{"text":"天空更蓝一些"}`，返回说明、区域与实际驱动方式 |
| POST `/api/v2/session/{sid}/undo`、`redo` | 移动历史位置，返回当前配方与预览 |
| POST `/api/v2/session/{sid}/export?format=jpg` | 返回原尺寸文件；也接受 `tiff16`，商业待复核返回 HTTP 409 和报告 |
| POST、DELETE `/api/v2/session/{sid}/reference` | 上传表单字段 `file`、可选 `strength=0..100`，或清除参考图。后续用 update 修改 `reference_strength` |
| GET `/api/v2/presets`、`/api/v2/presets/{preset}/thumbnail.jpg` | 八张卡的名称和实际渲染缩略图 |
| POST `/api/v2/session/{sid}/lut` | 上传字段 `file`，LUT 随配方可撤销 |
| GET `/api/v2/session/{sid}/qa?revision=N` | 复核对应商业代理版本，返回带报告的预览；版本过期返回 null |
| GET `/api/v2/session/{sid}/detail?x=.5&y=.5`、`layer/{name}` | 原尺寸双图局部；当前场景的诊断图层 |
| POST `/api/v2/api-config/test`、`/api/v2/session/{sid}/api-config` | 测试或保存 `base_url, model, api_key, privacy, second_look`，响应不含密钥 |

旧风格 ID 继续可用。smart_natural 对应 ai_auto，cinematic_landscape 对应 velvia_landscape，fresh_portrait 对应 fresh_jp_portrait，editorial_portrait 对应 portra_portrait，film_warm 对应 gold_film。响应返回当前规范 ID。

创建和编辑结果包含 `session_id`、`recipe`、`revision`、`preview`、`render_ms` 和撤销/重做状态。创建结果另含原始预览 `original`、尺寸与来源状态。图像 URL 使用内联 JPEG。并发调用同一会话的修改会串行提交。

## 兼容商业流水线和命令行

```powershell
python -m retouch_pipeline demo -o runs/smoke_demo
python -m retouch_pipeline run "D:\素材\琥珀瓶.tif" -o runs/bottle --theta-deg auto
python -m retouch_pipeline run "D:\素材\琥珀瓶.tif" -o runs/manual --theta-deg 25 --feather-width-pct 65 --subject-mask "D:\素材\瓶身蒙版.png"
python -m retouch_pipeline batch "D:\素材\待处理" -o runs/batch
python -m retouch_pipeline run --help
pytest -v
```

批处理读取输入目录顶层的支持格式，每个文件单独建输出目录，保留原扩展名以区分同名图。运行退出码 0 表示放行，2 表示存在待复核校样，批次中有文件处理出错时为 3。对同一输出目录重跑会更新该目录的处理结果。需要保留多版时使用不同的 `-o` 目录。

| 参数 | 范围 | 默认值 |
|---|---|---|
| `--lowpass-radius-pct` | 短边的 0.3–2% | 0.8 |
| `--theta-deg` | auto 或 0–360°，0° 向右，90° 向下 | auto |
| `--feather-width-pct` | 投影跨度的 40–80% | 60 |
| `--dark-ev` / `--bright-ev` | −2.5 至 −0.5 / +0.25 至 +1.5 EV | −1.6 / +0.8 |
| `--sculpt-limit-ev` / `--subject-bias-limit-ev` | 0–0.25 / 0–0.03 EV | 0.18 / 0.03 |
| `--dehaze-strength` / `--midtone-compress-pct` | 0–0.25 / 0–20% | 0.12 / 10 |
| `--enable-cleanup` | 开关，允许主体外小面积微修补 | 关闭 |
| `--max-retries` | 0–3 次，首轮另计 | 3 |
| `--backend` | fast / ai | fast |

输入支持 8/16 位 RGB 或灰度 JPG、PNG、WebP、TIFF，以格式本身支持的位深为准。导入时校正 EXIF 方向；无配置文件时按 sRGB 解释，嵌入的其他 RGB ICC 通过本地 LittleCMS 的采样变换转入 sRGB。输出是 RGB，透明通道不参与处理。相机 RAW 请先显影为 RGB TIFF。外部主体蒙版用白色表示主体，黑色表示环境，方向校正后须与输入尺寸一致。

## 流水线与质检

S0 在 float32 线性光中用引导滤波拆分底图和只读有符号残差。S1 估计主体、保护区、相对深度、法线和主光方向。S2 校准低频底图。S3 只根据主轴投影生成曝光场。S4 在受保护的主体内部做零均值附近的低频塑形。S5 处理影调、预留裁切余量并加回纹理。S6 检查 13 条红线和规格中的 10 条附加约束。工作台顶部可打开原始架构图，`/api/spec` 提供阈值定义。

- `pass` 表示所有适用门禁通过，输出含 sRGB ICC 的三通道无损 `final_16bit.tif`。
- `retry` 出现在尝试日志，表示按失败项从 S3、S4 或 S5 重算下游，再执行整套 QA。
- `review` 表示须人工核对。保留 `proof_review_16bit.tif` 校样和可视化结果。自动方向置信度低时可改选主光角度，主体识别有偏差时可提供外部蒙版再处理。
- R01、R03、R07、R08 是语义异常初筛。单图的反射、地面、深度和法线均为估计结果。数值通过表示没有检出相应疑点。结构 SSIM 按局部归一化后亮度的结构分量评估，取有效主体、环境及轮廓区域中最低值。
- `contrast_gain` 比较相同有效区域的 P90/P10 光比变化，单位 EV。`global_cross_error` 检查解析全局场横向一致性，`transverse_spread` 检查实际合成曝光场。`new_clip_fraction` 与覆盖率字段按 **百分数** 记录，例如 0.05 表示 0.05%。
- `qa_report.json` 包含配置、方向置信度、实测值、阈值、区域、回调阶段、后端说明和历次尝试。`cleanup_mask_xy` 用原尺寸像素坐标记录实际修补点。`axis_profile.json` 存放归一化位置及主轴、横轴 EV 样本。两张预览和三张诊断图均为 PNG。

## 后端与接口

`fast` 用中心先验、LAB 显著性和缩略图 GrabCut 完成商业主体分割。`ai` 是本地模型扩展接口。Python 调用 `run_pipeline(..., ai_provider=provider)` 时，提供器接收缩略图 float32 sRGB 数组，返回同宽高的 0–1 主体软蒙版。缺少提供器或提供器报错时切换为 fast，并写入原因。CLI 和旧接口可直接传入外部主体蒙版。

工作台使用 OpenCV 自带接口做人脸定位。支持级联的版本使用包内的 OpenCV Haar XML（授权在文件头）；本机 OpenCV 5 使用随项目提供的 OpenCV Zoo YuNet 2023mar，授权见 `retouch_pipeline/YuNet-LICENSE.txt`。另有肤色区域检测和几何保护区，无需下载其他权重。

| 请求 | 用法 |
|---|---|
| GET `/`、`/architecture` | 工作台、架构图 |
| GET `/api/health`、`/api/spec` | 本机运行环境、流水线契约 |
| POST `/api/demo` | JSON 配置对象，例如 `{"theta_deg":"auto"}` |
| POST `/api/retouch` | multipart 字段 `image`、可选 `subject_mask`、JSON 字符串 `params` |
| GET `/api/jobs/{job_id}/files/{filename}` | 获取响应中列出的产物 |

Web 运行数据保存在项目的 `runs/<job_id>/` 下。任务串行计算以限制峰值内存，原始上传与内部文件只保存在本地任务目录。接口响应包含 `job_id`、产物 URL 映射 `files` 与完整 `qa_report`。

## 实拍验收

运行 `python -m pytest -q` 验证商业门禁、工作台 API、真实照片上的风格差异、肤色和位深。测试夹具的 Grace Hopper 肖像为 James S. Davis 拍摄的美国海军官方照片，此处从 Matplotlib 样片缩小重编码。[海军影像馆](https://www.history.navy.mil/content/history/nhhc/our-collections/photography/numerical-list-of-images/nhhc-series/nh-series/NH-96000/NH-96919-KN.html) · [Matplotlib 样片](https://github.com/matplotlib/matplotlib/blob/main/lib/matplotlib/mpl-data/sample_data/grace_hopper.jpg)

本机对照图和逐轮耗时位于 `runs/v3_visual_proof/`。复现时提供 CURL 的 `adobe5k_dpe/curl_example_test_input` 目录（相邻目录应有同名输出样片），可另传一张本机 NEF。照片、参考图和派生成片保存在本地。[CURL 样片](https://github.com/sjmoran/CURL/tree/master/adobe5k_dpe)

```powershell
python scripts/v3_visual_proof.py "路径/curl_example_test_input" --raw "路径/相机底片.NEF"
```

脚本生成 AI 前后对比、胶片四宫格、参考图三联图，并在提供 RAW 时生成额外对比、实测代理处理与完整 TIFF 导出耗时。对照图旁的 `measurements.json` 记录素材、分辨率、各风格相对原图的像素变化、全黑或全白新增比例及实际位深。

## Z30、尼康云创与安卓离线工作台

- **照片库**支持按拍摄日或收藏筛选，标记 RAW + JPG 配对。点照片进入修图台，修改会保存到照片库。联机时可通过 Wi-Fi PTP/IP、USB 或电脑上的 DCIM 目录导入 Z30 原片。无线导入接口用 `POST /api/v2/sync/ptpip/import` 提交相机照片句柄，例如 `{"handles":[16,24]}`。接口按文件字节去重，新增照片随同步事件刷新。FTP 收件箱供具备 FTP 发送功能的相机使用。
- **修图台**在手机和桌面共用。同源或配置的主机可用时，保留 RAW 显影、HuiZeng AI、VLM、专业抽屉、海报和 TIFF。独立运行时，用浏览器支持的照片格式、本地风格、六张 GlassMeter 色表、尼康配方、OKLab 参考图抄色和中文指令修图。支持原尺寸 JPG、撤销、重做和细节查看。照片原件、最近编辑和导入配方保存在当前浏览器的 IndexedDB。
- **尼康云创**可导入 NP3（0300 / 0310）、NCP 或 ZIP，预览曲线并套用。下载原件保留原始字节。导出 Z30 机内版会生成 `PICCON01.NP3`，拷入 SD 卡 `NIKON/CUSTOMPC`，在 Z30 的「管理优化校准 → 载入/保存」中载入。灵活颜色、参考图和胶片 LUT 转换为经典优化校准时会近似拟合。
- **同步与设置**显示当前运行模式，也可填写电脑主机并测试连接。浏览器安装 PWA 前需用 HTTPS 或 localhost 完成首次缓存。用安卓壳可在第一次打开时就断网编辑。

在根目录运行 `python scripts/build_offline_web.py` 即可生成 `dist_offline/`。可用 `python -m http.server 8890 --directory dist_offline` 在本机验证，或将目录内容部署到 HTTPS 静态站。手机安装、三条命令打 APK、Tailscale 与跨源配置见 [安卓使用指南](android_shell/README.md)。

浏览器验收使用 Python Playwright 和无头 Edge（Windows）。其他平台运行 `python -m playwright install chromium`。执行 `python -m pytest -q` 会同时验证后端、静态子路径部署和断网后的实际导出。

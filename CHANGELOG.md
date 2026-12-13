# PicTune 更新日志

[返回首页](README.md) · [Android 使用说明](android_shell/README.md) · [下载已发布版本](https://github.com/LameGz/pictune/releases)

## 开发中 · 2026-12-12

### 修图首页与拼图

- **修图**成为 Pocket 的首页和底部第一个入口。选择照片、拼图、排版和云创库都在首页，选完照片后显示同一组工具。左上角可以返回首页，本次会话可点「继续修图」恢复当前调整。
- **拼图**直接打开模板和多选照片入口，内置样片可以先预览构图。一次导入 16 张照片，默认生成一张 4×4 网格图。单张切图保留九宫格、三联横切与四宫格。
- **桌面版**把「拼图」「排版」放到照片库与修图台的选图操作旁。调好色的照片可以直接用于拼图或排版。
- **六套精选版式**包括漫游画报、纸上来信、宽银幕、落日拱廊、银盐印样和留白展签。可替换或隐藏标题。基础拼图最后一排会自动铺满，机身和水印各提供四款预设。

[看修图首页](docs/images/pocket-workflow.jpg) · [看六张成片](README.md#六套精选拼图) · [拼图操作](docs/photo-composer.md#多图网格与单张切图)

### 照片排版

手机与桌面共用同一个照片排版编辑器。调色结果通过原图或 PNG 传入，省去一次中间 JPG 压缩。也可在排版区直接添加图片。

- **机身展示**支持 81 款数码机身和 14 款胶片机身。可搜索型号、收藏常用机身，调整竖图方向、屏幕取景和背景。
- **水印与日期**支持居中、左右分栏、25 种胶卷片边和 4 种画幅。可修改或还原 EXIF 显示值，添加签名和石英日期。
- **拼图与切图**提供 16 套多图模板和 3 套单图切片模板。可调整单格取景和照片顺序，按序导出独立图片。
- **实况拼图**支持内嵌 MP4 的动态照片，也可同时导入同名照片和视频。可预览并保留最长 3 秒的动态画面，按需保留首张实况原声。
- **草稿与批量导出**支持在本机保留草稿，共用或逐张调整样式。机身和水印可一次导出全部照片，中断后已保存的文件会保留。

### 离线使用与兼容性

- 默认 Pocket 静态包仍小于 4 MB。机身图和附加字体约 30 MB，按需下载、导入 `.ptgear` 或在构建时预装。安装前会核对素材包的 SHA-256。
- Android 实况导出会根据编码器能力调整视频尺寸，静态封面保持所选宽度。修复部分 AAC 音轨因首帧时间戳为负而丢失的问题，缺少可解码画面时会提示。
- 修复 Windows 中文路径下 OpenCV 可能无法读取人脸检测模型的问题。排版输出为 8 位 JPG，桌面工作台保留 16 位 TIFF 导出。

[排版截图与上手步骤](README.md#照片排版) · [素材安装及兼容性](docs/photo-composer.md) · [功能提交 5a01ac0](https://github.com/LameGz/pictune/commit/5a01ac004d8eb6232ac26f72c21963f6a433f390)

### 验证记录

2026-12-12 在 Windows 本地安装可选素材和 AI 权重后运行全量测试，**222 项通过**。其中 20 项针对[照片排版](tests/test_composer.py)，覆盖断网重开、素材校验、EXIF、TIFF、草稿、版式预览、实况回读和中断导出等场景。另验证了首页直接进入拼图与排版、返回首页后继续修图，以及 16 张照片在单张输出中的位置和顺序。

此前在 Android 14 模拟器验证了机身图保存、六款精选拼图，并从动态 JPG 中拆出 H.264 视频和 AAC 音轨进行解码。不同真机的编解码能力和系统相册兼容性仍待验证。

## v1.0.0 · 2026-12-04

[版本源码](https://github.com/LameGz/pictune/tree/v1.0.0) · [APK 构建与版本发布](https://github.com/LameGz/pictune/commit/78d82ba3b78f0ac2ef4655938f7c5245ecc2b526)

### 12 月 3 日 · 离线调色与选片

- [离线滤镜](https://github.com/LameGz/pictune/commit/75560daf7c25d0e120f9d2ac6d9c971e36c9da41)扩充到 65 套，包括 32 套尼康云创配方、3 套理光 GR 配方和 30 套胶片色表。
- [USB-C 直传和挑片](https://github.com/LameGz/pictune/commit/f61af33c0717d6a74c05a830fcc488a07848f26d)支持原片导入、连拍优选和快门次数查看。[滤镜页](https://github.com/LameGz/pictune/commit/e6930e59c74fdc095138a439d7ddf07ca512f336)可预览经典白框、光影、拍立得和 35mm 胶片相框。
- [Z30 机身预设](https://github.com/LameGz/pictune/commit/94ca5e5dc2010de5787c74554f314c719b11f3d8)新增 121 套曲线、参考图影调提取、NEF 内嵌预览和 C1–C9 槽位管理。PicTune 的机身写入仍需真机核验。

### 12 月 2 日 · Pocket 与相机同步

- 新增 [Pocket 安卓应用](https://github.com/LameGz/pictune/commit/c38a2eaf714ec345f8cedcf49660f0018982882f)和[离线网页、持久照片库及尼康配方导入导出](https://github.com/LameGz/pictune/commit/6a4fa846584d2832ff1e077ea1d50ef8e7cc1cb6)。
- [Z30 Wi-Fi 直连](https://github.com/LameGz/pictune/commit/c1dd145a05266b467e094044b8026c20ffc9bbaf)支持手机浏览相机照片，拍摄后直接传入滤镜页。

### 11 月 30 日 · 桌面工作台

- 上线[本地修图工作台](https://github.com/LameGz/pictune/commit/9781a49d0d38f86c1fab9ecc114739d115aec861)，支持单张处理和批量后期。
- [调色工具](https://github.com/LameGz/pictune/commit/856d17434ae2bd4371e672171a12ba6400a779f4)加入自适应 3D LUT、暗房调整、参考图配色和创意海报。

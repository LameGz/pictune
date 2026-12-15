# PicTune Pocket

一间装进口袋的离线暗房，从尼康 Z30 或手机相册选片，调色、加框、拼成画报，直接保存高清照片。

![在 390 × 844 的手机视口中，从打开照片到选择滤镜、套用画廊留白相框](docs/images/pocket-ui-showcase.jpg)

[快速开始](#快速开始) · [相框目录](#相框目录) · [相机连接](android_shell/README.md) · [拼图与排版](docs/photo-composer.md) · [更新日志](CHANGELOG.md)

## 从选片到成片

- **95 款离线相框**。按照片参数推荐，也可以搜名字、收藏常用样式，或从最近用过的 5 款里选。换照片会清空上一张的自动和手填参数。
- **65 套离线滤镜**。32 款尼康云创、3 款理光 GR 和 30 款胶片。长按看原图，拖动分屏线比较明暗和色彩。
- **拼图与排版**。把旅行照片排成画报、电影三联或九宫格，也可为单张照片加胶卷片边、水印与签名。
- **USB-C 与 Wi-Fi 同步**。安卓端连接 Z30 后可按日期浏览、挑片、保存 JPG 与 NEF。打开 NEF 时，手机编辑的是内嵌 JPEG。完整 RAW 显影请用[桌面工作台](docs/development.md)。

![从相机同步到云创库、调色、相框和 Z30 槽位选择](docs/images/pocket-workflow.jpg)

**存高清图**会保留手机上的调色和相框。**存进 Z30** 可把影调曲线写入 C1–C9，也可选用单独提供的 121 套机身影调预设。机身曲线只传递明暗关系，完整色彩和相框留在手机端。写入仍待真机核验，Wi-Fi 直写属于实验功能，请先阅读[槽位备份与恢复](android_shell/README.md#usb-c-otg-写入-z30-机身曲线)。

## 相框目录

![八类相框实绘示例，按表格顺序排列](docs/images/exif-frames-showcase.jpg)

上图使用同一张街景样片。相机参数为手填演示值，签名为 PicTune。

| 分类 | 款数 | 可以先试 |
| --- | ---: | --- |
| 留白白框 | 12 | 经典白框、画廊留白、极简细线 |
| 参数水印 | 10 | 参数横条、相机参数水印、签名+参数 |
| 光影模糊 | 7 | 光影、印象毛玻璃、背景模糊-经典 |
| 胶片复古 | 13 | 拍立得、胶片、VHS录像带 |
| 票根邮票 | 9 | 复古登机牌、牛皮纸邮票 |
| 杂志拼贴 | 14 | 杂志封面、撕纸相册、漫画分镜 |
| 艺术质感 | 22 | 蓝晒法、水彩晕染、液态玻璃 |
| 署名头像 | 8 | 头像纪念、摄影署名水印、签名纪念 |

选中相框后，点预览下方的 **参数**。可调项目随样式变化，只有照片带有 EXIF 等效焦距标签 `0xA405` 和有效原焦距时才显示 **35mm 等效焦距**。拍摄参数可手动修正，换图后重新读取。题词、边距等个性设置按样式保存在本机。

## 快速开始

### Android

从 [Releases](https://github.com/LameGz/pictune/releases) 获取已发布的 APK。仓库截图展示当前源码，已发布版本的功能可能不同。要体验当前改动，按[安卓构建指南](android_shell/README.md#本地构建)准备 JDK 17、Android SDK 和 Node，在项目根目录运行以下命令。

```sh
cd android_shell
npm ci
npm run apk
```

调试包位于 `android_shell/android/app/build/outputs/apk/debug/app-debug.apk`。首次打开可直接点首页的风光、人像或街景样片。

### 本地网页

用 Python 3.11 或更高版本在仓库根目录运行以下命令。

```sh
python scripts/build_mobile_app.py
python -m http.server 8890 --bind 127.0.0.1 --directory dist_mobile
```

打开 [Pocket](http://127.0.0.1:8890/)。使用支持 Service Worker 和 `DecompressionStream` 的新版浏览器。需要桌面版时，运行 `python scripts/build_offline_web.py`，把上面的服务目录换为 `dist_offline`，手机版入口在 `/mobile/`。

### 静态部署

将 `dist_mobile/` 的内容原样上传到 HTTPS 站点，保留目录结构和二进制资源。首次联网打开并等待离线缓存完成，再断网重开。相框引擎随离线资源缓存，首次进入「相框」时才解压执行。相机 USB 直连和机身写入需要安卓端。

## 拼图与排版

![漫游画报、拱门拼贴、电影三联和胶卷片边](docs/images/composer-gallery.jpg)

在首页点 **拼图**，选一张主图和两张细节照，试用「漫游画报」。拖动画面调整取景，在版式标题里填入地点，再点 **导出作品**。单张图片可从 **排版** 进入，选择水印、片边或机身样式。

## 隐私与离线使用

选片、滤镜、加框和拼图在本机处理，日常修图无需上传照片。收藏、偏好和草稿保存在当前设备。同步电脑或相机、下载可选素材及检查更新会访问相应设备或网络服务。默认静态包包含机身目录，机身图片和附加字体需另行下载或离线导入。

## 致谢与许可

- PicTune 自研代码采用 [MIT 许可](LICENSE)。第三方代码、素材与配方各自保留原有权利。
- 4 款原生相框沿用 PicTune 的 ExifFrame。另 91 款改编自「清框影」Photoshop 插件的画布引擎、预设、StyleCaps 和 FocalEq。[打包脚本](scripts/pack_qf.py)移除了拼图与插件宿主依赖。参考目录未附明确的再分发许可，公开分发相关资源前需确认授权。
- 界面设计参考 [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill)。[内置样片与摄影者](server/static/mobile/samples/NOTICE.md) · [六款滤镜效果对照](docs/images/pocket-filters.jpg)
- [尼康云创配方](retouch_pipeline/assets/nikon_cloud_pack/NOTICE.md)仅供个人学习与离线自用。另见 [yunmin311 的理光 GR 配方](retouch_pipeline/assets/nikon_gr_pack/ATTRIBUTION.md)、[TrondW / GlassMeter 色表与 CC BY 4.0 许可](retouch_pipeline/assets/film_pack/ATTRIBUTION.md)、[Z30 预设与协议署名](retouch_pipeline/assets/z30_tone_pack/ATTRIBUTION.md)和 [NikonLensData 许可](server/static/mobile/NikonLensData-MIT.txt)。
- 机身目录、坐标与胶卷参数来自 GearLab 1.1.7。详见[素材来源与许可范围](docs/photo-composer.md#来源与校验)和[其他模型致谢](docs/development.md#模型与其他致谢)。

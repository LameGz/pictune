# PicTune Pocket 安卓安装与 Z30 同步

[下载 APK](#下载-apk) · [照片排版与实况导出](#照片排版与实况导出) · [本地构建](#本地构建) · [更新日志](../CHANGELOG.md)

## 下载 APK

- 安装 **[v1.0.0 APK](https://github.com/LameGz/pictune/releases/download/v1.0.0/PicTune-Pocket-Android.apk)** 后可使用相机直传、离线调色和四款 EXIF 相框。[查看正式版本](https://github.com/LameGz/pictune/releases)
- **新版「修图」首页、拼图和排版**已开放免费内测。下载[内测分支源码](https://github.com/LameGz/pictune/archive/refs/heads/feat/photo-composer.zip)后，可[用浏览器预览](../README.md#本地预览)或[本地构建 APK](#本地构建)。下文的操作路径以新版为准。

维护者可以手动运行 [GitHub Actions 构建工作流](https://github.com/LameGz/pictune/actions/workflows/build-android-apk.yml)，相关代码推送到 `main` 时也会触发构建。使用构建产物时，请先核对分支与提交，选择成功的运行，下载 **PicTune-Pocket-Android** Artifact，解压后打开 **PicTune-Pocket-Android.apk**。

如果系统提示需要安装权限，请按提示为打开 APK 的应用授权。云端调试签名可能随构建改变。如遇签名冲突，请先备份本机导入的配方和需要保留的作品，再决定是否卸载旧版。

## 离线套色与导出

- 内测版底部有「修图」「同步」「导出」。打开「修图」可以选择照片、直接拼图、排版或浏览云创库。选照片后，点「修图首页」可以暂时离开编辑区，再点「继续修图」恢复本次调整。
- 在「修图 → 选照片」打开照片后，滤镜栏提供 65 套内置滤镜和独立的「Z30 机身 (121)」分类，可搜索并在自己的照片上预览。打开 NEF 时，编辑器使用最大的有效嵌入 JPEG。 [Z30 预设 MIT 许可和上游署名](../retouch_pipeline/assets/z30_tone_pack/ATTRIBUTION.md)
- 「云创库」支持搜索、分类和收藏。NP3、NCP、cube、Store / Deflate ZIP 可在断网时导入，保存在该应用的 IndexedDB。 [尼康云创署名](../retouch_pipeline/assets/nikon_cloud_pack/NOTICE.md) · [理光 GR 署名](../retouch_pipeline/assets/nikon_gr_pack/ATTRIBUTION.md) · [GlassMeter 署名及许可](../retouch_pipeline/assets/film_pack/ATTRIBUTION.md)
- Android 10 及以上将导出的 JPEG 写入 `Pictures/PicTune/`，机内配方写入 `Download/PicTune/`。较早版本会弹出系统文件选择器。网页端由浏览器下载。单张修图按打开的图像尺寸处理，最终输出（含边框）超过 3600 万像素时会缩小。排版编辑器可单独选择输出宽度。
- 「导出」中的「保存原图 JPG」保存未经滤镜处理的图像。已有 JPEG 原字节保存，NEF 保存其 JPEG 预览。修图页的「存高清图」会应用当前滤镜。
- 打开照片后，在「相框」选择经典白框、光影、拍立得或胶片，实时预览后用「存高清图」保存。各款均可显示日期和滤镜名，拍立得支持题词，胶片可加橙色日期。「导出 → 快门数 / EXIF 信息」显示有记录的总拍摄次数和机械快门次数。 [Nikon LensData 解码表 MIT 许可](../server/static/mobile/NikonLensData-MIT.txt)
- 将 `PICCON01.NP3` 放入 SD 卡 `NIKON/CUSTOMPC/`，在 Z30 的「管理优化校准 → 载入/保存」中载入。这个路径只保留基础参数，Z30 会丢弃曲线。

## 照片排版与实况导出

在「修图」首页直接点「拼图」或「排版」。如果已经调过颜色，点照片上方的同名按钮会带入当前成片。

1. 点 **「水印 → 胶卷片边」** 试用胶卷和日期。要展示机身，先在「偏好 → 机身与字体」下载约 30 MB 的素材，或点「导入 .ptgear」选择本地文件。
2. 点 **「＋ 添加」** 选多张照片，在「拼图」查看带自己照片的缩略图。选「纸上来信」「落日拱廊」等模板，可改标题和照片顺序。要把一张图分成多张，先选中它，再向下滑到「社交切图」选择模板。
3. 点 **「导出作品」**，选择宽度和画质，再点「保存 JPG」。Android 10 及以上默认写入 `Pictures/PicTune/`。切图会依次写入多个文件。

**把 16 张照片合成一张**时，进入「拼图」并一次选择 16 张照片。默认会生成 4×4 的多图网格。也可在「基础拼图」中手动选择「多图网格」。

**保留动态画面**时，在排版区直接添加 Motion Photo，或一次选中同名的照片和视频，例如 `IMG_001.jpg` 和 `IMG_001.mov`。缩略图出现 LIVE 标记后，切到「拼图」并点「预览实况」。在「导出作品」勾选「保留实况照片」，需要声音时再勾选「保留首张实况原声」。输出文件名以 `MVIMG_` 开头。

部分相册只显示静态封面。实况视频最长 3 秒，Android 原生封装支持 AAC 原声。如果设备无法编码 H.264，可取消勾选「保留实况照片」再保存。

要在下次打开时**继续编辑**，在「偏好」开启「在此设备保留照片与排版」。关闭该选项会清除已保存的草稿。

[查看排版示例](../README.md#照片排版) · [完整操作说明](../docs/photo-composer.md)

## USB-C OTG 浏览和保存原片

1. 唤醒 Z30，通过 USB-C 数据线连接支持 OTG 的手机。在「同步 → USB-C 直连拉图（Z30）」点「连接 USB-C 相机」并授权。
2. 按拍摄日期浏览。点击卡片后，下载进度显示在同步页。JPG 使用原图，NEF 打开内嵌 JPEG。相机支持 Nikon 大预览时优先使用，否则尝试标准缩略图或原片。
3. 卡片会合并同天同名的 JPG 和 NEF。选择导入偏好后勾选卡片，也可一键全选推荐。点「保存所选原片」可单独保留 JPG、NEF 或两者。Android 10 及以上保存到 `Pictures/PicTune/`，NEF 能否在相册里预览取决于系统。旧版 Android 使用系统文件保存对话框。
4. USB 原片以固定大小缓冲写入应用缓存，确认完整字节数及 PTP 成功响应后才交给编辑器或系统相册。编辑或保存结束后清理临时文件。失败后可重试整张原片。

Wi-Fi 和读卡器也支持同一套挑片功能。清晰度由已读取的缩略图计算，连拍按相邻照片的拍摄间隔和画面相似度分组。系统只保存本地星标与导入偏好。真机 OTG 传输速度、红米及小米机型的 USB 兼容性仍需现场核验。

## USB-C OTG 写入 Z30 机身曲线

1. 唤醒 Z30，用 USB-C 数据线直连支持 OTG 的 Android 手机。打开照片，在「滤镜」选好效果后点「存进 Z30」。机身预设直接采用原生曲线，其他滤镜自动转换影调，也可先用「参考图提取影调」。
2. 选槽位后点「USB-C 写入 Z30」，按系统提示授权。读取前推荐 C9，读取后优先推荐编号最大的空槽。占用槽位需要在面板内确认，应用把原载荷备份到 `files/z30_backups/`，写入后逐字节校验读回结果。
3. 「高级选项」可调整名称、锐化、清晰度与饱和度，导出 `.z30`、`.bin` 或 `.NP3`，也可恢复完整曲线备份。「导出 → 管理 Z30 槽位」可直接打开高级选项。

Z30 C 1.20 的 USB 写入由上游在真机验证。PicTune 的 USB-C OTG 和 Wi-Fi 写入目前仍需现场真机核验。Windows 相机同步继续使用原有 MTP 路径。

## Z30 Wi-Fi 直连

1. 在 Z30 里打开「连接至智能设备 → Wi-Fi 连接 → 建立 Wi-Fi 连接」。按相机屏幕显示的 SSID 和密码，在安卓系统 Wi-Fi 设置里加入热点。若手机提示热点无互联网，可选择保持连接。 [尼康 Z30 智能设备说明](https://onlinemanual.nikonimglib.com/z30/en/10-03.html)
2. 在 PicTune Pocket 打开「同步」，点「连接 Z30 相机」。默认相机地址为 `192.168.1.1:15740`，不同网段或接路由器时可在「相机 IP 与端口」输入实际地址。
3. 选拍摄日期后点缩略图打开滤镜台。默认优先取 FullHD JPEG 预览，依相机固件支持情况退回大缩略图或 JPG 原图。选择「NEF 内嵌 JPEG」会拉取 RAW 再提取其嵌入预览。想编辑完整 JPG 时，可切到「JPG 原图」。
4. 打开「边拍边传」，收到相机的新照片事件时会自动进入修图页。完成后点「断开」。相机无线模式或固件如果限制相机事件，可用「刷新照片」手动更新。

Windows 电脑可连相机热点或与相机接入同一 Wi-Fi，再运行 PicTune 服务并在浏览器访问 `http://127.0.0.1:8891/mobile/#sync`。相机若使用「连接至电脑」模式，首次配对请按尼康手册操作，电脑的 PicTune 服务需要能访问相机的 PTP/IP 端口。 [尼康 Z30 电脑连接说明](https://onlinemanual.nikonimglib.com/z30/en/10-02.html)

Wi-Fi 已连接时，可在「存进 Z30 → 高级选项」启用「尝试 Wi-Fi 直写（实验性）」。覆盖确认、备份及读回一致性要求与 USB 相同。相机无线模式可能限制槽位指令，完整曲线优先使用 USB-C OTG。

## 读卡器和电脑同步

安卓连接 USB-C 读卡器，在「同步」选择系统文件选择器中的 SD 卡 DCIM 目录，点照片即可调色。网页可多选照片。读卡器和本机选图均接受 JPEG 和 NEF。

电脑接上 Z30 并启动现有 PicTune 服务。示例端口 8891。APK 使用的前端源是 `https://localhost`。对于 HTTPS 静态站，把其源也加入 `PICTUNE_WEB_ORIGINS`（用逗号分隔）。

```powershell
$env:PICTUNE_WEB_ORIGINS = "https://localhost"
python -m retouch_pipeline serve --host 0.0.0.0 --port 8891
```

在手机「同步」展开「连接家里电脑」，填入电脑地址，例如 `http://192.168.1.20:8891`，点「测试连接」。可扫描 USB Z30、发起增量同步、按拍摄日期浏览电脑相册，并把导入的配方同步到电脑。电脑端收到的 cube 原件在照片库的 `cubes/` 下。HTTPS 网页连接电脑时可使用 Tailscale Serve 的 HTTPS 地址。离线启动不探测电脑。

## 本地构建

仅生成原生工程需要 Python 3、Node 20 和 npm。实际编译需要 JDK 17 与 Android SDK Platform 34 / Build Tools 34.0.0。请配置 JAVA_HOME 和 ANDROID_HOME。

```sh
cd android_shell
npm ci
npm run apk
```

原生工程在 `android_shell/android/`，调试 APK 在 `android_shell/android/app/build/outputs/apk/debug/app-debug.apk`。首次 Gradle 编译需要联网取得依赖。

### 预装机身与字体

默认构建保留轻量包。要在没有网络的手机上直接使用全部机身和字体，从仓库根目录运行以下命令。

```sh
python scripts/gear_pack.py
cd android_shell
npm ci
npm run apk:gear
```

第一步会下载固定版本的 GearLab 并校验素材。如果已有对应版本的本地仓库，可改用 `python scripts/gear_pack.py --source ../GearLab`。生成的 `.ptgear` 文件位于 `data/`，也能单独导入轻量版。参见[素材与分发说明](../docs/photo-composer.md#来源与校验)。

### 更新滤镜资源

在仓库根目录运行 `node scripts/bake_mobile_previews.mjs`。可用 `python scripts/sync_film_pack.py --check` 对照上游 30 份原始色表验证误差，或加 `--source-dir` 使用本地保存的原始文件。胶片色表在仓库里以 `.lut3d.gz` 保存，静态包和 APK 中以 `.lut3d.bin` 保存相同的 gzip 字节，供离线引擎直接解压。

## 网页与主屏安装

在仓库根目录运行 `python scripts/build_mobile_app.py`，将 `dist_mobile/` 的内容部署到 HTTPS，或用 `python -m http.server 8890 --directory dist_mobile` 在本机测试。首次完整打开后，服务工作线程缓存所有配方、色表和页面。用浏览器菜单安装到主屏。清除站点数据会删除本机导入的配方和收藏。

如需 GitHub Pages，将仓库 Pages 来源设为 GitHub Actions，再手动运行 **Deploy PicTune Pocket Pages**。将仓库变量 `PICTUNE_DEPLOY_PAGES` 设为 `true` 可启用相关改动推送后的自动部署。

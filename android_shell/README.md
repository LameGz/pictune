# PicTune Pocket 安卓安装与 Z30 同步

## 下载 APK

在 [GitHub Actions 构建记录](https://github.com/LameGz/pictune/actions/workflows/build-android-apk.yml) 选择成功的运行，下载 **PicTune-Pocket-Android** Artifact，解压后打开 **PicTune-Pocket-Android.apk**。安卓提示时，为当前文件管理器开启「安装未知应用」。维护者可手动运行工作流，相关代码推送到 main 时也会自动构建。云端调试签名可能随构建改变，如遇签名冲突，请先备份本机导入的配方再决定是否卸载旧版。

## 离线套色与导出

- 「滤镜」可从相册选图，或用风光、人像、街景样片试玩。内置 32 套尼康云创 NP3 和 6 套 GlassMeter 33³ LUT。长按预览可看原图，也可打开分屏并拖动分界线。浓淡默认 100%，明暗、冷暖在「微调」内。
- 「云创库」支持搜索、分类和收藏。NP3、NCP、cube、Store / Deflate ZIP 可在断网时导入，保存在该应用的 IndexedDB。配方署名见 [来源清单](../retouch_pipeline/assets/nikon_cloud_pack/NOTICE.md)。
- Android 10 及以上将原尺寸 JPEG 写入 `Pictures/PicTune/`，机内配方写入 `Download/PicTune/`。较早版本会弹出系统文件选择器。网页端由浏览器下载。原尺寸指打开的图像尺寸，包括来自电脑的 NEF 高清预览尺寸。
- 将 `PICCON01.NP3` 放入 SD 卡 `NIKON/CUSTOMPC/`，在 Z30 的「管理优化校准 → 载入/保存」中载入。0310 灵活色彩和胶片色表会拟合为 Z30 兼容的 0300 曲线、饱和度与色相，手机渲染与机内显影可能有差异。

## 读卡器和电脑同步

安卓连接 USB-C 读卡器，在「同步」选择系统文件选择器中的 SD 卡 DCIM 目录，点缩略图即可调色。网页可多选照片。建议 Z30 拍摄 RAW + JPEG，外出用 JPEG，NEF 可通过电脑拉取高清预览。

电脑接上 Z30 并启动现有 PicTune 服务。示例端口 8891。APK 使用的前端源是 `https://localhost`。对于 HTTPS 静态站，把其源也加入 `PICTUNE_WEB_ORIGINS`（用逗号分隔）。

```powershell
$env:PICTUNE_WEB_ORIGINS = "https://localhost"
python -m retouch_pipeline serve --host 0.0.0.0 --port 8891
```

在手机「同步」填入电脑地址，例如 `http://192.168.1.20:8891`，点「测试连接」。可扫描 USB Z30、发起增量同步、按拍摄日期浏览电脑相册，并把导入的配方同步到电脑。电脑端收到的 cube 原件在照片库的 `cubes/` 下。HTTPS 网页连接电脑时可使用 Tailscale Serve 的 HTTPS 地址。离线启动不探测电脑。

## 本地构建

仅生成原生工程需要 Python 3、Node 20 和 npm。实际编译需要 JDK 17 与 Android SDK Platform 34 / Build Tools 34.0.0。请配置 JAVA_HOME 和 ANDROID_HOME。

```sh
cd android_shell
npm ci
npm run prepare:android
npm run apk
```

原生工程在 `android_shell/android/`，调试 APK 在 `android_shell/android/app/build/outputs/apk/debug/app-debug.apk`。首次 Gradle 编译需要联网取得依赖。

## 网页与主屏安装

在仓库根目录运行 `python scripts/build_mobile_app.py`，将 `dist_mobile/` 的内容部署到 HTTPS，或用 `python -m http.server 8890 --directory dist_mobile` 在本机测试。首次完整打开后，服务工作线程缓存所有配方、色表和页面。用浏览器菜单安装到主屏。清除站点数据会删除本机导入的配方和收藏。

如需 GitHub Pages，将仓库 Pages 来源设为 GitHub Actions，再手动运行 **Deploy PicTune Pocket Pages**。将仓库变量 `PICTUNE_DEPLOY_PAGES` 设为 `true` 可启用相关改动推送后的自动部署。

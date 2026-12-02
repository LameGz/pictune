# 安卓使用指南

## 方式 A · 安装离线 PWA

1. 在项目根目录运行 `python scripts/build_offline_web.py`。将生成的 `dist_offline` **目录内容**部署到 HTTPS 静态站，支持 GitHub Pages 或 Cloudflare Pages 的子路径部署。开发机可用 `python -m http.server 8890 --directory dist_offline`，从该机的 localhost 打开。
2. 用安卓 Chrome 打开站点。在「同步与设置」看到“本机离线资源已就绪”后，点「安装到手机桌面」，或用浏览器菜单安装。此时可关闭网络、重开应用，再选照片和配方。
3. USB-C 读卡器插入手机，点「照片库 → 选照片 / USB-C 读卡器导入」，在系统文件选择器打开 SD 卡的 DCIM 目录。建议 Z30 拍 RAW + JPEG，外出先修 JPEG，回到电脑再显影 NEF。安卓系统必须能挂载读卡器。
4. 点「保存高清照片」下载原尺寸 JPG。浏览器决定下载位置，通常在“下载”里，相册可通过文件管理器导入。浏览器清除站点数据会移除本机最近照片与导入的配方，重要原件和成片请另存。

## 方式 B · 三条命令生成独立离线 APK

构建机需要 Python 3、Node.js 20+、JDK 21 和 Android SDK Platform 35 / Build Tools。配置好 JAVA_HOME、ANDROID_HOME。首次安装 npm 包和 Gradle 依赖需要联网，APK 内置全部网页和调色资源。

从项目根目录运行：

```powershell
cd android_shell
npm install --no-package-lock
npm run apk
```

调试安装包位于 `android/app/build/outputs/apk/debug/app-debug.apk`。构建脚本先生成静态包，再创建或同步 Capacitor 原生工程，最后运行 Gradle。只想准备 Android Studio 工程可运行 `npm run prepare:android`。Android 10 及以上，壳内 JPG 直接保存到“图片/PicTune”，机内配方保存到“下载/PicTune”。更早版本会弹出系统位置选择器。

## 手机连接电脑

- 在可信网络上运行 `python -m retouch_pipeline serve --host 0.0.0.0 --port 8891`，只向需要访问的局域网或 Tailscale 设备开放对应端口。两端连接同一 Wi-Fi 时，安卓壳的「同步与设置 → 电脑主机」填写电脑局域网地址，例如 `http://192.168.1.20:8891`。
- 独立静态站和安卓壳使用跨源 API。启动后端前将环境变量 `PICTUNE_WEB_ORIGINS` 设成可信前端的完整源（多个源用逗号分隔），例如 `https://用户名.github.io,https://localhost`。安卓壳默认源为 `https://localhost`。直接打开后端网页时使用同源 API。
- HTTPS 网页请填写 HTTPS 主机地址。外出时可在手机和电脑登录同一 Tailscale 网络，使用电脑的 Tailscale Serve HTTPS 地址转发到本机后端。在手机端填该地址并点「测试连接」。连接成功后可用电脑照片库、RAW、AI、TIFF 和 USB 同步。Z30 与电脑使用 USB 数据线连接；FTP 收件箱供其他支持 FTP 的设备使用。
- 尼康云创支持单个 NP3 / NCP 和 Store / Deflate ZIP 包。原件下载保留未知字段。Z30 选择「导出 Z30 机内版」，再将 `PICCON01.NP3` 放入 SD 卡 `NIKON/CUSTOMPC`，在「管理优化校准 → 载入/保存」载入。可用其他未占用的 PICCON 编号。0310 的八色与分区调色转换为 0300 可表示的曲线、色相和饱和度，机内效果为近似值。

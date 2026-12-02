# 尼康 Z30 + 安卓离线手机版 + 网页端 + 自建尼康云创（.NP3）设计路径

> **目标硬件**：主力相机 **Nikon Z30（EXPEED 6）** + **Android 手机** + **Windows PC（本机 `pictune`）**  
> **核心理念**：一套前端同时服务 **桌面网页 + 安卓离线 PWA + 极简 Capacitor Android 壳**；外出无电脑时手机 100% 离线调色与套尼康配方，回家连电脑自动解锁 Z30 USB 同步、NEF RAW 16-bit 显影与 AI 自动修图。

---

## 一、针对尼康 Z30 的 3 个关键技术事实

1. **同步通道**：Z30 无机内无线 FTP，最佳组合为：
   - **回家插线**：修复版 `CameraSync` Windows USB MTP 适配器（免驱读 Z30，修掉重名误删与异步写一半改名 Bug + SQLite 增量去重 + 按拍摄日期归档）+ 读卡器目录一键导入；
   - **外出带手机**：Android 手机直接插 **USB-C 读卡器 / Z30 OTG**，在离线手机版里直接选片导入，无需电脑和网络；
   - **兼容未来升级机身**：后端同时内置轻量 `pyftpdlib`（MIT）FTP/FTPS 收件箱，日后换 Zf / Z6III / Z50II / Z8 直接无缝开启无线边拍边传。
2. **尼康云创（`.NP3` / `.NCP`）怎么直接下、直接套？**
   - 尼康云创官方站点（`imagingcloud.nikon.com`）与 `nikonpc.com` 的社区配方文件主要是 **`.NP3`（`0310` 灵活颜色 / `0300` 经典版）** 和 **`.NCP`**。
   - **给 Z30 用户的超大福利**：Z30 机身本身不支持 EXPEED 7 的 `0310` 灵活颜色，但我们的 **手机版 + 网页版全部内置 `.NP3 (0300 & 0310)` 与 `.NCP` 解析渲染引擎**——你可以把网上/云创下载的任意 `.NP3` 单文件或 `.zip` 配方包一键导入，**直接在手机或网页上给 Z30 拍的图套用全套尼康云创风格**！
   - **反向导出回 Z30 机身**：支持把你在 `pictune` 里喜欢的风格导出为 **Z30 机内兼容的 `.NP3 (0300)` / `.NCP`**（同时也支持导出 `0310` Flexible Color 给新款 Z 机身），拷进 SD 卡 `NIKON/CUSTOMPC` 即可机内直出！
   - 版权合规：内置 6 套开源授权（源自 CC BY 4.0 胶片色表拟合）的开箱即用尼康配方，不盗搬官方受版权保护的创作者文件；用户自行下载的任意 `.NP3` / `.zip` 均支持本地一键导入与离线永久保存（IndexedDB / SQLite）。
3. **手机版离线运行 + 网页直接部署 + 极简安卓壳（三合一架构）**
   - **纯前端离线引擎（`offline_engine.js` + `np3_browser.js` + Service Worker + IndexedDB）**：
     - 预缓存 6 张 GlassMeter 33³ `.cube` 胶片 LUT 与内置尼康配方；
     - 即使彻底断网、不开 Windows 后端，也能在安卓手机浏览器/PWA/APK 里直接选图、套胶片风格、解析并套用任意 `.NP3/.NCP`、调明暗冷暖浓淡、抄参考图色调、保存高清 JPG 到相册、并把配方保存在手机本地 IndexedDB。
   - **自动探测联机增强**：检测到可连的 `pictune` 后端时，自动无缝切换联机模式，解锁 Z30 `.NEF` 16-bit RAW 显影、HuiZeng AI 一键变好看、16-bit TIFF、Z30 USB 同步与持久相册库。
   - **极简安卓壳（`android_shell/`）**：基于 Capacitor（MIT）封装同一套纯静态离线包 `android_shell/www/`——既可以直接部署到任意静态网页托管（GitHub Pages / Cloudflare Pages）当纯离线网页 App，也能一键打包成独立 Android APK。

---

## 二、两阶段实施路径（交由 Codex 依次落地并全量验证）

- **Milestone 1（后端：持久照片库 + 修复版 Z30 `CameraSync` 同步 + 尼康 `.NP3/.NCP` 双向引擎 + 完整 API）**
  - `retouch_pipeline/library.py`：SQLite 持久照片库 + EXIF 拍摄日归档 + RAW/JPG 自动配对 + 幂等去重 + SSE 实时推送
  - `retouch_pipeline/camera_sync.py`：修复版 `CameraSync` Windows Shell MTP（专为 Z30 优化，私有临时目录 + 文件稳定校验）+ 读卡器目录导入 + 可选 `pyftpdlib` FTP 收件箱
  - `retouch_pipeline/nikon_np3.py`：纯 Python MIT `.NP3` (`0300`/`0310`) & `.NCP` 双向编解码器 + `pictune` 近似预览渲染 + 静态 LUT/风格拟合导出 Z30 `0300` & Flexible Color `0310` + 6 套开箱即用开源尼康配方 + 单文件/ZIP 批量导入
  - `server/sync_cloud.py`：暴露照片库、同步、SSE、尼康云创配方库全部 REST 接口 + 完整 `pytest` 覆盖
- **Milestone 2（前端：安卓离线引擎 + 手机/网页双端 PWA + 极简 Capacitor Android 壳）**
  - `server/static/np3_browser.js` + `offline_engine.js`：纯浏览器端离线 `.NP3/.NCP` 解析与渲染 + 33³ `.cube` LUT 离线查表 + 暗房滑块 + 参考图抄色 + IndexedDB 离线配方库
  - `server/static/index.html` / `studio.css` / `studio.js` + `manifest.json` + `sw.js`：升级为移动优先四栏导航 PWA（`照片库` / `修图台` / `尼康云创` / `同步与设置`），自动识别离线/联机双模式
  - `android_shell/` + `scripts/build_offline_web.py`：一键生成可独立离线部署的纯静态包 `dist_offline/` 及可直接打 APK 的 Capacitor Android 壳工程

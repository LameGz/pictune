# PicTune Pocket（极简安卓 APK + 尼康云创滤镜 + CameraSync 合并方案）

> **产品定位**：砍掉厚重修图负担，只保留摄影人每天真正高频用的两件事：**「导入相机照片」→「一键套尼康云创 `.NP3` / 胶片 `.cube` 滤镜」→「原图画质直存相册 / 导出 Z30 机内 `.NP3`」**。  
> **三合一整合**：`pictune`（轻量渲染引擎 + 胶片 LUT + 现有专业模式收进后台/桌面入口） + `CameraSync`（修复版 Z30 USB 同步 + SD 卡日期导入） + `Timor88/NikonNP3`（32 套真实尼康云创 `.NP3` 配方 + 分类标签）。

---

## 一、极简手机 App 信息架构（仅 3 个底部 Tab，零复杂术语）

| Tab | 核心职责 | 交互亮点 |
|---|---|---|
| **1. 套滤镜（默认首页）** | 选图 → 套滤镜 → 存相册 | • 大图全屏预览，**长按画面看原图、松手看滤镜**（支持切换对比滑线）<br>• 底部横向滤镜条：分类筛选（`全部 / 电影感 / 复古胶片 / 清新日系 / 人像暖调 / 黑白负片 / 经典胶片 / 我的导入`）<br>• **仅常驻 1 个滑块：`滤镜浓淡 0–100%`**（可选折叠 2 个微调：`明暗`、`冷暖`）<br>• 2 个明确按钮：**`💾 存高清原图到相册`** + **`📤 导出 Z30 机内 .NP3`** |
| **2. 云创库（38+ 滤镜中心）** | 浏览、搜索、收藏、导入/导出 `.NP3` | • 开箱内置 **32 套 `Timor88/NikonNP3` 真实云创配方**（含分类、创作者、适用场景）+ **6 套 GlassMeter 33³ 胶片 LUT**（全部离线内置于 APK，包体 < 10 MB）<br>• 每张卡片带小型 SVG 色调曲线预览 + 收藏置顶 +「一键套用」<br>• 支持手机本地一键导入任意 `.NP3` / `.NCP` / `.cube` / `.zip`（持久化存入 IndexedDB） |
| **3. 相机同步（CameraSync 合并）** | Z30 / SD 卡 / 电脑同步导入 | • **纯手机离线**：一键从安卓相册或 **USB-C 读卡器 / OTG 目录** 批量导入，按拍摄日期分组选片，点图直达「套滤镜」<br>• **可选连家里电脑**：填一次局域网/Tailscale 地址即可拉取 Windows 修复版 `CameraSync` 从 Z30 同步的照片（含 NEF 自动转高清预览），断网时完全不报错、不依赖电脑 |

---

## 二、Android APK 封装与免环境云端出包架构

1. **轻量前端打包（`scripts/build_mobile_app.py` → `dist_mobile/`）**：
   - 将极简 3-Tab 手机端（`mobile/index.html`, `mobile/mobile.css`, `mobile/mobile.js`, 复用 `np3_browser.js` + `offline_engine.js`）+ 32 套 `NikonNP3`（由 `scripts/sync_nikon_np3_pack.py` 从 `Timor88/NikonNP3` 同步整理为 `manifest + .NP3`，附来源署名与版权提示）+ 6 套 GlassMeter `.cube` 打包进 `dist_mobile/`。
   - **离线体积极小**：32 套 `.NP3` 合计仅 ~20 KB，6 套 `.cube` 约 1.5 MB，最终离线 APK 仅 **~6–8 MB**，秒开不卡。
2. **极简 Capacitor Android 壳（`android_shell/`）**：
   - `MainActivity.java` 注册 2 个轻量原生插件：
     - **`PhotoExport.java`**（已有并强化）：Android 10+ 通过 `MediaStore` 无权限弹窗直接将高清 JPG 写入系统相册 `Pictures/PicTune/`，将 `.NP3` 写入 `Downloads/PicTune/`；
     - **`CameraFolderPicker.java`**（新增）：调用 Android `ACTION_OPEN_DOCUMENT_TREE` 打开外置 USB-C SD 读卡器或 Z30 挂载目录，枚举 `DCIM/` 下的 JPG/PNG 照片按修改/拍摄日期返回给前端，实现无电脑外拍顺滑选片！
3. **GitHub Actions 云端自动编译 APK（`.github/workflows/build-android-apk.yml`）**：
   - 解决 Windows 本机未安装 JDK / Android SDK 的痛点：代码推送到 `LameGz/pictune` 的 `main` 分支（或手动触发 `workflow_dispatch`）后，GitHub 云端自动编译签名调试包 `PicTune-Pocket-Android.apk` 并上传为可一键下载的 Artifact（带 SHA256 与构建日志）！
4. **原有项目平滑兼容**：
   - 极简手机版挂在 `/mobile`（移动端访问根路径 `/` 或直接装 APK 默认直达极简手机版，桌面端可自由在 `/mobile` 极简滤镜版与 `/studio` 原全功能工作台之间切换）；
   - 原有 97 项后端/前端测试保持 100% 绿灯。

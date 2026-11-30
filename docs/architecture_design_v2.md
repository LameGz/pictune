# 审计结论与 V2 系统架构设计：面向摄影小白的全场景 AI 非破坏性修图工作台

> **角色**：主规划师审计 & 架构设计  
> **上游输入**：[GitHub 技术调研报告](./github_research_report.md)（Codex 核验 22 个仓库 + 本机实测 `rawpy 0.28.0` / `OpenColorIO 2.6.0`）  
> **目标场景**：摄影小白零门槛上手 · **RAW 显影调色** · **风光调色** · **专业人像调色** · **商业静物同轴光影（兼容现有 S0–S6）** · **可接入大模型 / 修图 API**  
> **部署基线**：Windows x64 · Python 3.13 · 低显存（2 GB MX150 / 纯 CPU 可流畅运行）

---

## 一、对 Codex 调研报告的审计结论

### 1.1 审计通过的高价值发现（直接采纳）
1. **产品与交互标杆明确**：
   - `hety0211/lumen-raw`（MIT）：自然语言指令 → 结构化参数修改 → 风格强度滑块 → 单步撤销；ADE20K 风光分区（天空/水面/植被/山体/建筑）先预览预测再按原图细化。
   - `storytold/lightcraft`（MIT / Apache-2.0）：GUI 滑块与 AI Agent 共用同一套参数命令总线（Unified Command Bus），连续拖动或一次 AI 修改合并为一步可撤销历史。
   - `Timverhoogt/raw-photo-agent`（MIT）与 `joshua5201/mcp-photo-edit`：确立了 **Look → Propose Patch → Local Validate → Re-render → Visual Critique** 闭环，以及“编辑历史与预览快照解耦”的会话模型。
2. **本机 RAW 与色彩管线已获实证**：
   - `rawpy 0.28.0`（MIT / LibRaw LGPL-2.1）在目标机 Python 3.13.14 直接解码真实 Nikon NEF 为 16-bit RGB。
   - `OpenColorIO 2.6.0`（BSD-3-Clause）在 CPU 上可稳定执行色彩变换，适合与 Sigmoid/AgX 视图变换配合。
3. **合规与开源协议红线清晰**：
   - 明确避开 GPL/AGPL 代码直接静态内嵌（`darktable` / `RawTherapee` / `RapidRAW` 仅做算法借鉴与画质对照，不打包其源码），并隔离非商业权重/数据集（`JarvisArt`、`PPR10K`、`CelebAMask-HQ`）。

### 1.2 审计发现的 5 个关键工程盲区与架构修正
Codex 的报告客观指出了若干待审边界，以下是本架构针对这 5 个盲区作出的强制工程决策：

| # | 调研盲区 / 风险点 | 架构修正决策（定案） |
|---|---|---|
| 1 | **`rawpy` 默认 16-bit 线性输出在 `65535` 处截断，丢失超白高光余量** | 采用 **`-2 EV` 传感器高光预留法**：调用 `rawpy.postprocess(no_auto_bright=True, gamma=(1,1), output_bps=16, exp_shift=0.25, exp_preserve_highlights=1.0, highlight_mode=Blend/Reconstruct)`，解出后再在 `float32` 线性域乘以 `4.0`，零额外 C++ 依赖即可找回约 2 EV 的超白高光（`>1.0`）供 Sigmoid/AgX 平滑滚落。 |
| 2 | **`yakhyo/face-parsing` 代码 MIT，但 CelebAMask-HQ 预训练权重限非商业研究** | 默认人像分区的零依赖基线采用 **可商用 MediaPipe Face Landmarker / Selfie Multiclass Segmenter（Apache-2.0，含权重）** 或 **确定性 OKLab/YCbCr 自适应肤色 + 关键点多边形 + 引导滤波细化**；BiSeNet 仅作为可选研究插件，不绑定默认发行包。 |
| 3 | **24 MP 照片单张 float32 约 288 MB，2 GB 显存/CPU 直接全图迭代会卡顿** | 引入 **双分辨率代理渲染架构（Dual-Resolution Proxy）**：交互调参、悬停风格预览与 VLM 视觉闭环全部在 **1280px 缓存线性代理图** 上运行（CPU `< 0.4s`）；所有滤波半径与笔触采用“短边百分比”分辨率无关量纲；仅在最终导出时用同一份 `Recipe JSON` 跑原分辨率 16-bit TIFF / JPEG。 |
| 4 | **风光 / 人像 / 商业静物容易做成三套割裂流水线，混合场景（如外景人像）会打架** | 放弃三套独立管线，改用 **统一的「底座 + 场景图层栈（Recipe v2）」**：底座负责 RAW 显影、场景参考曝光、显示映射与只读高频回注；风光、人像、商业静物作为可组合的**作用域图层**共存于同一份配方中，外景人像可同时调用“天空分区 + 肤色保护”。 |
| 5 | **小白不会调 30 个参数，但老手讨厌黑盒；API 既要好用又要防隐私泄露与超支** | 采用 **“双层交互壳 + 脑手分离 API 网关”**：默认小白首屏仅露 4 个直觉控件 + 风格卡 + 一句话修图，专业抽屉可随时展开全部滑块与蒙版；API 严格分为 **决策型 VLM API（只吐受限 JSON 配方补丁）** 与 **可选像素补丁 API（仅在明确授权消除杂物时调用并存为独立可隐藏图层）**，支持三档隐私模式（纯本地 / 仅发统计 / 发 768px 预览图）。 |

---

## 二、总体架构设计（V2：统一非破坏性分层引擎）

```
[输入层] RAW (NEF/CR3/ARW/DNG/RAF) | 16-bit TIFF | JPG/PNG/WebP
    │
    ▼  (Layer 0: 资产与双分辨率代理管理)
    ├── Proxy Linear Float32 (长边 1280px，常驻内存供实时调参与 VLM 预览)
    └── Master Linear Float32 (原尺寸，仅在“导出成品”时按需解码与渲染)
            │
            ▼
┌──────────────────────────────────────────────────────────────────────┐
│  统一配方驱动的非破坏性渲染引擎 (Recipe v2 · 32-bit 线性光 + OKLCh)   │
│                                                                      │
│  [1] RAW 显影与三频分解底座                                           │
│      • rawpy(-2EV 高光预留 + 高光重建) → Linear Working Space         │
│      • 三频分离：Low(大光影/肤色均匀) + Mid(局部塑形/瑕疵) + High(只读) │
│                                                                      │
│  [2] 场景自动识别 & 语义/明度软蒙版层 (可手动覆盖)                     │
│      • 自动分类：风光 / 人像 / 外景人像 / 商业静物                     │
│      • 风光蒙版：Sky / Water / Foliage / Mountain / Luminosity Masks  │
│      • 人像蒙版：Skin / Eyes / Lips / Hair / Subject (Guided 细化)    │
│      • 商业蒙版：Subject / Contour / Specular / Reflection (沿用 S1)  │
│                                                                      │
│  [3] 可组合调色模块栈 (所有参数写入 Recipe JSON，一步撤销)             │
│      ├── 公共层：白平衡 / 曝光 / 去灰 / 整体同轴光场 (复用现有 S3)     │
│      ├── 风光模块：天空压暗通透 · 水面独立曝光 · OKLCh 分色 · 3D LUT   │
│      ├── 人像模块：肤色 OKLCh 护栏 · 低频匀肤 · 中频微瑕 · 五官微塑形  │
│      ├── 商业模块：S3 同轴零衰减光场 + S4 零偏置塑形 + S6 13红线门禁   │
│      └── 可选补丁层：外部像素 API 生成的局部修补补丁 (坐标+蒙版可开关) │
│                                                                      │
│  [4] 场景参考显示变换 & 1.0× 纹理无损回注                              │
│      • Sigmoid / Filmic / AgX (OCIO 可选) 单一色调映射（严禁双重映射） │
│      • 1.0× 回注只读 High_Freq（毛孔/睫毛/树叶/材质纹理零损失、零锐化）│
└──────────────────────────────────────────────────────────────────────┘
            ▲                                         │
            │  JSON Recipe Patch (本地硬边界校验)       ▼
┌──────────────────────────────┐        ┌──────────────────────────────┐
│  可插拔 API 网关 (脑手分离)    │        │  双层前端工作台 (小白 / 专业) │
│  • VLM Director (OpenAI 兼容  │◄───────│  • 小白首屏：风格卡 + 4 滑块  │
│    / Gemini / Claude / Ollama)│ 预览图 │    + 一句话微调 + 一键撤销    │
│  • 最多 2 轮 Look-Critique    │ +统计量│  • 专业抽屉：全参数 / 蒙版 /  │
│  • 可选像素补丁 API (显式授权) │        │    直方图 / 100% 细节同步放大 │
└──────────────────────────────┘        └──────────────────────────────┘
```

---

## 三、四大核心能力详细设计

### 3.1 RAW 专业显影模块（低门槛 + 高宽容度）
- **支持格式**：`.NEF / .CR2 / .CR3 / .ARW / .DNG / .RAF / .ORF / .RW2`（通过 `rawpy` / LibRaw），无缝兼容现有 JPG/PNG/TIFF。
- **高光余量保全**：
  - 解码参数：`demosaic=AHD`（或按 CFA 自动适配 X-Trans）、`use_camera_wb=True`、`no_auto_bright=True`、`gamma=(1.0, 1.0)`、`output_bps=16`、`exp_shift=0.25`、`exp_preserve_highlights=1.0`、`highlight_mode=Blend`（用户/AI 可切 `Reconstruct(5)`）。
  - 解码后转 `float32 / 65535.0 * 4.0`，把 `[0, 4.0]` 完整送入线性管线，再用 **Sigmoid**（默认，肤色与夕阳过渡最稳）或 **AgX (OpenColorIO)** 压缩回显示域。
  - **透明状态提示**：如果某款新机身压缩 RAW 无法直解而回退内嵌 JPEG，界面明确弹出黄色徽章提示“当前为内嵌预览，高光余量受限”，绝不静默误导用户。

### 3.2 风光调色模块（Landscape Grading）
- **借鉴来源**：`LUMEN RAW`（分区+OkLCh）+ `darktable`（Graduated ND / Tone Equalizer / Dehaze）。
- **核心流水线**：
  1. **语义 × 明度复合软蒙版**：自动分离 `Sky（天空）`、`Water（水面，严禁混入天空）`、`Foliage（植被）`、`Mountain/Ground（山体/地面）`，再用 **Guided Filter（引导滤波）** 沿原图亮度边缘贴合，根治逆光树枝/山脊白边。
  2. **大光影优先原则**：整幅画面的主光线方向仍由**单一全局同轴渐变（Graduated Linear Field）**统领，各语义蒙版只控制局部的去雾、色相/彩度与微调明暗，防止出现“P 出来的假拼贴光”。
  3. **OKLCh 分色与防脏色护栏**：天空（青蓝段压暗提纯、抑制发紫）、植被（黄绿分离、避免荧光绿）、日落暖调（高光向柔和金橙滚落，防止红通道死块）。
  4. **可选 3D LUT（`.cube`）**：明确标注作用于“显示变换之后”的 sRGB 域，支持强度滑块 `0–100%` 且随配方持久化路径与校验和。

### 3.3 专业人像调色与非破坏性精修模块（Pro Portrait）
- **借鉴来源**：`darktable retouch`（按频段精修）+ `PPR10K`（人区优先 + 组图一致）+ `Kdenlive` 肤色示波参考。
- **核心流水线（绝不塑料脸、绝不改变五官身份）**：
  1. **五官隔离保护蒙版**：区分 `Skin（皮肤）`、`Eyes（眼白/虹膜/睫毛）`、`Lips（嘴唇）`、`Hair（发丝）`、`Background（背景）`。默认使用 Apache-2.0 商用安全的轻量化方案（MediaPipe 或确定性 OKLab 肤色 + 人脸关键点 + 引导滤波），CPU `< 0.5s`。
  2. **三频分离（3-Band Frequency Separation）**：
     - **低频层（Low）**：平滑面部大面积肤色斑驳与光影断层（匀肤不糊轮廓）。
     - **中频层（Mid）**：柔化局部痘印/眼袋暗沉、执行轻度柔边 **Dodge & Burn**（如鼻梁/颧骨微提亮，严格受全局光向约束）。
     - **高频层（High，只读 1.0× 回注）**：完整锁死毛孔、细毛、睫毛、唇纹与织物纹理，从数学上杜绝“磨皮塑料感”和“AI 换脸”。
  3. **OKLCh 肤色护栏（Skin-Tone Guardrail）**：
     - 无论用户套用什么电影风格或风光色调，皮肤蒙版区域自动受护栏保护（色相偏移锁定在安全容差内、避免发黄/发绿/发灰），支持小白用自然语言或滑块做“通透白皙 / 自然红润 / 暖调质感”微调。
  4. **组图风格锁定（借鉴 PPR10K）**：支持将一张满意人像的 `Recipe` 一键应用到同一组照片（保留各自白平衡自适应，统一影调与肤色倾向）。

### 3.4 摄影小白 UX + 可插拔 API 网关设计
- **小白零门槛操作流（3 步出片）**：
  1. **拖图即诊断**：自动判断场景（风光 / 人像 / 商业静物）并给出一键「智能底色校准（Auto）」，同时把结果透明写回滑块而非黑盒。
  2. **悬停挑风格 + 4 个主滑块**：
     - 内置 6 张零学习成本风格卡：**自然通透（RAW 还原）**、**电影风光**、**清透日系人像**、**杂志质感人像**、**胶片暖调**、**高反差商业暗调（原 S0–S6）**。
     - 首屏只露 4 个直觉滑块：`风格强度`、`整体明暗`、`冷暖倾向`、`通透/质感`（右上角一键切换「专业模式」展开全量滑块、曲线、蒙版与 13 项红线 QA）。
  3. **一句话 AI 微调（支持接入任意主流 API）**：
     - 用户直接打字：“**天空再通透点，人脸自然红润一点，背景暗一点但别太假**”。
     - 系统通过 **VLM API 网关**（支持 OpenAI / DeepSeek / 通义千问 / Gemini / Claude / 本地 Ollama 任意 OpenAI-compatible Endpoint）把指令解析为受控 `Recipe Patch`，本机 `<0.4s` 重渲染并高亮受影响区域 + 展示改动清单（如“天空去雾 +0.08、皮肤红润度 +0.05、暗侧曝光 -0.3 EV”），支持 **一键撤销 / 对比 100% 细节裁切 / 对比历史版本**。
- **隐私与成本护栏**：
  - 明确提供 3 档 API 传输策略：
    - `离线模式`（不调用任何外部 API，纯本地引擎 + 预设 + 手动/自动测光）
    - `极简统计模式`（仅发直方图与场景标签 JSON，不发图像）
    - `视觉闭环模式`（仅发去 EXIF/GPS 的 768px 预览图，最多 2 轮 Look-Critique，单张封顶 Token 预算与超时保护）
  - 每次修改均生成不可变版本节点，模型超时或网络断开时随时回退上一版，绝不丢失进度。

---

## 四、统一配方数据结构（`Recipe v2` 草案）

```json
{
  "schema_version": "2.0",
  "source": {
    "kind": "raw | tiff16 | srgb8",
    "fallback_embedded_jpeg": false,
    "camera_model": "Nikon D3S",
    "work_space": "linear_rec709_extended"
  },
  "scene_mode": "landscape | portrait | portrait_outdoor | commercial_coaxial",
  "raw_develop": {
    "highlight_mode": "blend",
    "headroom_ev": 2.0,
    "wb_temp_shift": 0.0,
    "wb_tint_shift": 0.0,
    "exposure_ev": 0.0
  },
  "global_light": {
    "coaxial_enabled": true,
    "theta_deg": "auto",
    "feather_width_pct": 60,
    "dark_ev": -1.2,
    "bright_ev": 0.6,
    "dehaze": 0.12
  },
  "landscape_layers": {
    "sky": { "exposure_ev": -0.35, "dehaze": 0.15, "chroma": 0.08 },
    "water": { "exposure_ev": 0.0, "clarity": 0.06 },
    "foliage": { "hue_shift_deg": 4.0, "chroma": -0.05, "luma_ev": 0.0 }
  },
  "portrait_layers": {
    "skin_guard_enabled": true,
    "low_freq_evenness": 0.25,
    "mid_freq_blemish": 0.15,
    "skin_warmth": 0.04,
    "skin_luma_ev": 0.12,
    "eye_clarity": 0.08,
    "high_freq_gain": 1.0
  },
  "display_transform": {
    "operator": "sigmoid | filmic | agx_ocio",
    "midtone_compress_pct": 10,
    "lut_cube": null,
    "lut_strength": 0.0
  },
  "pixel_patches": [],
  "history_cursor": 3
}
```

---

## 五、分阶段落地路线图（可直接交 Codex 逐步实施）

| 阶段 | 交付目标 | 验收标准 |
|---|---|---|
| **Phase 1：RAW 显影 + 双分辨率代理 + Recipe v2 底座** | 接入 `rawpy`（`-2 EV` 高光预留）、引入 1280px 实时代理缓存、升级 `Recipe v2` + 撤销历史栈 + Sigmoid 视图变换 | 本机实测真实 RAW 解码、代理调参 `< 0.5s`、原尺寸导出 16-bit TIFF 零裁切回归、现有 23 项商业静物测试全绿 |
| **Phase 2：风光模块 + 专业人像模块** | 实现风光语义×明度软蒙版（Guided 细化 + OKLCh 分色 + `.cube` LUT）；实现人像五官保护 + 三频分离（1.0× 毛孔锁定）+ 肤色护栏 | 逆光树枝无白边光晕；人像 100% 放大毛孔/睫毛清晰保留、无塑料脸、肤色稳定 |
| **Phase 3：小白双层工作台 + 可插拔 API 网关** | 升级 Web 工作台（小白首屏 4 滑块 + 6 张风格卡 + 一句话微调 + 专业抽屉 + 100% 同步放大镜）；接入 OpenAI 兼容 / Gemini / Claude / Ollama VLM API + 3 档隐私开关 + Look-Critique 闭环 | 断网纯本地可用；配置 API Key 后支持自然语言精准改参、展示修改摘要并一步撤销 |

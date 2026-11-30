# GitHub 技术调研｜从相机 RAW 到可撤销的风光与人像调色

**提交主规划师审计 · 2026-11-30 · Windows x64 / CPython 3.13 / 2 GB 显存目标**

**优先读三个项目。** LUMEN RAW 已把自然语言、风光选区、风格强度和撤销接在同一个编辑器里，最接近目标产品。rawpy 是本次唯一用真实相机 RAW 在目标 Python 上跑通的解码入口。darktable 给出了高光重建、场景到显示的映射、边缘保护和按频段精修的可审阅实现。三者各回答一个问题：用户怎样表达意图、传感器数据怎样进入、怎样控制画质。它们的授权、部署成本和可复用范围各不相同。[LUMEN RAW](https://github.com/hety0211/lumen-raw) · [rawpy](https://github.com/letmaik/rawpy) · [darktable](https://github.com/darktable-org/darktable)

**先审两个边界。** 工作台当前把非 sRGB 的 RGB 素材转入 sRGB，要求相机 RAW 预先显影为 TIFF。S0 已经保存低频底图和有符号纹理残差，S3 已经按同一方向生成连续曝光场；现有 AI 提供器返回主体软蒙版。评估 RAW 时要追到首次截断的位置，评估 AI 时要区分“给选区”“提参数”“生成新像素”。否则即使前端能开 NEF、能接模型，也无法判断高光余量与撤销能力。[工作台说明](../README.md) · [底图与残差](../retouch_pipeline/stage0_baseline.py) · [同轴曝光场](../retouch_pipeline/stage3_coaxial.py)

## 一、调研方法与核验口径

- **发现。** 使用 GitHub REST 仓库搜索、面向 GitHub 的网页搜索和 TinyFish 深度调研。TinyFish 的综述曾把 RapidRAW 许可证列为未知；官方仓库的 REST 和 README 均指向 AGPL-3.0，本报告采用上游证据。检索词覆盖 `lightroom mcp`、`darktable mcp`、`lightroom xmp AI in:description`、`JarvisArt`、`RetouchGPT`、`semantic segmentation ADE20K`、`Luminance photo agent` 等；再沿作者 README、论文和依赖回溯。优先选有源代码、文档、可描述的输入输出或明确实验限制的项目。小仓库只有在解决了独特问题时才入表。[GitHub 检索入口](https://api.github.com/search/repositories?q=lightroom+mcp) · [TinyFish 调研记录](https://agent.tinyfish.ai/research/01a22b23-b494-7185-9f1a-e9a65afea272)
- **元数据。** 以下为 2026-11-30 查询时 GitHub REST 的 `stargazers_count`、主语言 `language`、`license.spdx_id` 与 `pushed_at`。表中日期按 UTC，代表仓库最近一次推送，可含非默认分支、文档及自动任务。授权识别为空或与上游清单不同的，另读 LICENSE、组件声明或数据条款。可在 `https://api.github.com/repos/{owner}/{repo}` 重查；当前网页数值可能发生变化。[仓库 API 示例](https://api.github.com/repos/letmaik/rawpy)
- **证据强度。** 仓库链接指向上游，每行另附可定位的文档或源码。标为“上游”的功能与平台来自作者或实现；“本机实测”仅适用于下文列明的输入与操作；“建议/待审”是本报告的工程判断。等级指机制的借鉴优先级，授权与采纳需独立决定。精选表列出 21 个开源代码项目和 1 个限制研究用途的对照项目；训练数据与权重另查。
- **排除和降级。** ① `chiragphi/photo` 的仓库简介写 Gemini，但 README 写 Groq 上的 Llama，REST 又未给出许可证，故未作为可复用 XMP 生成器；表内使用有独立 XMP 生成脚本的 Automaat。② `zllrunning/face-parsing.PyTorch` 最近推送 2023-05-21，预训练模型链接指向站外网盘，作为 BiSeNet 源流，部署候选转向有 ONNX 路径的 yakhyo。③ “JarviX”没有按此拼写查到可归属的摄影项目；找到 JarvisX-Cowork 的 Lightroom 集成，但所查仓库根目录 LICENSE 链接失效。④ 可核对的 LuminanceHDR 是 HDR 合成与色调映射工具；未把它算作同名 VLM。另有正式名称为 LUMEN RAW 的独立项目。长期少更新的论文实现保留在算法或基准栏，不据此断言作者已停止维护。[XMP 候选](https://github.com/chiragphi/photo) · [旧版 face parsing](https://github.com/zllrunning/face-parsing.PyTorch) · [JarvisX-Cowork](https://github.com/LYL1015/JarvisX-Cowork) · [LuminanceHDR](https://github.com/LuminanceHDR/LuminanceHDR)

## 二、五个维度的精选仓库

### 1. 自然语言、视觉反馈与 Lightroom / darktable 自动化

| 仓库与核验材料 | Stars | 主语言 / 许可证 | 最近推送 UTC | 定位与可借鉴机制 | 局限或踩坑点 | 借鉴等级 |
|---|---:|---|---|---|---|---|
| [Automaat/lightroom-mcp](https://github.com/Automaat/lightroom-mcp) · [依据](https://github.com/Automaat/lightroom-mcp/blob/main/skills/raw-photo-lightroom-preset/scripts/generate_xmp_preset.py) | 237 | Lua / MIT | 2026-11-29 | 通过 Lua 插件驱动 Lightroom Classic 的显影参数。独立 Python 生成器写 Camera Raw 预设，并检查输出是否会覆盖单张照片的 sidecar。 | 实时显影依赖已安装的 Adobe 宿主；独立预设的导入和色彩效果仍需宿主验证。 | 必借鉴 |
| [Timverhoogt/raw-photo-agent](https://github.com/Timverhoogt/raw-photo-agent) · [依据](https://github.com/Timverhoogt/raw-photo-agent/blob/main/README.md#how-it-works) | 2 | TypeScript / MIT | 2026-11-01 | VLM 看到真实渲染，提出受支持动作，控制器校验，再由 Lightroom 重渲染。原生快照、候选版本、相同局部裁切供比较。 | 作者要求 macOS + Lightroom Classic；仅默认提供器有作者的实机记录，Claude 和 OpenAI 兼容端点属于接口能力。 | 必借鉴 |
| [joshua5201/mcp-photo-edit](https://github.com/joshua5201/mcp-photo-edit) · [依据](https://github.com/joshua5201/mcp-photo-edit/blob/main/src/mcp_photo_edit/session.py) | 2 | Python / GPL-3.0 | 2026-11-27 | MCP 会话保存参数与撤销游标，按需生成预览，再调用 rawtherapee-cli 导出。编辑历史和预览历史分别记录。 | 2 星 MVP；上游列 Windows 11 和 RawTherapee 5.12。作者明确排除局部蒙版、修复和批量编辑界面。 | 必借鉴 |
| [w1ne/darktable-mcp](https://github.com/w1ne/darktable-mcp) · [依据](https://github.com/w1ne/darktable-mcp/blob/main/README.md) | 17 | Python / MIT | 2026-10-02 | 普通版可接选片、评级、样式和导出；暗房模块参数与混合蒙版另有接口。 | 精细编辑依赖特制 darktable，作者明确插件安装器不支持 Windows。不能把演示当作本机官方 CLI 能力。 | 仅观察 |
| [LYL1015/JarvisArt](https://github.com/LYL1015/JarvisArt) · [依据](https://github.com/LYL1015/JarvisArt/blob/main/lrc_scripts/clients/agent_to_lightroom/README.md) | 881 | Python / 定制非商业 v1.0 | 2026-04-04 | 多模态模型把语言与图像转成 Lightroom 操作；协议示例含本地路径、远端上传与 XMP → Lua 转换。 | 根许可证限制非商业、非生产用途；官方推理说明用 Python 3.11 并加载模型权重。 | 仅观察 |

**一次建议和视觉闭环的差别在第二张图。** LUMEN RAW 可只送统计量，也可附一张 768 像素预览，支持 Ollama、OpenAI 兼容服务、Claude 与 Gemini；它把参数校验和撤销放在本机。raw-photo-agent 明确把上一次真实渲染和相同位置的细节送回复核，还允许用户选较早的候选。mcp-photo-edit 则说明这种会话也能围绕免费 RAW CLI 建立。小白说“天空再通透点”时，建议先只变更天空区域的去雾或局部明暗，返回受影响区域、参数差量和一张对比图；是否再调由这张图决定。[LUMEN 的请求内容与提供器](https://github.com/hety0211/lumen-raw#natural-language-editing) · [候选版本与限制](https://github.com/Timverhoogt/raw-photo-agent#how-it-works) · [会话设计](https://github.com/joshua5201/mcp-photo-edit/blob/main/DESIGN.md)

**三种文件不能互换。** Adobe 的 XMP Develop preset 描述可导入的预设；darktable 的 XMP sidecar 可承载照片的处理历史；RawTherapee 主要用 PP3。移植时需要逐项记录引擎、字段、量纲和不支持项。LUMEN 对 Lightroom 预设做近似转换并列出缺项，给出了可照着验收的交互。JarvisArt 的数据集、模型及推理代码也须分别看许可。[Adobe 预设生成脚本](https://github.com/Automaat/lightroom-mcp/blob/main/skills/raw-photo-lightroom-preset/scripts/generate_xmp_preset.py) · [darktable CLI 用法](https://github.com/darktable-org/dtdocs/blob/master/content/special-topics/program-invocation/darktable-cli.md) · [LUMEN 预设说明](https://github.com/hety0211/lumen-raw#presets-lightroom-presets-and-luts) · [JarvisArt 条款](https://github.com/LYL1015/JarvisArt/blob/main/LICENSE)

### 2. RAW 解码、场景参考工作空间及显示变换

| 仓库与核验材料 | Stars | 主语言 / 许可证 | 最近推送 UTC | 定位与可借鉴机制 | 局限或踩坑点 | 借鉴等级 |
|---|---:|---|---|---|---|---|
| [letmaik/rawpy](https://github.com/letmaik/rawpy) · [依据](https://github.com/letmaik/rawpy/blob/main/rawpy/_rawpy.pyx) | 831 | Python / MIT | 2026-10-31 | Python 调 LibRaw；可显式选解拜耳、相机白平衡、输出色域、gamma、位深及高光模式。本机实测见后表。 | 默认参数不能代表线性场景输出。常用 postprocess 输出为整数 RGB，有界；Windows wheel 不含可选 GPL 解拜耳包。 | 必借鉴 |
| [LibRaw/LibRaw](https://github.com/LibRaw/LibRaw) · [依据](https://github.com/LibRaw/LibRaw/blob/master/README.md#licensing) | 1,643 | C++ / LGPL-2.1 或 CDDL-1.0 | 2026-11-29 | 解析 CFA 排列、黑电平、白平衡及相机元数据，隔离机型格式细节；是 rawpy 的底层。 | 解码支持与最终成片调色分工不同；须对具体机型、压缩变体和所带库版本做验收。 | 必借鉴 |
| [darktable-org/darktable](https://github.com/darktable-org/darktable) · [依据](https://github.com/darktable-org/darktable/blob/master/src/iop/highlights.c) | 13,534 | C / GPL-3.0 | 2026-11-30 | 成熟的模块化 RAW 显影与 XMP 历史栈，官方 CLI 可导出；高光重建、Filmic RGB、Sigmoid、曝光蒙版及频段精修均有独立实现。 | GPL。可走 CPU，官方 README 推荐 GPU 配置为 4 GB；默认分支和目标发布版应分别核对。 | 必借鉴 |
| [RawTherapee/RawTherapee](https://github.com/RawTherapee/RawTherapee) · [依据](https://github.com/RawTherapee/RawTherapee/blob/dev/rtengine/rawimagesource.cc) | 4,317 | C++ / GPL-3.0 | 2026-11-29 | 相机 RAW 解码、亮部颜色传播、白平衡与多种解拜耳；CLI 用 PP3 处理配置批量渲染，适合做独立显影基准。 | 需外部程序与配套资源；PP3 字段及默认处理配置要绑定版本。 | 必借鉴 |
| [artraweditor/ART](https://github.com/artraweditor/ART) · [依据](https://github.com/artraweditor/ART/blob/master/src/gui/main-cli.cc) | 532 | C++ / GPL-3.0-or-later | 2026-11-26 | RawTherapee 衍生版，为简化操作收敛部分参数；CLI 源码有处理配置、sidecar 和 Windows 路径处理。 | 同源项目仍需单独适配参数与版本；本机未运行 ART-cli。 | 参考 |
| [AcademySoftwareFoundation/OpenColorIO](https://github.com/AcademySoftwareFoundation/OpenColorIO) · [依据](https://github.com/AcademySoftwareFoundation/OpenColorIO/blob/main/README.md) | 2,152 | C++ / BSD-3-Clause | 2026-10-01 | CPU/GPU 色彩变换库。让工作空间、显示设备和视图变换由配置明确指定；本机能运行 CPU processor。 | AgX 等外观取决于具体配置及所引用的 LUT；库本身不能完成 RAW 解码或补回已截断信号。 | 必借鉴 |
| [hanatos/vkdt](https://github.com/hanatos/vkdt) · [依据](https://github.com/hanatos/vkdt/blob/master/readme.md) | 646 | C / 主体 BSD-2-Clause，部分 GPL 等 | 2026-11-29 | Vulkan 计算图允许多输入输出，vkdt-cli 可无头执行图。适合研究模块连接和缓存边界。 | 作者说明算子以 Vulkan 着色器运行；CLI 仍有 Vulkan 依赖。部分源文件 GPL、依赖有各自许可。 | 仅观察 |

**把传感器重建与画面压亮分开核验。** RAW 入口要读取黑白电平、CFA 和 as-shot 白平衡。马赛克域、解拜耳后 RGB 域各有适用的重建模式，顺序由所选算法决定。单通道过曝可借未饱和通道或邻域估算，三通道均饱和时只能重建合理过渡。场景参考曝光按 EV 在线性域乘以 2 的相应次方，允许保留大于参考白的值。Filmic RGB 将场景明暗范围映射到显示范围；Sigmoid 有逐通道和 RGB 比例等策略；Blender 的 OCIO 配置把 AgX 建成指向具体显示色空间的 view。比较三者时使用同一线性输入，并在相同输出设备上比较霓虹、夕阳和肤色。[RAW 高光实现](https://github.com/darktable-org/darktable/blob/master/src/iop/highlights.c) · [RawTherapee 颜色传播](https://github.com/RawTherapee/RawTherapee/blob/dev/rtengine/rawimagesource.cc) · [Filmic RGB](https://github.com/darktable-org/darktable/blob/master/src/iop/filmicrgb.c) · [Sigmoid](https://github.com/darktable-org/darktable/blob/master/src/iop/sigmoid.c) · [Blender AgX 配置](https://github.com/blender/blender/blob/main/release/datafiles/colormanagement/config.ocio)

**Windows + Python 3.13 的实证边界**

| 路线 | 已核验 | 待审边界 |
|---|---|---|
| rawpy 进程内 / CPU | 官方 `rawpy-0.28.0-cp313-cp313-win_amd64.whl` 临时解包，在本机 CPython 3.13.14、NumPy 2.5.1 加载，LibRaw 回报 0.22.2。对上游 Nikon NEF 读取 CFA、相机白平衡，显式 AHD、Blend、线性传递、关闭自动提亮、ProPhoto、16 位，得到 4284 × 2844 × 3 的 uint16，取值 0–47325。 | 仅证实一张 NEF 的解码链。这里的线性 16 位 RGB 仍有编码上限，无法证明任意曝光有无界浮点余量。要查截断位置，特别是彩色高光与宽色域；改走传感器数组或其他显影后端时也须重查。 |
| OpenColorIO 进程内 / CPU | 同机用 `opencolorio-2.6.0-cp313-cp313-win_amd64.whl`，在 CPU 对 RGB (0.5, 0.25, 1) 施加指数 2，输出约 (0.250005, 0.062501, 1.000021)。 | 验证的是处理器和绑定；AgX 的配置加载、LUT 附件、显示匹配仍需单独测。 |
| darktable / RawTherapee / ART 进程外 | 核过三个上游的 CLI 入口。Python 调可执行文件无扩展 ABI 绑定；官方 darktable 可用 CPU，mcp-photo-edit 给出 RawTherapee 的上游 Windows 实测版本。 | 本机 PATH 未找到三个 CLI，未试导出。启动时间、安装包、并行任务、PP3 / ARP / XMP 版本及默认配置待测。 |
| 人像 ONNX / GPU 型开发器 | PyPI 有 ONNX Runtime 1.32.0 的 CPython 3.13 Windows x64 wheel，yakhyo 源码有 CPU provider；RapidRAW、vkdt 的主要计算路线涉及 GPU。 | 未加载人像模型，未测端到端耗时、峰值显存与 2 GB 配置。Windows 可安装、能启动、导出正确、预览流畅是四项不同的验收。 |

测试仅读取上游公开 NEF，第三方库在临时目录中加载，未向视觉服务传图。公开样本、二进制版本和参数足以重做该烟测。[NEF 样本](https://github.com/letmaik/rawpy/blob/main/test/iss030e122639.NEF) · [rawpy 发行文件](https://pypi.org/project/rawpy/0.28.0/#files) · [OpenColorIO 发行文件](https://pypi.org/project/opencolorio/2.6.0/#files) · [ONNX Runtime 发行文件](https://pypi.org/project/onnxruntime/1.32.0/#files) · [RawTherapee CLI](https://github.com/RawTherapee/RawTherapee/blob/dev/rtgui/main-cli.cc) · [ART 许可](https://github.com/artraweditor/ART/blob/master/LICENSE.txt)

### 3. 风光选区、亮度蒙版和电影色彩

| 仓库与核验材料 | Stars | 主语言 / 许可证 | 最近推送 UTC | 定位与可借鉴机制 | 局限或踩坑点 | 借鉴等级 |
|---|---:|---|---|---|---|---|
| [hety0211/lumen-raw](https://github.com/hety0211/lumen-raw) · [依据](https://github.com/hety0211/lumen-raw/blob/main/README.md#landscape-masks-and-picked-objects) | 309 | Python / MIT | 2026-11-21 | 风光编辑器。ADE20K 类别聚合为水面、植被、山体、建筑、地面，天空另有蒙版；预览选区再对原图细化，语言指令可引用选区。 | Windows 完整安装包含多种模型。某些压缩 RAW 会回退内嵌 JPEG；界面应标识素材来源。 | 必借鉴 |
| [CSAILVision/semantic-segmentation-pytorch](https://github.com/CSAILVision/semantic-segmentation-pytorch) · [依据](https://github.com/CSAILVision/semantic-segmentation-pytorch/blob/master/data/object150_info.csv) | 5,087 | Python / BSD-3-Clause | 2024-01-15 | ADE20K 场景解析参考；标签表直接列出 sky、water、tree、mountain、building。仓库含 MobileNetV2 等多种骨干。 | 最近推送在 2024 年；标签基准仍有价值。训练与评估例子依赖旧环境/GPU，权重和照片授权另审。 | 参考 |
| [opencv/opencv_contrib](https://github.com/opencv/opencv_contrib) · [依据](https://github.com/opencv/opencv_contrib/blob/4.x/modules/ximgproc/include/opencv2/ximgproc/edge_filter.hpp) | 10,244 | C++ / Apache-2.0 | 2026-11-05 | ximgproc 提供 guidedFilter、jointBilateralFilter 等边缘保持算子，适合细化天空边界或估计低频亮度。 | API 证据取自 4.x。普通 opencv-python 与 contrib 的模块集合不同；滤波半径及引导图随尺度改变，仍可能漏边。 | 参考 |

**风光示例：逆光山脊、枝叶和倒影。** 一次识别把天空和水面分开；水面保留自己的曝光上下文，蓝色不能直接当作天空标签。山体过渡先用整幅连续渐变控制方向和羽化，再将局部提亮限制在经引导滤波细化的语义软蒙版及指定亮度段。darktable 的 graduated ND 有方向性渐变，tone equalizer 对引导亮度图作分区曝光，dehaze 采用单图去雾与引导滤波。三者可分别开关，能追出山脊白边来自去雾、遮罩边缘还是局部对比。工作台已有同轴场，语义区域适合限定局部作用量；让每类物体各生成一条光轴会破坏同一光源的连续性。[渐变模块](https://github.com/darktable-org/darktable/blob/master/src/iop/graduatednd.c) · [亮度蒙版与细节保持](https://github.com/darktable-org/darktable/blob/master/src/iop/toneequal.c) · [去雾实现](https://github.com/darktable-org/darktable/blob/master/src/iop/hazeremoval.c)

**颜色分离与防过饱和。** 可在明确的感知域分开调整蓝天与植被的色相、明度和色度；输出前检查目标色域。darktable 的 color balance RGB 采用保持色相的柔和色域压缩；LUMEN 用 OkLCh 调色，并明确其创意 LUT 作用于映射后的显示 sRGB。darktable 的 LUT 3D 模块会截断 [0,1] 外的数据，还可能依赖工程外的 LUT 文件。配方须记录 LUT 输入域、插值、强度及可重放的资源；比对细枝两侧过冲、云边、青蓝偏紫与红花色块，才能识别“更鲜艳”是否损失层次。[color balance RGB](https://github.com/darktable-org/dtdocs/blob/master/content/module-reference/processing-modules/color-balance-rgb.md) · [LUT 模块与文件依赖](https://github.com/darktable-org/dtdocs/blob/master/content/module-reference/processing-modules/lut-3D.md) · [LUMEN 色彩与处理版本](https://github.com/hety0211/lumen-raw#color-and-process-versions)

### 4. 专业人像、肤色保护及非破坏性精修

| 仓库与核验材料 | Stars | 主语言 / 许可证 | 最近推送 UTC | 定位与可借鉴机制 | 局限或踩坑点 | 借鉴等级 |
|---|---:|---|---|---|---|---|
| [yakhyo/face-parsing](https://github.com/yakhyo/face-parsing) · [依据](https://github.com/yakhyo/face-parsing/blob/main/onnx_inference.py) | 339 | Python / MIT | 2026-10-26 | BiSeNet 输出面部各部位标签；ONNX 推理代码显式选择 CPU 或 CUDA。可单独圈定皮肤，排除嘴唇、眼睛、头发及衣物。 | 需合适的人脸裁切、映射回原图；遮挡和多人必须另验。CelebAMask-HQ 照片限非商业研究，代码 MIT 无法回答预训练权重授权。 | 必借鉴 |
| [csjliang/PPR10K](https://github.com/csjliang/PPR10K) · [依据](https://github.com/csjliang/PPR10K/blob/master/README.md) | 363 | Python / 代码 Apache-2.0，数据另限 | 2025-01-14 | 商业人像系列调色基准：作者给出 11,161 张 RAW、1,681 组、人区蒙版及专家版本。可借鉴人区优先、同组风格一致的评价方法。 | 代码 Apache-2.0；原始数据仅供非商业研究。人区蒙版不能替代五官解析。 | 必借鉴 |
| [Davidcoach/RetouchGPT](https://github.com/Davidcoach/RetouchGPT) · [依据](https://github.com/Davidcoach/RetouchGPT/blob/main/README.md) | 209 | Python / MIT | 2026-04-01 | 文字描述瑕疵，融合图像与文本条件，以局部特征修改生成人像精修结果；可借鉴用户对具体问题的反馈。 | 输出涉及像素生成；无法据此证明毛孔保真、同一性或可还原为滑块。权重、模型依赖与 CPU 速度另验。 | 参考 |

**保肤色与保质感需要两张不同的检查图。** 一张显示皮肤、嘴唇、眼周、毛发与衣物的软选区，另一张在 100% 裁切下比较毛孔、细毛、眼睫和瑕疵的前后纹理。Kdenlive 文档解释了 YIQ 矢量示波器的肤色 I 线；它可以提示肤色偏向，暖光、冷光、彩妆、不同肤色需要保留差异。建议先固定显示变换，再在人脸皮肤区域查看色相分布和亮度；在 OkLab/OkLCh 或有明确定义的 HSL 里限制相对调整，把用户所说的“红润一点”落到可撤销的局部色度调整。不可直接把 I 线角度移植为另一色彩空间中的目标角度。[Kdenlive 的 I/Q 线说明](https://docs.kdenlive.org/en/tips_and_tricks/scopes/vectorscope_i_and_q_lines.html) · [解析类别与数据条款](https://github.com/switchablenorms/CelebAMask-HQ) · [PPR10K 作者论文](https://openaccess.thecvf.com/content/CVPR2021/papers/Liang_PPR10K_A_Large-Scale_Portrait_Photo_Retouching_Dataset_With_Human-Region_Mask_CVPR_2021_paper.pdf)

**磨皮和 Dodge & Burn 分两步。** darktable retouch 可在选定小波尺度上局部修复、克隆或模糊；RapidRAW 也有频率分离平滑。对应到现有工作台，可在低频层处理肤色斑驳，细尺度保留源纹理，对确需移除的单个瑕疵另存局部动作。鼻梁、颧骨和眼周的微塑形可用柔边加减曝光，记录笔触、半径、不透明度和局部 EV。若需求是改变脸型，则另属几何修改。检验时同时看不同肤色、混合光、多人遮挡及同一组片的一致性；原图有毛孔的区域应仍有可辨认的纹理。保留高频本身也会保留部分噪声和瑕疵，须结合局部样本审片。[darktable 按尺度修复](https://github.com/darktable-org/dtdocs/blob/master/content/module-reference/processing-modules/retouch.md) · [RapidRAW 精修变更记录](https://github.com/CyberTimon/RapidRAW) · [本地残差计算](../retouch_pipeline/stage0_baseline.py)

### 5. 小白交互、配方和可插拔修图 API

| 仓库与核验材料 | Stars | 主语言 / 许可证 | 最近推送 UTC | 定位与可借鉴机制 | 局限或踩坑点 | 借鉴等级 |
|---|---:|---|---|---|---|---|
| [storytold/lightcraft](https://github.com/storytold/lightcraft) · [依据](https://github.com/storytold/lightcraft/blob/main/README.md#built-for-agents) | 16,574 | Rust / 工作区 MIT 或 Apache-2.0 | 2026-11-30 | GUI 与 MCP 经过同一命令入口；一段滑块拖动或脚本连续修改能合为一步撤销；支持前后对比及分辨率无关参数。 | Rust 全栈；某些压缩相机格式使用嵌入 JPEG。移植前需区分桌面、Web 和实际传感器解码。 | 必借鉴 |
| [CyberTimon/RapidRAW](https://github.com/CyberTimon/RapidRAW) · [依据](https://github.com/CyberTimon/RapidRAW/blob/main/README.md) | 11,318 | TypeScript / AGPL-3.0 | 2026-11-30 | 轻量交互设计、悬停预览风格、可读历史、非破坏式侧车；前端 TypeScript，GPU 管线用于交互预览。 | AGPL。README 所述 RAW 解码 CPU 回退只覆盖一个阶段，2 GB 上全链路流畅度待测。 | 参考 |
| [CyberTimon/RapidRAW-AI-Connector](https://github.com/CyberTimon/RapidRAW-AI-Connector) · [依据](https://github.com/CyberTimon/RapidRAW-AI-Connector/blob/main/engine.py) | 46 | Python / Apache-2.0 | 2026-08-31 | 单独服务连接 ComfyUI。首轮缓存源图，后续传蒙版和指令，返回生成的局部补丁；执行器按任务查询结果。 | 首轮向连接器发送完整图；离机部署需另审授权、传输范围和缓存寿命。工作流节点与模型有独立依赖。 | 参考 |
| [CarVac/filmulator-gui](https://github.com/CarVac/filmulator-gui) · [依据](https://github.com/CarVac/filmulator-gui/blob/master/README.md#using-filmulator) | 780 | C++ / GPL-3.0-or-later | 2026-11-29 | 模拟胶片显影；少量滑块按管线先后排列，显影前后的小直方图可区分曝光输入与输出裁切。 | Qt 桌面流程；胶片感来自工艺模拟，局部专业精修仍需要其他操作。 | 参考 |

**小白操作的具体落点。** LUMEN 的 Auto 把测光结果写成普通滑块，预设有强度，一句微调产生可撤销的一步，并展示修改项；LightCraft 让 agent 和鼠标共用参数命令。可据此验证一条用户流程：自动建议“风光”，用户可改成“人像”；悬停看风格卡；首屏仅露亮度、冷暖、通透、风格强度等 3–5 项；一句“天空再通透点”高亮天空，前后分隔线和同步放大的边缘裁切让用户决定保留或撤销。3–5 项是本项目的交互假设，须让真实新手完成任务后验证。专业面板始终能展开查看实际参数、蒙版和版本。[LUMEN 交互](https://github.com/hety0211/lumen-raw#natural-language-editing) · [LightCraft 命令实现](https://github.com/storytold/lightcraft/blob/main/crates/engine/src/cmd/develop.rs) · [MCP 用法](https://github.com/storytold/lightcraft/blob/main/docs/mcp.md)

**远端修图与参数撤销。** 生成服务返回新像素时，保存一次生成的补丁、在源图中的坐标、色彩空间、透明度和蒙版，才能重放同一个结果。LUMEN 保存生成的补丁并允许隐藏或删除；RapidRAW Connector 的上游设计首轮缓存整图，再处理蒙版和提示。若产品承诺只发局部，需要选用不同传输契约。网络超时但远端仍在计算时，应先查既有任务状态，避免重复计费或出现两份不同结果。[LUMEN 局部补丁](https://github.com/hety0211/lumen-raw#ai-removal) · [Connector 执行器](https://github.com/CyberTimon/RapidRAW-AI-Connector/blob/main/engine.py) · [Connector 数据传输](https://github.com/CyberTimon/RapidRAW-AI-Connector)


## 三、跨项目共性与建议验证的工程链路

下表是供审计的候选链路，尚未选定后端，也未改动工作台。跨项目最值得保留的共性是：**原始素材有独立身份，参数和蒙版可追溯，每次向模型或用户展示的结果都来自实际渲染。**

| 环节 | 输入、输出与决策依据 |
|---|---|
| 1. 识别输入 | 区分传感器 RAW、线性 DNG、渲染后的 TIFF/JPEG 与仅有内嵌 JPEG 的回退路径；校正方向并保留相机和配置文件信息。JPEG 可继续编辑，UI 标注它的高光余量来源。 |
| 2. 显影与工作空间 | 解码、黑白电平、白平衡、适合 CFA 的解拜耳、高光重建、相机到工作色空间变换。记录解码器与参数；显式写明原色、白点、传递函数、参考白和裁切策略。宽色域与保留超白范围须分别验证。 |
| 3. 场景与局部作用域 | 同一张城市人像可能同时含天空、皮肤和商品；允许用户覆盖场景建议。风光用语义 × 明度软蒙版，人像优先保护五官与纹理，静物商业沿用同轴全幅光场及材质残差。混合场景记录每个动作的作用域。 |
| 4. 配方与渲染 | 一份版本化配方记录引擎及处理版本、绝对值或相对值、单位、蒙版、依赖的 LUT / 补丁、编辑历史。预览和原尺寸导出使用一致的操作顺序与颜色变换；半径用相对尺寸，边缘细化和锐化在原尺寸局部复查。 |
| 5. 两种 API 能力 | 决策接口接收用户指令、当前配方及可选预览，返回允许的动作、数值和目标选区；本机执行器校验并重渲染。像素接口接受用户授权的图像范围，返回带坐标和色彩说明的补丁。提供器故障时应可继续手动修改、撤销或导出既有配方。 |
| 6. 显示、复核与导出 | 明确选择 Sigmoid、Filmic 或经配置验证的 AgX 等输出路线，避免重复映射；创意 LUT 按其输入域放置。对比同视图、同曝光基准的图和同位置 100% 裁切；检查裁切、色域、光晕及肤色。SDR 的 sRGB / ICC 导出和真正的 HDR 显示或交付各自验收。 |

**配方需要能解释一次具体修改。** 例如“天空再通透点”应留下“天空蒙版第 2 版、局部去雾从 0.08 到 0.12、其他区域沿用上一版”的记录；这两个数值仅示意本地归一化量纲。模型第二次请求超时，用户仍能恢复上一版。重换渲染器后，同名滑块不保证同画面，应附迁移后的差异预览和忽略字段。这些可分别用实际工程中的动作验证、会话游标和旧处理版本做对照。[动作校验](https://github.com/storytold/lightcraft/blob/main/crates/engine/src/cmd/develop.rs) · [会话游标](https://github.com/joshua5201/mcp-photo-edit/blob/main/src/mcp_photo_edit/session.py) · [处理版本](https://github.com/hety0211/lumen-raw#color-and-process-versions)

## 四、交主规划师审计的决策点

| 优先审计的问题 | 当前证据与取舍 | 决策前需要的最小证据 |
|---|---|---|
| RAW 基线选 rawpy 还是外部显影器？ | 前者已在目标解释器解码一张 NEF，进程内对接容易；后者有更成熟的重建和调色模块，带来外部包与参数映射成本。 | 同一批包含 Bayer、X-Trans、DNG、单通道/全通道过曝的素材，记录首次截断位置、回退行为、颜色及耗时。用真实 RAW 与嵌入预览分别检查；在结果稳定前不承诺机型覆盖。 |
| 哪些东西可以随产品发？ | rawpy 的 MIT、LibRaw 的双许可、LightCraft 的工作区双许可各有边界。darktable / RawTherapee / ART 是 GPL 系；RapidRAW 是 AGPL。进程外调用、随包分发、修改组件、对外提供网络服务应分别审查。JarvisArt 有明确非生产限制；PPR10K、CelebAMask-HQ 的数据有独立限制。 | 按产品实际交付方式列出代码、原生库、模型权重、训练数据、相机配置与 LUT 的来源和条款；无法确认商用权的具体资源暂列待审。MIT 代码能否用，与权重能否一同分发，是两项决定。[LibRaw](https://github.com/LibRaw/LibRaw#licensing) · [LightCraft 清单](https://github.com/storytold/lightcraft/blob/main/Cargo.toml) · [PPR10K](https://github.com/csjliang/PPR10K) |
| 2 GB 显存与纯 CPU 能到什么体验？ | 24 MP 的一张 float32 RGB 缓冲约 288 MB（十进制），还需底图、残差、蒙版与临时量。它是容量估算；缓冲究竟位于系统内存还是显存取决于后端。本次未测性能。 | 在目标硬件分测冷启动和热预览、原尺寸导出、峰值系统内存及显存。比较缩略图语义、原图局部细化、分块导出；对跨块滤波检查重叠区接缝。由实际测值定预览时延与并发上限。 |
| 风光、人像能否达到专业可交付？ | 语义选区可能漏树枝、误选镜中倒影；整脸平滑可能消除质感。I 线、自动指标和模型自评都不足以作为单项门槛。 | 逆光枝叶/山脊/水面看边缘过冲；不同肤色、雀斑、睫毛、彩妆及混合光用同位置裁切盲评；同组人像看一致性。静物用现有纹理与同轴约束查回归。使用有权评审的样片。 |
| 模型能看到什么，付费在何处发生？ | 文本统计、缩略图、原图是不同披露范围；去掉 GPS 后，人脸和地标仍可识别。VLM 多轮按调用计费，生成修图可能还有按图/像素的费用。 | 上线前用具体供应商条款核对保留期、删除、地区及账单，实测每张照片平均/上限调用次数。用户应能选择本地、仅统计、发送预览或发送指定区域；对原图上传另行明确告知。 |
| 简化界面会不会削弱专业控制？ | Auto 可写回可见滑块，自然语言可产生单步撤销；同一配方可以为新手和专业用户展示不同详细程度。 | 新手能否仅凭首屏完成选风格、局部微调、比较和撤销；专业用户能否定位改动区域、恢复前一版并复现导出。记录实际失败在哪一步，再决定保留哪 3–5 个控制。 |

**审计结论。** 已有工程证据支持“本地可重放参数调色 + 可选视觉决策 + 单独保存像素补丁”的方向。对本项目而言，下一项会改变选型的证据是：在目标机器，用相同素材比较 rawpy 与外部显影器的高光、色域、预览耗时和原尺寸输出。本次结论止于候选取舍，没有对商业授权、2 GB 交互性能或专业画质作通过判定。

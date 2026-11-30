# pictune 一键调色：可复用模型、胶片库与暗房源码调研

**核验日期 2026-11-30。建议先批准 HuiZeng 官方 FiveK sRGB 权重的研究对照；如果目标是可分发的第一版，优先批准许可清楚的胶片 LUT 加成熟暗房显影。** 两条路线可以用同一组图比较。当前 V2 已有分区、纹理保护和 3D LUT 渲染，最值得替换的是决定“这张图该修成什么样”的默认配方。

### 拍板依据

1. **眼下的瓶颈在默认决策。** `smart_natural` 默认 75% 强度，仅给全局基础曝光 **+0.06 EV**（约 +4.25% 线性光）、对比系数 **0.03**、色度增量 **2.25%**；不选内置 LUT，`lut_id=None`。人像和风光另有空间调整，不能把整条 V2 说成只做五个乘法。但六套风格的基本表达只给曝光、冷暖、对比、色彩、光场五项，普通路径也缺少针对照片实际黑白点的闭环。[本地预设](../retouch_pipeline/presets.py#L15) · [默认配方](../retouch_pipeline/recipe.py#L9) · [运算处](../retouch_pipeline/studio_engine.py#L236)
2. **实机已经能跑专家风格模型。** 公开 FiveK 样片里，HuiZeng 的单图自适应 LUT 在 13 对中的 **11 对**比 V2 默认渲染更接近 Expert C。全组平均逐图 PSNR，V2 为 **18.38 dB**，模型为 **29.02 dB**。其中一张输入与目标完全相同，模型却明显改动；产品需要保留原图的选择，不能从“改动大”推断“更好看”。
3. **固定风格有更低成本的入口。** GlassMeter 提供作者明确按 CC BY 4.0 分享的 33³ 显示域 sRGB 表，可直接走 V2 已有 LUT 插槽。t3mujin 的 Gold 200 Hald 则是 144³，实机证实不能直接交给 pillow-lut。暗房预设的黑白点、橙色亮度、明暗分级及高光收尾在 C 节给出原始数值。

### 本机测试条件与读数

Windows 10 x64、CPython **3.13.14**、torch **2.6.0+cu118**、torchvision **0.21.0+cu118**、CPU 四个 PyTorch 线程、NVIDIA GeForce **MX150 2048 MiB**，驱动 517.48。权重按 CPU 映射加载。仅在系统临时目录读取上游素材和 wheel，使用本机已有库计算，三个 Python 包的 pip dry-run 通过。速度测试用 HuiZeng 仓的 `local_tone_mapping/a1509.jpg`（720×480）重采样；扩大原图用于测计算量。Stars 是核验日 GitHub API 快照，表中 B 为文件字节数；未核到的授权、尺寸或速度明确留缺。仓库默认分支及星数可随时间变动。[测试源图](https://github.com/HuiZeng/Image-Adaptive-3DLUT/blob/master/local_tone_mapping/a1509.jpg) · [GitHub 仓库元数据示例](https://api.github.com/repos/HuiZeng/Image-Adaptive-3DLUT)

| 权重与执行路径 | 尺寸 | CPU | MX150 | 计时与限制 |
|---|---:|---:|---:|---|
| HuiZeng 配对 sRGB 分类器 + 原三张基表 + Pillow 原尺寸 RGB8 查表 | 1280×853 | 58.2 ms | 35.3 ms | GPU 列只把分类器、表融合放在 GPU，查表仍在 CPU |
| 同上 | 6000×4000 | 777.3 ms | 809.1 ms | 24 MP，逐像素查表主导；换 GPU 没有改善这项读数 |
| NeurOp FiveK lite，原 PyTorch `NeurOP.forward` | 512×342 | 209 ms | 50 ms | 三步神经算子都跑，输出 RGB 和三项标量 |
| 同上 | 1280×853 | 1,904 ms | 260 ms | 实测完成；24 MP 未测，不外推 2 GB 全图性能 |

HuiZeng 测速的 256² Pillow 缩图预先准备，计时含 tensor 转换、预测、融合、必要的表回传和 Pillow 查表；一次热身、五次取中位数。NeurOp 计时含模型前向与读回标量，预先备好输入 tensor，一次热身、三次取中位数。两者都不含进程启动、模型加载、文件解码和导出编码。作者给的 4K 小于 2 ms 对应 Titan RTX，本机数字包括不同的渲染器。NeurOp 的标量由源码中的三个预测头顺序产生，同一像素的渲染虽用 1×1 卷积，整张照片的预测依赖全图统计。[HuiZeng 说明及实现](https://github.com/HuiZeng/Image-Adaptive-3DLUT) · [NeurOp 前向](https://github.com/amberwangyili/neurop/blob/main/codes_pytorch/models/networks.py)

**参考图对照。** 取 CURL 仓自带的全部 13 对 Adobe-DPE PNG，根据相同文件名匹配 input/output，后者在作者说明中为 ground truth。输入统一解成 8 位 RGB。V2 跑 `srgb_to_linear → classify → Frame → render(RecipeV2(), {})`。HuiZeng 跑原 `Classifier.eval()` 的内部双线性缩图、原始有符号系数与权重，融合后转为 Pillow 的颜色轴顺序，在原尺寸查表。以 [原扩展](https://github.com/HuiZeng/Image-Adaptive-3DLUT/blob/master/models.py#L295) 的 `1.0001/(dim−1)` 网格步长用 PyTorch 5D grid_sample 作独立数值对照，13 张最大差约 **0.53 个 8 位码值**；原始二进制扩展没有编译运行。PSNR 按显示域 sRGB 三通道 MSE、峰值 1 逐图计算。下表给出所有结果供复核。[样片与参考图](https://github.com/sjmoran/CURL/tree/master/adobe5k_dpe) · [CURL 的数据说明](https://github.com/sjmoran/CURL#datasets)

| 图号 | 原图 → 参考 dB | V2 → 参考 dB | HuiZeng → 参考 dB |
|---|---:|---:|---:|
| a2803 | 14.60 | 14.90 | 28.83 |
| a2917 | 15.83 | 15.88 | 30.76 |
| a3102 | 20.80 | 20.85 | 20.07 |
| a3232 | 22.57 | 21.89 | 31.33 |
| a4232 | 19.03 | 19.36 | 32.74 |
| a4522 | 14.05 | 13.89 | 27.80 |
| a4553 | 15.32 | 15.46 | 31.71 |
| a4714 | 19.08 | 17.11 | 32.48 |
| a4723 | 19.98 | 20.01 | 28.05 |
| a4774 | ∞，像素相同 | 37.76 | 22.80 |
| a4803 | 13.41 | 12.03 | 35.48 |
| a4857 | 12.16 | 12.22 | 26.86 |
| a4959 | 17.23 | 17.63 | 28.35 |

两项限制决定这些数字能支持什么：13 张属于同一公开数据集，本次没有排查与 HuiZeng 训练划分的交集，不能当成独立泛化成绩；PSNR 衡量与特定摄影师成片的像素接近程度，不能替代用户审美盲选。公布的是只跑单一默认配方的结果，并未让 V2 逐图手调。


## A　预训练模型，按输出物与本机可运行性选择

**权重与照片的授权要分开读。** 下面“代码 MIT/Apache”等均指项目文件注明的代码许可。除另有说明，未找到覆盖下游商用再分发的单独权重声明。FiveK 原站给图片两份研究许可，均限制为自有研究、禁止以商业获益为目的使用图片；文本的对象是图片，不能直接推出所有训练权重必然可商用或必然禁商用。PPR10K 的数据条款还明确提及 derived data。对闭源分发，已有自有照片和修图师授权时，可以复用许可清楚的架构自行训练；这和把作者 checkpoint 打进安装包是两个决定。[FiveK 原站](https://data.csail.mit.edu/graphics/fivek/) · [Adobe 条款](https://data.csail.mit.edu/graphics/fivek/legal/LicenseAdobe.txt) · [Adobe/MIT 条款](https://data.csail.mit.edu/graphics/fivek/legal/LicenseAdobeMIT.txt) · [PPR10K 条款](https://github.com/csjliang/PPR10K#terms-of-use)

| 候选及代码许可 | 实际能拿到的权重、输入与输出 | Windows 3.13 / CPU / 2 GB MX150 判断 |
|---|---|---|
| [HuiZeng/Image-Adaptive-3DLUT](https://github.com/HuiZeng/Image-Adaptive-3DLUT) · 958 ★ · Apache-2.0 | 配对 sRGB 的 [LUTs.pth 与 classifier.pth](https://github.com/HuiZeng/Image-Adaptive-3DLUT/tree/master/pretrained_models/sRGB) 分别 **1,294,452 + 1,083,261 B**。另有 XYZ、非配对版本。256×256 CNN 预测三个可为负的系数，相加得到 3×33×33×33 数组，一张表作用于整图；官方 demo 最后保存 RGB JPEG，可取出中间表。 | **CPU、MX150 分类器实测通过**，本机细节见前表。原三线性扩展有 PyTorch 旧接口；本次用标准查表替换，没有宣称原 setup 一键安装成功。可直接复用 [模型定义](https://github.com/HuiZeng/Image-Adaptive-3DLUT/blob/master/models.py#L209) 和 [融合公式](https://github.com/HuiZeng/Image-Adaptive-3DLUT/blob/master/demo_eval.py#L48)。 |
| [ImCharlesY/AdaInt](https://github.com/ImCharlesY/AdaInt) · 217 ★ · Apache-2.0 | [pretrained](https://github.com/ImCharlesY/AdaInt/tree/main/pretrained) 内 FiveK sRGB、XYZ 各 **2,486,206 B**，PPR10K A **47,149,268 B**。图像同时决定 LUT 与每轴非均匀采样节点，demo 输出像素。 | 不能把非均匀表裸写成标准均匀 `.cube`。有 CPU/CUDA 插值源码，仓内 wheel 是 CPython 3.7 Linux；[demo](https://github.com/ImCharlesY/AdaInt/blob/main/adaint/demo.py) 使用 CUDA、MMCV、MMEditing。需编译或重做等价取样，未在本机计时。 |
| [ImCharlesY/SepLUT](https://github.com/ImCharlesY/SepLUT) · 71 ★ · Apache-2.0 | [原始文件](https://github.com/ImCharlesY/SepLUT/tree/main/pretrained) FiveK sRGB 的 9/17/33 档分别 **195,774 / 486,462 / 1,652,670 B**；PPR10K A 两档约 45 MB。逐通道 1D LUT 后接跨通道 3D LUT，demo 输出 RGB。 | [demo](https://github.com/ImCharlesY/SepLUT/blob/main/seplut/demo.py) 有负设备号 CPU 路径；随附扩展 wheel 仍是 cp37 Linux。有 CPU/CUDA 源，须另建 Win 3.13 扩展或验证等价组合表。最小权重不等于最快接入。 |
| [Xian-Bei/CLUT](https://github.com/Xian-Bei/CLUT) · 141 ★ · 未核到明确主仓许可 | 请求给的 `fzh98/CLUT-Net`、`zzr-idam/LUT` 实查 404。作者仓 [FiveK](https://github.com/Xian-Bei/CLUT/tree/main/FiveK) 两个 CLUT-Net checkpoint **1,122,458 / 1,178,010 B**。系数、基表与两矩阵重构完整表；同仓 HashLUT 是另一实现。 | CLUT 依赖旧 trilinear 扩展，HashLUT 又依赖 tiny-cuda-nn。权重可定位，Windows 速度与发布许可未验证。 |
| [csjliang/PPR10K](https://github.com/csjliang/PPR10K) · 364 ★ · 代码 Apache-2.0 | [code_3DLUT/validation.py](https://github.com/csjliang/PPR10K/blob/master/code_3DLUT/validation.py) 与训练/分组一致性版本是实际人像基线。作者清单写 A/B/C 三版本合计 **12 个 PTH、268 MB**，README 旧模型文件夹实测 404；同页更新的[主目录](https://drive.google.com/drive/folders/1kB2OSAGy8uc0xUXaMKoPB0HMSc-rkrLW?usp=drive_link) 返回 200，实际列出 [pretrained_models.zip](https://drive.google.com/file/d/1OIxGfPGMTXB_j1zeos15ZzSMeTr56bAG/view)（云盘显示 249.3 MB）。验证入口用 ResNet18 预测五个基表系数。人像优先/组内一致性是训练目标；不能据此认为单表有像素掩模。 | 研究复现需旧扩展。此批记录的是整包大小，未把它当成单版本模型大小，未做全包推理。数据和派生数据条款使商用分发需另行落实。 |
| [amberwangyili/neurop](https://github.com/amberwangyili/neurop) · 63 ★ · MIT | 为 **ECCV 2022**。FiveK dark/lite 各 **117,433 B**，PPR A/B/C 各 **121,297 B**。[权重](https://github.com/amberwangyili/neurop/tree/main/pretrained_models) 与 [networks.py](https://github.com/amberwangyili/neurop/blob/main/codes_pytorch/models/networks.py) 可直接取。按源码记作 bc、ex、vb 的三个学习算子顺序预测标量，每步对前一步结果重新编码；返回 RGB 与三标量。这些无量纲标量不能直接当作 V2 的 EV。 | **FiveK lite 的原生 PyTorch forward 已在 CPU/MX150 实测**。没有机械地套用官方 CUDA 测试 YAML。三个控制是整图标量，模型内 1×1 卷积在整图执行，大图成本高于一次查表。独立 `render` 辅助函数源码有未初始化的 img，实测走 `forward`。 |
| [yuanming-hu/exposure](https://github.com/yuanming-hu/exposure) · 783 ★ · MIT | [filters.py](https://github.com/yuanming-hu/exposure/blob/master/filters.py) 定义曝光、gamma、白平衡、曲线、对比、饱和等。策略依次选滤镜与参数，支持可读操作序列。FiveK 已训练文件在 [独立子模块](https://github.com/yuanming-hu/exposure_models/tree/master/example/pretrained)，仅数据分片就 **102,741,192 B**；[v0.0.1](https://github.com/yuanming-hu/exposure_models/releases/tag/v0.0.1) 还有数据与测试输出。 | 上游是旧 TensorFlow、线性化 ProPhoto RGB。直接给普通 JPEG 或 PyTorch 环境均不匹配。主仓 MIT；子模块未见独立权重许可。 |
| [Vicky0522/RSFNet](https://github.com/Vicky0522/RSFNet) · 55 ★ · 根 LICENSE 为 GPL-3.0，README 另限学术非商业 | 给定 Wuziyi616 地址 404；作者实现为 **ICCV 2023**。[Hugging Face 权重](https://huggingface.co/Vicky0522/RSFNet-models/tree/main) 含 global/map/palette/saliency。FiveK map ZAS **64,569,318 B**，global ZAS **46,723,513 B**。以预测掩模加权局部滤镜；[renderer](https://github.com/Vicky0522/RSFNet/blob/HEAD/basicsr/archs/renderer_arch.py) 实现对比、饱和、色相、温度、lift/gamma/gain/shift 等。 | 有匹配 [推理配置](https://github.com/Vicky0522/RSFNet/blob/HEAD/options/infer/infer_rsfnet_map_fivek.yml)。外部分割、BasicSR 与模型各分支增加成本，2 GB 全分辨率速度未验。商业产品不采用这份存在冲突的授权；模型卡也未单列许可。 |
| [sjmoran/DeepLPF](https://github.com/sjmoran/DeepLPF) · 261 ★ · MIT | 作者当前发布的 Adobe-DPE [checkpoint](https://github.com/sjmoran/DeepLPF/tree/master/pretrained_models) **6,903,041 B**；recovered split **6,921,057 B**。RGB 输入，预测局部渐变、椭圆及多项式等参数滤镜，输出带空间变化的 RGB。上游注明重建划分与恢复的划分有别。 | [model.py](https://github.com/sjmoran/DeepLPF/blob/master/model.py) 和原权重可做局部滤镜对照。比小型 LUT 需要更多全图激活，2 GB / 秒级未验。 |
| [sjmoran/CURL](https://github.com/sjmoran/CURL) · 224 ★ · README 声明 BSD-3-Clause，API 未识别独立 License | [Adobe-DPE](https://github.com/sjmoran/CURL/tree/master/pretrained_models/adobe_dpe) 默认纯权重 **6,538,507 B**，含额外训练状态的文件 **19,621,647 B**。RGB 模型经骨干提特征，再以颜色空间曲线生成 RGB；参数曲线可以展示，不能当成一个标准单通道 LUT。 | [推理入口](https://github.com/sjmoran/CURL/blob/master/inference.py) 可做研究对照。没有对该模型作本机速度认定；下方观测用的是它提供的测试图片，未冒充 CURL 推理。 |
| [Jinwon-Ko/LUTFormer](https://github.com/Jinwon-Ko/LUTFormer) · 6 ★ · 未核到明确主仓许可 | [权重目录](https://github.com/Jinwon-Ko/LUTFormer/tree/main/LUTFormer_code/pretrained) 内 FiveK C retouch **1,293,449 B**，还有 PPR10K A/B/C 及独立 tone mapping checkpoint。 | 有预训练文件与 demo；未验证本机部署，授权也不足以列入分发首选。 |

`ys-koshelev/nima` 在 API 返回 404。可核的 [idealo/image-quality-assessment](https://github.com/idealo/image-quality-assessment) 为 2,240 ★、Apache-2.0，其 NIMA 路径预测审美/技术评分分布。即便拿到可用评分，也没有改图参数和输出图，所以不把它计成自动修图候选。

### 2024–2026 新仓复查

按本地日期取 **2024-01-01 至 2026-11-30** 的创建窗口。GitHub Repository Search 以 stars 降序，`FiveK in:readme "LUT"` 命中 69，`"photo enhancement" in:description` 命中 405，`"LUT prediction" in:readme FiveK` 命中 2。创建日不同于发表日，宽泛关键词还返回商业产品壳；以下为核过文件树的三个结果。[FiveK/LUT 搜索 API](https://api.github.com/search/repositories?q=FiveK+in%3Areadme+%22LUT%22+created%3A2024-01-01..2026-11-30&sort=stars&order=desc) · [宽口径搜索 API](https://api.github.com/search/repositories?q=%22photo+enhancement%22+in%3Adescription+created%3A2024-01-01..2026-11-30&sort=stars&order=desc)

| 项目 | 直接工件及局限 |
|---|---|
| [LUTwithBGrid](https://github.com/WontaeaeKim/LUTwithBGrid) · 60 ★，Apache-2.0 | ECCV 2024，双边网格使不同位置的同色像素可有不同输出。FiveK_sRGB **1,865,666 B**，PPR A/B/C 各 **46,539,461 B**。需编译 LUT 与 bilateral slicing 两个扩展；本机未计时。[权重](https://github.com/WontaeaeKim/LUTwithBGrid/tree/HEAD/pretrained) |
| [ICELUT](https://github.com/Stephen0808/ICELUT) · 50 ★，未核到明确主仓许可 | 部署目录直接含四份 `.npy`，Basis_lut、Model_lsb_fp32、Model_msb_fp32、classifier_int8 合计 **584,395 B**。作者提供 CPU/CUDA 扩展说明，安装仍涉及编译；没有证据可将论文速度挪到 MX150。[工件](https://github.com/Stephen0808/ICELUT/tree/HEAD/ICELUT) |
| [SVDLUT](https://github.com/WontaeaeKim/SVDLUT) · 42 ★，Apache-2.0 | 分解空间 LUT；FiveK sRGB **654,444 B**，人像 A **45,269,018 B**。有 demo，依赖自定义 bilateral_slicing_LUTTransform；研究对照的体积优势明确，Win cp313 原生安装与实际速度仍待验。[权重](https://github.com/WontaeaeKim/SVDLUT/tree/HEAD/pretrained) |

## B　胶片、电影 LUT 与暗房预设的来源

| 库及许可 | 能直接取什么 | 输入、可复用性及实测 |
|---|---|---|
| [GlassMeter Film Looks](https://github.com/TrondW/glassmeter-film-looks) · 1 ★ · 作者对整仓明确 CC BY 4.0 | 30 种胶片风格；[33³ sRGB CUBE](https://github.com/TrondW/glassmeter-film-looks/tree/main/luts/cube-srgb-33)、Lightroom/Camera Raw `.xmp` profiles、`profiles/film-stocks.json`。[v1.0.0](https://github.com/TrondW/glassmeter-film-looks/releases/tag/v1.0.0) 的 CUBE ZIP 为 7,521,485 B。 | **首选验证素材。** 明确面向正常曝光的显示域 sRGB，实测 [Gold 200](https://github.com/TrondW/glassmeter-film-looks/blob/main/luts/cube-srgb-33/kodak-gold-200.cube) 可被本机 pillow-lut 读取并应用。另有 Portra 400、Ektar 100、Velvia、Provia、CineStill。作者按各胶片特性设计曲线；未宣称为胶片厂测量数据。保留署名、许可及改动说明可用于商用。粒子与光晕需另作空间处理。 |
| [RawTherapee Film Simulation Collection](https://rawpedia.pixls.us/film_simulation/) · 官方文档无 GitHub 星数；[镜像 cedeber/hald-clut](https://github.com/cedeber/hald-clut) 341 ★ | 镜像根 GPL-3.0；指定 [Film Simulation 子包说明](https://github.com/cedeber/hald-clut/blob/master/HaldCLUT/Film%20Simulation/README.txt) 明载 **CC BY-SA 4.0**、版本 2015-09-20、作者和商标说明。PNG 通常为 8-bit sRGB，例外以文件名为准。可定位 Kodak Portra 400、Ektar 等。 | 逐资产保留来源、署名；再分发修改过的 LUT 关注相同方式共享。该许可不可外推到相邻的 Fuji XTrans III 等目录。Hald 的正方形 PNG 储存三维表，必须解包后按三维颜色插值。不同素材尺寸要逐表读。 |
| [t3mujinpack](https://github.com/t3mujin/t3mujinpack) · 1,100 ★ · 根 [MIT](https://github.com/t3mujin/t3mujinpack/blob/master/LICENSE.txt) | João Almeida 手工调的 darktable 样式，彩色以 Lab 曲线为主，黑白还用通道混合器。[v0.6.0](https://github.com/t3mujin/t3mujinpack/releases/tag/v0.6.0) 有 flat 和 one-level ZIP；[仓内 Hald PNG](https://github.com/t3mujin/t3mujinpack/tree/master/haldcluts) 为另一载体。Gold 200、Portra、Velvia、Provia；CineStill 800T 的 `.dtstyle` 实读到 `tonecurve` 与序列化模块参数。 | 作者建议先中性 WB/曝光，再套样式。Windows 可用 darktable 导入 `.dtstyle`；旧模块版本须实际试渲。Gold 200 PNG 实为 1728²、Hald level 12，pillow-lut 1.1.0 无法直接加载；可用下文实测的 colour 重采样。 |
| [cschmertz/rawtherapee-film-looks](https://github.com/cschmertz/rawtherapee-film-looks) · 2 ★ · 未见整仓明确分发许可 | 真正的 [Cinema Film 02 - Classic.pp3](https://github.com/cschmertz/rawtherapee-film-looks/blob/main/cinema/rawtherapee/Cinema%20Film%2002%20-%20Classic.pp3)：补偿 −0.25 EV、对比 6、饱和 −8、直方图匹配、四点曲线、阴影 12、Pastels +8/Saturated −8、ProtectSkins=true。另有 Classic Chrome 模板。 | 可审阅 `.pp3` 做设置研究。仓库明确让使用者另取部分 Fuji CLUT。RawTherapee CLI 直接解释 `.pp3`；外部 CLUT 路径也必须存在。 |
| [Blender AgX / OCIO](https://github.com/blender/blender/blob/main/release/datafiles/colormanagement/config.ocio) · Blender 22,825 ★ | 经 `config.ocio` 指定 scene_linear=Linear Rec.709、显示/视图及 `AgX_Base_sRGB.cube` 的 tetrahedral 插值。配置注释指 [EaryChow/AgX](https://github.com/EaryChow/AgX)（152 ★），其仓未识别独立许可。Blender 整体按 GPL 分发，当前配置引用的 `ocio-license.txt` 未在本次检索中定位。 | 可通过完整 OCIO 配置研究场景到显示变换；不能只抽一个内部 cube 当 JPEG 创意滤镜。独立打包该 LUT 的资产许可、本机 OCIO 运行速度均未确认。[Blender 许可](https://www.blender.org/about/license/) |
| [OpenDRT](https://github.com/jedypod/open-display-transform) · 553 ★ · 根 GPL-3.0，DCTL 文件头也注明 GPLv3 | [OpenDRT.dctl 和说明](https://github.com/jedypod/open-display-transform/tree/main/display-transforms/opendrt) 为 Resolve/Nuke 提供画面形成与显示变换，带 look 参数。 | 在 Resolve/Nuke 等宿主中验证，非 Python wheel。作为 RAW 显示变换候选，同一输出不再叠一层同类显示变换。未在 MX150 实测宿主性能。 |

**富士命名要落实到文件。** [XTrans III 目录](https://github.com/cedeber/hald-clut/tree/master/HaldCLUT/Fujifilm%20XTrans%20III) 有 Classic Chrome；不能把该目录的命名说成 RawTherapee 官方 CC BY-SA 子包的一部分。另有作者明确标成 *approximation* 的 [Classic Negative Capture One 配方](https://github.com/rafaelfrancisco-dev/capture-one-film-simulations)，它没有给上述几个库补上一张官方 Classic Neg Hald。当前证据可区分实存的风格文件、作者对胶片的模拟和原厂标定；本轮未核到可据以宣称“官方 Classic Neg、可随软件分发”的 Hald 资产。

## C　从实际调用顺序看，颜色在哪里发生变化

| 本地位置与现状 | LUMEN RAW | LightCraft | darktable | 对 pictune 的直接含义 |
|---|---|---|---|---|
| [raw_io.py 27–61](../retouch_pipeline/raw_io.py#L27) RAW 用相机 WB、AHD、线性 sRGB、16 位，减曝光解码后还原余量。JPEG 经已有输入解码 | 可用原始线性图与相机预览的亮度分布拟合相机基线 | scene-linear 工作段，Auto 的亮度统计使用 Rec.2020 系数 | 输入色彩配置、曝光、分区处理在输出变换之前 | RAW 先确定可重复的中性显影；FiveK sRGB 权重接其匹配的显示编码输入。已显影 JPEG 单独走，避免第二次自动显影 |
| [recipe.py 9–38](../retouch_pipeline/recipe.py#L9)、[studio_engine.py 208–239](../retouch_pipeline/studio_engine.py#L208) 默认强度 75%，分类后分人像、风光及商业，通用曝光来自配方与空间光场 | 320 像素代理测量，预测十项控制所需的结果并回代求曝光 | 按照片实测对数平均亮度求曝光，其余 Auto 多项为固定值 | 曝光、低频亮度掩模和像素颜色可以独立调整 | 优先复用一个有输入分布和目标风格的 Auto；给每张图留下自动曝光、黑白点或模型所选 LUT 的记录 |
| [studio_engine.py 216–232](../retouch_pipeline/studio_engine.py#L216) 已有皮肤、天空、水面和绿植掩模，户外人像保护脸部。风光强度仅在电影风光预设取全量，其余乘 0.38 | 显影、全局 tone、空间细节、全局色彩后可叠局部调整 | 去雾、局部明暗、texture/clarity 依赖邻域；后续有颜色混合器 | toneequal 在保边亮度掩模上算 EV 增益，同色天空和皮肤可得不同调整 | 保留当前分区能力。全局 LUT 无法独立提亮同色的阴影人脸，同时压暗同色背景 |
| [studio_engine.py 236–243](../retouch_pipeline/studio_engine.py#L236) 温度用红蓝指数增益；对比度以 0.18 枢轴算亮度增益；全局色彩是同一系数乘 RGB 与亮度的差。普通路径的 clarity 也进入该对比度系数 | 显式分 highlights/shadows/whites/blacks；八个 HSL 色区、RGB 曲线、分调色轮 | OkLCh 混色和明暗调色，可单独处理橙色的亮度和蓝色的饱和度 | colorbalancergb 先分亮度区，再处理色度、感知饱和度与亮度；按色域约束 | 人像优先采用橙色适度减饱和并提亮的成熟配方；风光用蓝色明度和局部对比。单加全局饱和度会连脸与高光一起改变 |
| [color.py 132–147](../retouch_pipeline/color.py#L132)、[studio_engine.py 244–254](../retouch_pipeline/studio_engine.py#L244) 显示曲线对最大 RGB 通道计算肩部并按比例缩放；可选显示域 LUT，之后有肤色保护和纹理回填 | 全局色彩 → 蒙版 → 创意 LUT → 暗角/颗粒 → 裁切 | 输出色域映射、编码、显示曲线和收尾；film 管线另有选项 | sigmoid 使中灰对比、曲线偏斜、目标黑白、色相保护分别有定义 | 明确把显示变换与胶片风格分成两步，只做一次场景到显示转换；颗粒、光晕、局部清晰度需空间算子 |
| [studio_engine.py 142–205](../retouch_pipeline/studio_engine.py#L142)、[349–364](../retouch_pipeline/studio_engine.py#L349) 普通大图先在 512 边长估计参考与调整的逐通道比值，再放大到原分辨率，LUT 在原分辨率应用；预览长边 1280。商业审核另走完整路径 | 缓存、分区渲染和裁切有上下文 | 邻域处理需留边，点变换可以缓存 | 模块按各自色域与 ROI 运行 | 每图预测参数或表一次，在原图逐像素查表。复用当前预览缓存、母版导出和商业审核。8 位 Pillow 预览不能直接充作 16 位 TIFF 的母版 |

### LUMEN RAW：直接复用测量与配方，有数据支持的自动曝光

**309 ★，主项目 MIT。** 预设注册在 `lumen/model.py::builtin_presets`；`lumen/presets.py` 主要负责列表和导入。正式发布有 Windows 安装包与便携 ZIP。核到的 CPU 非融合路径依次执行镜头校正、基础显影/白平衡、全局明暗、空间细节、全局颜色、局部蒙版、LUT、收尾。v2 先在线性域作白平衡/曝光，用平滑后的对数亮度控制局部阴影和高光，黑白点保留全局曲线，再用亮度驱动相机曲线，在固定 OkLab 明度与色相下映射色域。后段先执行曲线，再在一次 OkLCh 处理中完成饱和度、混色及分级。[tone.py](https://github.com/hety0211/lumen-raw/blob/main/lumen/tone.py)第三方 AI 模型另有各自许可。[仓库](https://github.com/hety0211/lumen-raw) · [process](https://github.com/hety0211/lumen-raw/blob/main/lumen/engine.py#L1222) · [color_stage 两个分支](https://github.com/hety0211/lumen-raw/blob/main/lumen/engine.py#L947) · [相机基线](https://github.com/hety0211/lumen-raw/blob/main/lumen/develop.py#L96) · [Windows v2.3.2](https://github.com/hety0211/lumen-raw/releases/tag/v2.3.2)

Auto 的 JSON 标明 200 张训练照片、2026-11-02，未见它据此声称训练于 FiveK。拟合路径将特征标准化、限制到 ±6，再对每项目标执行线性预测；曝光由真实渲染结果的中位数反解。模型允许目标中位数 0.04–0.8、对比 −30…40、高光 −80…30、阴影 −30…70、黑白点各 −40…40、鲜艳度 −20…50、饱和 −30…30。后备规则则从分位数和剪裁率取值，如高光最多 −55、阴影最多 +35、白点 −30…40、黑点 ±25，黑白点重复测两次。最有价值的是在**渲染之后再测一次**；移植十个系数而换掉它的曲线，会改变预测目标的意义。[自动调整](https://github.com/hety0211/lumen-raw/blob/main/lumen/auto_adjust.py#L271) · [实际模型](https://github.com/hety0211/lumen-raw/blob/main/assets/auto-adjust-model.json) · [训练入口](https://github.com/hety0211/lumen-raw/blob/main/tools/train_auto_adjust.py)

| 内置风格 | 真实设置（该引擎的滑块单位；EV、色相角与曲线坐标分别标明） |
|---|---|
| 自然风光 | 阴影 +20、高光 −25、鲜艳度 +12、纹理 +15、去雾 +8。五项已足够表达意图 |
| 柔和人像 | 曝光 +0.15 EV、对比 −6、高光 −20、阴影 +15、纹理 −15、清晰度 −8、鲜艳度 +6、温度 +5；高光轮 40°/8；红饱和 −5、橙饱和 −8/亮度 +12、黄亮度 +5 |
| 复古胶片 | 对比 −8、高光 −25、阴影 +12、白 −10、黑 +15、饱和 −15、温度 +10；阴影 200°/10、高光 42°/16；颗粒 22、尺寸 35、暗角 −12；曲线点 (0,.08)、(.3,.3)、(.7,.72)、(1,.93) |
| 青橙电影 | 对比 +14、高光 −30、阴影 +10、饱和 −6、鲜艳度 +10；阴影 195°/22、高光 35°/18、平衡 −10、暗角 −10；绿 H/S +40/−35、黄 −20/−20，橙 −5/+8 |

这些数值属于 LUMEN 的实现，适合通过原引擎或其原配方解释器对照。直接把“高光 −25”写进 pictune 的曝光 EV 会失真。[预设原文件](https://github.com/hety0211/lumen-raw/blob/main/lumen/model.py#L555)

### LightCraft：沿 Rust 调用追到真正计算 Auto 的依赖

**16,577 ★；工作区以 MIT 或 Apache-2.0 双许可声明为准。** develop crate 负责配方，pipeline 把 Auto 转给 `craft_develop`，该依赖由根 Cargo.toml 固定版本。scene-linear 段依次处理白平衡/曝光、去雾、局部明暗和细节；接着亮度色调映射与亮部去饱和，再作 OkLCh 颜色混合、分级和输出色域映射。显示编码后还有参数曲线/点曲线、暗角、颗粒。Rust 可作为进程后端或工程依赖，Python 3.13 不能直接 import Rust crate；此机未运行 LightCraft CLI。[工作区](https://github.com/storytold/lightcraft/blob/main/Cargo.toml) · [管线](https://github.com/storytold/lightcraft/blob/main/crates/pipeline/src/lib.rs#L7) · [收尾实现](https://github.com/storytold/lightcraft/blob/main/crates/pipeline/src/finish.rs) · [Auto 委托](https://github.com/storytold/lightcraft/blob/main/crates/pipeline/src/auto.rs#L20) · [发布](https://github.com/storytold/lightcraft/releases/tag/v0.22.0)

底层 Auto 用白平衡后的场景对数平均亮度，相对中灰的 EV 记作 m。曝光是 `clamp(−0.58 − 0.41m, −2, +3)`，四舍五入至 0.01 EV。其余实际设定为对比 +68、高光 −66、阴影 +52、鲜艳度 +30、黑白点与饱和度 0。这段代码解释了为什么看起来比 V2 强，也给出了局限：固定配方的幅度按上游自己的滑块与相机样本标定。独立 Auto WB 用中间调、低色度像素加权。[craft-libs 的 Auto](https://github.com/storytold/craft-libs/blob/HEAD/crates/develop/src/auto.rs#L81)

实际 `Crisp Landscape` 高光 −45、阴影 +30、对比 +12、清晰度 +22、去雾 +12、纹理 +15、鲜艳度 +25；`Soft Skin` 纹理 −25、清晰度 −10、对比 −5、阴影 +15、橙色饱和 −8/亮度 +10；`Cinematic` 是曲线阴影 +20/高光 −10、阴影轮 190°/25、高光轮 30°/18、对比 +15、暗角 −20。风光和人像对纹理的调整方向相反。[预设注册源码](https://github.com/storytold/lightcraft/blob/main/crates/engine/src/presets.rs#L321)

### darktable：以背光肤色和亮色高光为例

**13,534 ★，GPL-3.0 系列；可执行文件可在 Windows 独立调用。** 默认顺序表里可查到 `colorin → exposure → toneequal → … → colorbalancergb → … → sigmoid → … → colorout`。这是启用相应模块时的相对顺序，历史栈、工作流和模块开关决定实际执行内容。[顺序表](https://github.com/darktable-org/darktable/blob/master/src/common/iop_order.c#L569) · [仓库及许可](https://github.com/darktable-org/darktable)

- **分区提亮。** toneequal 用亮度估计和可选保边滤波生成曝光掩模，在 −8…0 EV 的九个控制点拟合增益曲线，再把依亮度求出的增益乘回像素。逆光人像蒙版预设 feathering 10、迭代 3；EIGF 强压缩为参数 0.65、feathering 20，GF 强压缩可用 500。这些是模块参数，0.65 并非“全图提高 0.65 EV”。[toneequal.c](https://github.com/darktable-org/darktable/blob/master/src/iop/toneequal.c#L483)
- **把肤色与亮部的色彩分开。** 四路作用域为全局、阴影、中间调、高光。vibrance 的色度项用 `v × (1 − C^|v|)` 调节；感知饱和度与 chroma 独立。natural skin 预设在 DT UCS 路径用全局饱和 +0.20、阴影 +0.30、中间 0、高光 −0.50；standard 是 +0.20/+0.25/0/−0.25。暖色皮肤亮部少加色的设计可以直接解释，实际美感仍需看图。[预设](https://github.com/darktable-org/darktable/blob/master/src/iop/colorbalancergb.c#L526) · [色度与增益](https://github.com/darktable-org/darktable/blob/master/src/iop/colorbalancergb.c#L706)
- **控制高光走向。** sigmoid 的默认中灰对比 1.5、偏斜 0、目标白 100、目标黑 0.0152、逐通道模式保色相 100%。neutral gray 用 1.22/+0.65，ACES 100-nit like 用 1.6/−0.2。核心按 film_response=(fog+clamped_input)^film_power、output=magnitude×[film_response/(paper_exp+film_response)]^paper_power 计算，其中 paper_power=5^(−skew)；逐通道曲线之后还有按通道排序保色相和能量的步骤。[曲线实现](https://github.com/darktable-org/darktable/blob/master/src/iop/sigmoid.c#L329) V2 的最大通道肩部可以保持 RGB 比例，却没有这套高光色度和输出目标控制。[sigmoid 参数](https://github.com/darktable-org/darktable/blob/master/src/iop/sigmoid.c#L59) · [预设](https://github.com/darktable-org/darktable/blob/master/src/iop/sigmoid.c#L270) · [保色相处理](https://github.com/darktable-org/darktable/blob/master/src/iop/sigmoid.c#L708)

## D　Python 轮子与 CLI，测试到哪一步

| 包或程序 | 可用性、用法及边界 |
|---|---|
| [homm/pillow-lut-tools](https://github.com/homm/pillow-lut-tools) · 58 ★ · MIT | PyPI 包名 [pillow-lut 1.1.0](https://pypi.org/project/pillow-lut/1.1.0/)，`py3-none-any`，依赖 Pillow≥5.2。导入名 `pillow_lut`，`load_cube_file(str(path))` 后 `RGB_image.filter(lut)`，CPU 实测成功。源码 [loaders.py](https://github.com/homm/pillow-lut-tools/blob/HEAD/pillow_lut/loaders.py#L81) 只认 level 2–8（图边长 8–512，LUT 边长 4–64），按 255 归一。`load_cube_file` 拒绝 1D，未解释 DOMAIN_MIN/MAX；当前 pictune 的 [CubeLUT](../retouch_pipeline/color.py#L150) 已解析输入域。保留高位深路径及非单位域兼容性。 |
| [colour-science/colour](https://github.com/colour-science/colour) · 2,705 ★ · BSD-3-Clause | [colour-science 0.4.7](https://pypi.org/project/colour-science/0.4.7/) 要求 Python ≥3.11、<3.15，NumPy ≥2、<3。临时 wheel 中 `colour.sRGB_to_XYZ` 及 `colour.LUT3D.apply` 均实测。适合色温、矩阵、色彩空间与浮点 LUT 的参考计算，也能离线重采样大表；不替你判断某张照片应修成什么样。 |
| [hahnec/color-matcher](https://github.com/hahnec/color-matcher) · 716 ★ · GPL-3.0 | [color-matcher 0.6.0](https://pypi.org/project/color-matcher/0.6.0/) 提供通用 wheel；`ColorMatcher().transfer(src=…, ref=…, method=…)`。同一 512×342 样图配翻转并变暗的参考图，本机 CPU：MKL **0.337 s**、HM-MVGD-HM **0.216 s**，输出均有限。Reinhard **0.060 s** 但参考含纯黑时产生 log10(0) 与非有限结果；限制源与参考的测试输入最小值为 1/255 后结果有限。此例检验计算，不代表对电影帧迁色的美观度。基于颜色统计，场景分布和肤色面积差异会改变结果；适合用户显式选参考、调混合强度。 |
| [darktable-cli](https://github.com/darktable-org/darktable) · 13,534 ★ · GPL-3.0 | [5.6.2 Release](https://github.com/darktable-org/darktable/releases/tag/release-5.6.2) 实有 `darktable-5.6.2-win64.exe`。可用 `darktable-cli input.dng edits.xmp output.tif`，或调用已导入的具名 style；`.dtstyle` 不能直接当成每图 XMP。独立进程不绑定 Python ABI。适于场景线性、高位深母版与可追溯历史栈，交互需考虑启动成本与 style 数据库。[CLI 参数](https://docs.darktable.org/usermanual/development/en/special-topics/program-invocation/darktable-cli/) |
| [rawtherapee-cli](https://github.com/RawTherapee/RawTherapee) · 4,317 ★ · GPL-3.0 | [5.13 Release](https://github.com/RawTherapee/RawTherapee/releases/tag/5.13) 实有 Win64 x86_64 的 EXE 与 ZIP。`rawtherapee-cli -o output.tif -p look.pp3 -t -b16 -c input.dng`，输入参数放末尾。官方 [Auto-Matched Curve - ISO Low.pp3](https://github.com/RawTherapee/RawTherapee/blob/dev/rtdata/profiles/Auto-Matched%20Curve%20-%20ISO%20Low.pp3) 启用 HistogramMatching、高光恢复、镜头校正和 DCP look table。CPU 独立进程适合 RAW 批量与 Hald 参考渲染，本机未量到 CLI 耗时。[参数](https://rawpedia.pixls.us/command-line_options/) |
| [G'MIC CLI](https://github.com/GreycLab/gmic) · 243 ★ · [CeCILL / CeCILL-C](https://github.com/GreycLab/gmic/blob/master/COPYING) 分组件 | 官方 [下载页](https://gmic.eu/download.html) 有 Windows 版本；适合用独立命令处理显示域图像及滤镜，不能从框架许可推断所有社区滤镜与额外 LUT 的许可。可作为特效或 Hald 对照，不作为本次首选 RAW 色管引擎。 |

**实测 12 级 Hald 的转换误差。** 对 t3mujin 的 Gold 200，原 PNG 展开为 144³ RGB 表，用 `colour.LUT3D.apply` 在 33³ 规则格点重新取样，再交给 Pillow。与直接用原 144³ 表计算的结果比较，256×170 的样片按每通道 8 位码值计，平均绝对差 **0.60**、P99 **2.28**、最大 **5.15**。适合做带误差说明的快速预览；精度敏感的母版可用原表分块计算。将 1728² PNG 直接当普通图片缩放会混合无关格点。三个 CLI 均不在本机 PATH，本轮确认的是发行文件和命令契约；未安装软件或把 CLI 耗时写成实测结果。

## 三条组合方案与审计决策

| 方案 | 处理顺序及直接复用物 | 适用目标与取舍 |
|---|---|---|
| **1　FiveK 自动底片 + 可选胶片** | 已显影 sRGB → HuiZeng 分类器预测 3 个系数 → 融合三张 33³ 基表 → 原尺寸查表；用户选风格才加第二张有明确输入域的 GlassMeter CUBE。两张显示域表可离线验证组合误差后缓存。原始 RAW 先用中性、可复现的显影映射得到匹配的 sRGB；不直接把线性值喂给 sRGB 权重。 | **研究首选。** 本机验证最充分、代理与母版共用每张图的表。模型没有空间选择性，现有人像保护可独立开关；上线前解决权重分发授权。提供原图与强度回退，防止对已精修照片重复增强。 |
| **2　不依赖研究权重的可分发风格库** | JPEG 保留原始色彩基线；RAW 用 RawTherapee CLI 和明确的 `.pp3` 得到中性母版 → 选 GlassMeter 33³ 或审核过权属的 t3mujin Hald → 保留纹理、导出。第一批只比较自然、Gold/Portra、Velvia 三类差异。想提供可调 Auto，可对照 LUMEN 的曝光闭环与对应 tone 引擎，并在自有已授权样片上校准。 | **交付首选。** 自带明确许可的 LUT，现有 CUBE 路径就能改变颜色关系。要接受“同一固定表不能识别每张图”，还需实测 RAW 与 JPEG 的基线、CLI 冷启动、宽色域/16 位母版。将上游 CLI 与授权文件一起分发时履行各自义务。 |
| **3　可解释的人像 / 参考图工作台** | 用户需要自动人像时，以 NeurOp 的三个值和三步结果作研究对照；需要分区风格时用 darktable 的 toneequal + colorbalancergb + sigmoid 预设和现有面部掩模。用户主动指定样片才启用 color-matcher，先用 MKL，显示迁色强度，对肤色单独混合。RSFNet 留作地区参数与掩模的研究对照。 | **专业模式备选。** 每一步可解释，参考图改变的是颜色统计，不能从一张截图恢复灯光、镜头、物体位置或空间颗粒。CPU 全图性能、参考图肤色偏移和 GPL/研究条款限制均高于方案 2。 |

**建议验收顺序。** 技术审计可直接认定两份模型的预览前向可运行。要决定“哪条真的好看”，用与 FiveK 无关、获得授权的实际照片，覆盖背光人像、绿色风光、夜景、已精修 JPEG 与有高光余量的 RAW。打乱展示顺序，给原图、V2、方案 1、方案 2 相同尺寸的预览；记录哪张愿意直接交付，以及被否决的具体原因。肤色、高光、局部光晕与原尺寸纹理分别检查，做同一配方的预览/16 位导出一致性核对。品牌滤镜与不同摄影师风格允许不同偏好，不预设一个统一分数。

本报告核对了 GitHub 的仓库元数据、文件树大小、原始源码、Release 附件，以及标出的 PyPI、数据集与作者权重页。TinyFish 另完成了一次补充深度检索；上表读数和有争议的许可以实际文件、本机结果为准。[补充检索记录](https://agent.tinyfish.ai/research/01a22b7f-1972-7dff-9f38-7462237d16bf)

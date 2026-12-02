# 尼康自动传图、云创配方与 pictune V3 双端架构调研

**审计日期：2026-12-02（北京时间）。建议先选 Windows/NAS 常驻接收 + pictune + 手机/桌面共用的 PWA。** 有内置 FTP 的机身可以边拍边入库；初代 Z6/Z7 保留 USB 或读卡器入口。外拍必须让手机离线直连相机时，再引入 Android 原生传输或 Flutter 客户端。三条方案共用照片库和配方库，选择移动端技术栈无须重做调色引擎。

| 决策 | 已取得的证据 | 对项目的含义 |
|---|---|---|
| 能否买一套软件覆盖所有 Z 机身自动传图？ | Z8、Z9、Zf、Z6III、Z50II 有官方内置 FTP 说明；初代 Z6/Z7 的 FTP 说明要求 WT-7。Airnef 有实时拉取代码，文档主要验证较早机身。 | 接入按机型、固件和网络模式启用。有线 USB 与读卡器分别保留。 |
| 能否把 pictune 风格放回相机？ | Flexible Color 有 MIT 读写库；13 个仓库样本对应的 26 个读写测试及 2 个边界测试均通过。另测 6 份外部配方，其中 2 份重写后字节变化；本项目一份 33³ 胶片 LUT 已拟合成可读回的 0310 文件。 | 支持读取、编辑、导出兼容参数。静态 LUT 可拟合；主体蒙版、修复、逐张 AI 决策和局部曝光继续由 pictune 渲染。 |
| 需要接管 Nikon Imaging Cloud 吗？ | 官方提供照片转存、配方登记/下发和固件服务；社区有个人账户照片单向下载器。当前公开证据没有给出可供自建服务任意推配方到机身的受支持接口。 | 自建原片库、配方同步和选片。官方云可并行使用；相机端配方以卡导入为基线。 |

## 1. 机身与传输方式

下表针对静态照片。**手册支持**表示尼康明示，**驱动收录**表示源码含该 USB 设备，**作者实测**须有上游单独说明。本次未连接实体相机。表中“云创”指官方云配方到机身，“卡导入”指 Flexible Color。二者须分别核验。

| 机身 | 自动上传原片的官方依据 | Flexible Color / 云创证据 | 选型 |
|---|---|---|---|
| Z6、Z7 初代 | 内置 Wi-Fi 可连电脑；FTP 经选配 WT-7。二代手册也把 FTP 列在 WT-7 章节。 | NX Studio 列有通用 NP3 格式资格；未查到初代支持 Flexible Color 的机型说明。 | USB/读卡优先；已有 WT-7 再评估 FTP。无线连电脑也可评估尼康 Wireless Transmitter Utility。 [初代手册](https://onlinemanual.nikonimglib.com/z7_z6/en/10_connections_02.html) · [二代手册](https://onlinemanual.nikonimglib.com/z7II_z6II/en/10_establishing_wireless_connections_04.html) |
| Z8 | 内置无线 FTP，支持自动选中新照片、NEF/JPEG 单传或双传、FTPS 根证书。 | C 3.00 增加 Flexible Color，可从卡导入。本次没有确认官方云配方直达。 | 影棚 FTPS；卡导入配方。 [FTP 选项](https://onlinemanual.nikonimglib.com/z8/en/nwm_connect_to_ftp_server_360.html) · [C 3.00](https://onlinemanual.nikonimglib.com/z8/en/fw300_general_387.html) |
| Z9 | 内置无线或机身以太网可传，FTPS 在 C 3.00 功能增补中列出。 | C 5.30 增加 Flexible Color 卡导入。本次没有确认官方云配方直达。 | 固定机位可走网线。配方需使用机身支持的 CFexpress Type B/XQD 卡及匹配读卡器。 [FTP 手册](https://onlinemanual.nikonimglib.com/z9/en/ftp_servers_connecting_via_ethernet_or_wlan_guid-8a3e348d-4920-d5e2-cc51-950eb2e82e08_56.html) · [FTPS 增补](https://onlinemanual.nikonimglib.com/z9/en/18_added_functions_300_23.html) · [固件及色彩功能](https://downloadcenter.nikonimglib.com/en/download/fw/607.html) |
| Zf | 内置 FTP，支持通过路由器连接；新固件提供掉线重连选项。 | C 2.00 新增官方云配方和 Flexible Color。 | FTPS + 卡导入，亦可保留官方云。 [FTP](https://onlinemanual.nikonimglib.com/zf/en/nwm_connect_to_ftp_server_328.html) · [固件目录](https://onlinemanual.nikonimglib.com/zf/en/) · [云配方菜单](https://onlinemanual.nikonimglib.com/zf/en/adding_cloud_picture_control_364.html) |
| Z6III | 内置无线可连 FTP，另支持 USB 转以太网适配器；有自动上传及 RAW+JPEG 设置。 | 官方列明同时支持 Flexible Color 和 Imaging Recipes。 | 适合同时验证自建 FTPS 和官方云体验。 [连接方式](https://onlinemanual.nikonimglib.com/z6III/en/making_the_connection_91.html) · [FTP 选项](https://onlinemanual.nikonimglib.com/z6III/en/nwm_connect_to_ftp_server_362.html) · [官方产品页](https://imaging.nikon.com/imaging/lineup/mirrorless/z6_3/) |
| Z50II | 内置 Wi-Fi 可当 AP 或经路由器连接 FTP，手册列有 FTPS、根证书和 PASV 故障排查。 | 手册区分云端下载与 NX Studio 导出后从卡导入。 | 外拍可用路由器或手机热点，先确认接收端实际可达。 [无线 FTP](https://onlinemanual.nikonimglib.com/z50II/en/25-04.html) · [故障排查](https://onlinemanual.nikonimglib.com/z50II/en/25-06.html) · [Picture Controls](https://onlinemanual.nikonimglib.com/z50II/en/18-07.html) |

**三种传输方式的实际代价**

1. **机身 FTP/FTPS 推送。** 开启自动上传并保留卡内原件。相机先写卡，再发送照片；Z8 手册明确视频须手选，可分别选择 NEF、JPEG 或两者。手机开热点只提供网络，接收端还需要能被相机访问的 FTP 服务、可达的数据端口和匹配的 TLS 配置。FTP 明文、FTPS 的 TLS 和 SFTP 的 SSH 是三种不同服务，按机身菜单配置。Z8 的重连、关机保存待传标记可恢复队列；手册没有保证每种服务器都从文件中断字节处续写。自动重连还会增加耗电。 [上传流程与断线处理](https://onlinemanual.nikonimglib.com/z8/en/uploading_pictures_94.html) · [Z8 FTP 选项](https://onlinemanual.nikonimglib.com/z8/en/nwm_connect_to_ftp_server_360.html)
2. **PTP/IP 客户端拉取。** Airnef 有命令/事件会话、历史记录、Nikon 事件和对象轮询两种实时下载策略。其相机表有 D750/D7200，D500 章节依赖官方 SnapBridge 激活 Wi-Fi。没有找到这份上游资料逐台验证题列七款 Z 机型。手机加入相机 AP、相机加入现有 Wi-Fi 的 STA、BLE 配对/唤醒是三个不同环节。能建立 TCP 会话不代表能在锁屏后唤醒机身。官方 SnapBridge 的 BLE 常连、自动缩图和经 Wi-Fi 获取原片，也不能作为第三方客户端已实现这些功能的证据。 [Airnef 下载和事件代码](https://github.com/horshack-dpreview/airnef/blob/main/airnefcmd.py#L3196) · [机身表与 SnapBridge 说明](https://github.com/horshack-dpreview/airnef/blob/main/docs/index.html) · [Nikon SnapBridge](https://imaging.nikon.com/imaging/lineup/software/snapbridge/)
3. **USB 连机与读卡。** Windows 可让系统 WPD/Shell 枚举机身，Linux/NAS 可用 libgphoto2。其 PTP 驱动列出 Z6、Z7、Z8、Z9、Zf、Z6 III、Z50_2；CLI 确有等待事件并下载的选项。这证明有 USB 驱动入口，仍需逐固件验证插线时可否继续拍摄、能否取得新文件事件、何时完整写卡。读卡器直接读文件系统，最适合批量补原片；拔卡结束本轮机内拍摄，无法提供同卡连续边拍边传。手机需核对卡型、接口、供电及系统文件选择器。 [设备表](https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/library.c#L1828) · [gphoto2 事件选项](https://github.com/gphoto/gphoto2/blob/master/gphoto2/main.c#L2071) · [iPhone 外置存储](https://support.apple.com/guide/iphone/external-storage-devices-iph95baac91f/ios) · [Android 文件选择器](https://developer.android.com/training/data-storage/shared/documents-files)

**手机直连的证据强弱。** 最接近目标的是 Flutter 项目 Zync：Dart 实现 PTP/IP 双连接，USB 接口走 Android 原生桥，一套应用包含浏览、传输、调色以及自定义 Picture Control 槽操作。作者明确将完整槽写入验证限定在 Z30，且 iOS 未充分验证；Z30 的槽操作不能外推为 Z8/Z9 的 Flexible Color 无线下发。Kotlin 的 NikonLink 确有按块保存和恢复逻辑，其 README 的多机型清单属于项目声明。Swift 的 PixelBridge 对 Z8、Z9、Zf、Z50II 和 Z6III 都明确标为未测。Nikon-Pull 则将 D5300 标为已验证，并明确排除只支持 SnapBridge 的机身。 [Zync Wi-Fi](https://github.com/sa1to-asuka/Zync/blob/main/lib/protocol/ptp_ip_client.dart) · [USB](https://github.com/sa1to-asuka/Zync/blob/main/lib/protocol/usb_ptp_transport.dart) · [槽写入判定](https://github.com/sa1to-asuka/Zync/blob/main/lib/protocol/nikon_driver.dart#L2977) · [NikonLink 下载器](https://github.com/AchooLuv/NikonLink/blob/main/app/src/main/java/com/achooluv/nikonlink/transfer/Downloader.kt) · [PixelBridge 实机表](https://github.com/Cooljoes/PixelBridge/blob/main/docs/compatibility.md) · [Nikon-Pull 实机表](https://github.com/noisetta/Nikon-Pull/blob/main/docs/COMPATIBILITY.md)

## 2. 色彩配方可以双向交换到什么程度

**先识别格式和基底。** NCP、NP2、NP3 是几代 Nikon Custom Picture Control 文件；尼康的 NX Studio 帮助单列了文件类型与兼容机型。扩展名相同仍可能有不同内部版本。社区源码分别处理传统 NCP、NP3 的 `0300` 与 Flexible Color 的 `0310`。导入应读取标识、版本、字段边界后选择解析器。仅凭文件名启用 Flexible Color，旧机型或旧格式会得到误导性的预览。Imaging Recipe 还可带示例照片、作者和拍摄信息，单个 NP3 只承载其中的 Picture Control。Android 上 FujiKon 的 Kotlin 解析器分别处理 NCP、NP2、NP3，另有 nikonpc 目录和下载客户端，可对照移动端交互与文件识别。 [手机解析](https://github.com/Leme34/FujiKon/blob/main/app/src/main/java/com/fujikon/app/ncp/PictureControlParser.kt) · [nikonpc 客户端](https://github.com/Leme34/FujiKon/blob/main/app/src/main/java/com/fujikon/app/nikonpc/NikonPcService.kt) [NX Studio 文件说明](https://www.nikonimglib.com/nxstdo/onlinehelp/en/copy_custom_picture_controls_50.html) · [Flexible Color 调整项](https://nikonimglib.com/nxstdo/onlinehelp/en/the_picture_controls_flexible_color_23.html) · [社区版本分支](https://github.com/tvgenious89/nikon-pc/blob/main/assets/js/core.js#L362) · [尼康对 Imaging Recipe 的定义](https://www.nikonusa.com/learn-and-explore/c/tips-and-techniques/understanding-what-nikon-imaging-cloud-can-do-for-you)

**可证实的读写。** `ssssota/nikon-flexible-color-picture-control` 的 TypeScript 解码器读取名称、锐化、中频锐化、清晰度、亮暗部、白黑场、饱和度、八个色相区的 Color Blender、三调色轮、曲线及注释。编码器从模板写回支持字段。它提供的是参数与二进制之间的映射，没有提供尼康色彩处理器。曲线模式与部分对比度字段有条件关系，解码器按已知布局取值；建议库中同时保留原始文件、解析后的字段和编辑版，未动的文件直接交还原件。 [解码器](https://github.com/ssssota/nikon-flexible-color-picture-control/blob/main/src/deserialize.ts#L65) · [编码器](https://github.com/ssssota/nikon-flexible-color-picture-control/blob/main/src/serialize.ts) · [样本测试](https://github.com/ssssota/nikon-flexible-color-picture-control/blob/main/test/samples.test.ts)

**本次本机验证。** 在工作区外使用源仓库的 `src/`、`samples/` 和 `test/`，以 Node.js 24.18.0 执行 `node --test test/samples.test.ts`；28 项通过、0 项失败。另将两个独立仓库的 6 个文件分别执行 `deserialize → serialize`，直接比较字节及重新解码的参数。结果如下。 [上游样本](https://github.com/ssssota/nikon-flexible-color-picture-control/tree/main/samples) · [GR 配方](https://github.com/yunmin311/nikon-np3-recipes) · [云创社区样本](https://github.com/Timor88/NikonNP3/tree/main/NP3)

| 外部样本 | 原始 → 导出字节数 | 观察 |
|---|---:|---|
| GRHDF_POSFILM、GRHDF_NEGFILM、GRHDF_BLEACH | 各 392 → 392 | 3/3 字节一致，均可读出名称与各自的饱和度设置。 |
| ClrMode_Teal0r_01b | 392 → 392 | 字节一致。 |
| 24Look 24Frames | 978 → 978 | 可读出 4 个曲线点；偏移 222、403 两处字节变化，重新解码的已知参数相同。 |
| AirGreen_Gunji | 978 → 978 | 可读出 8 个曲线点；偏移 222 一处字节变化，重新解码的已知参数相同。 |

**用 pictune 自带 LUT 验证了正向链路。** 取项目现有的 GlassMeter by Glass Works「Portra 400」33³ sRGB LUT，执行 YCX81 页面中实际提供的数值核心 `parseCube → fit → encodeNP3`，指定 sRGB 输入/输出、ZeroFC 基底。生成的候选数据为 **978 字节、0310、33 个记录、含曲线**，通过该工具的结构校验；另一套 ssssota 解码器读回名称 `PictuneTest`、饱和度 −13。实验在内存中完成，只证明这一份本地 LUT 能产生可解析的机内候选文件，显色还需按机身验收。 [本地输入 LUT](../retouch_pipeline/assets/film_luts/kodak-portra-400.cube) · [原资产署名](../retouch_pipeline/assets/film_luts/ATTRIBUTION.md) · [拟合实现](https://github.com/YCX81/lut-to-np3/blob/main/LUT-to-NP3.html#L3121) · [编码入口](https://github.com/YCX81/lut-to-np3/blob/main/LUT-to-NP3.html#L3835)

上述两份外部样本的字节差异是否影响尼康渲染，尚无 NX Studio 或实体机证据。这个结果足以决定数据模型应保留原件，也给跨软件对色提供了两份可复测的用例。

| 方向 | 可复用的做法 | 对用户可承诺的结果 |
|---|---|---|
| NP3 → 手机/网页 | 读出已知参数，显示可编辑的曲线、HSL 色区与三调色轮，在服务端代理图上应用同一版预览算法；以直出 JPEG 或 NX Studio 导出的参考图作并排对照。 | 可以预览、微调、再导出已支持参数。画面标为“近似预览”，记录输入、色彩空间、渲染器版本；不要在已经套同一配方的 JPEG 上再默认套一次。 |
| 静态 `.cube` → NP3 | YCX81 的单文件实现有 LUT 解析、输入空间选择、受限参数拟合、0310 序列化与校验。可用允许复用的库自己实现拟合，并单独核查所选胶片 LUT 授权。 | 可生成兼容机型候选文件。任意 RGB 网格、负片/Log 输入和不同相机基底不会自动变成相同机内效果。标注源 LUT 色彩空间、基准 Picture Control、拟合版本与误差。 [拟合代码](https://github.com/YCX81/lut-to-np3/blob/main/LUT-to-NP3.html#L3121) |
| pictune 照片配方 → NP3 | 选取全局且固定的曲线、颜色、分级等子集；列明哪些参数可以直接写、哪些是拟合，另存整份 pictune 配方。基于场景的自适应结果如需固定，只能固化针对所选场景的一版。 | 可做机内风格版。皮肤蒙版、逐像素修复、局部光效、AI 随内容而变的判断，以及锐化的具体空间响应无法装进通用三维色表。 [本地配方字段](../retouch_pipeline/recipe.py) · [本地引擎](../retouch_pipeline/studio_engine.py) |
| NP3 → CUBE / Lightroom | yunmin311 随 3 套风格分别提供 NP3、33³ sRGB CUBE 和 Lightroom XMP，作者列明空间处理等损失。NRLR 的 Python 源码既有 TLV 读取器，也有 LUT 打包、XMP profile 和 sidecar 写入；提供与 NX Studio 的画面对照。 | 同名跨端风格可以交付，精度取决于输入色域、RAW 基底和渲染器。区分 Lightroom 的调整预设、配置文件与指向配置文件的 sidecar。现有作品不能证明任意 XMP 双向无损转换。 [配方与限制](https://github.com/yunmin311/nikon-np3-recipes) · [NRLR 解析](https://github.com/b-z/Nikon-Recipes-to-LR-Profiles/blob/main/src/nikon_recipes_lr/np3.py) · [profile/sidecar 生成](https://github.com/b-z/Nikon-Recipes-to-LR-Profiles/blob/main/src/nikon_recipes_lr/profile.py) · [分发范围](https://github.com/b-z/Nikon-Recipes-to-LR-Profiles/blob/main/PROFILE_LICENSE.md) |
| 传统 NCP / 旧机型 | 传统基底、曲线和可表示的全局调整可用 NCP；社区编辑器有独立编解码路径，Horshack 提供 NCP 实例和曲线研究；导出界面应按机型开放相应格式。 | 老机型可交付经过验证的 NCP 风格或由 pictune 出成片。Flexible Color 八色区、三调色轮等缺乏等价旧字段，降级应另建版本并标明损失。 [NCP 编码](https://github.com/tvgenious89/nikon-pc/blob/main/assets/js/core.js#L326) · [NCP 样本](https://github.com/horshack-dpreview/NikonPictureControlsDev) |

**把配方带回机身。** 先在 NX Studio 从文件导入并试渲染，再按对应机型导出至已由相机格式化的备用卡。社区文件常用 `PICCON01.NP3` 等序号；尼康帮助列出卡根目录或 `NIKON/CUSTOMPC` 的文件读取规则。以 NX Studio 在该机型用卡实际写出的命名、目录及机身手册指定卡槽为准。相机通过“管理优化校准 / 载入保存”导入到空自定义槽，然后选定该槽拍摄。NEF 保留原始图像数据，JPEG/HEIF 提供机内已渲染结果。可将同一张 NEF、机内 JPEG、NX Studio 导出与 pictune 预览归到同一拍摄记录。 [官方导入导出规则](https://www.nikonimglib.com/nxstdo/onlinehelp/en/copy_custom_picture_controls_50.html) · [Z50II 操作菜单](https://onlinemanual.nikonimglib.com/z50II/en/18-07.html) · [Z9 卡导入](https://onlinemanual.nikonimglib.com/z9/en/adding_picture_control_361.html)

## 3. 官方云与自建服务的边界

尼康官方路径为：兼容相机关联 Nikon ID，经 Wi-Fi 上传照片，云端可把照片转送至已关联的外部存储，美国官方页面列有 Lightroom、Dropbox、Google Photos、OneDrive、Nikon Image Space 等；用户在官方云选择/保存 Imaging Recipe，然后在兼容机身菜单下载、注册。官方条款给照片中转设置最长 30 天的保存期。地区、机型和固件影响可用服务，本报告没有操作个人账户。 [美区转存对象](https://www.nikonusa.com/content/nikon-imaging-cloud) · [官方云功能](https://onlinemanual.nikonimglib.com/z6III/en/introduction_cloud_service_108.html) · [云照片保存条款](https://accounts.cld.nikon.com/termsofuse?serviceId=NIC) · [云配方到机身](https://onlinemanual.nikonimglib.com/zf/en/adding_cloud_picture_control_364.html)

| 社区证据 | 已有能力 | 复用边界 |
|---|---|---|
| Nikon Image Transfer Downloader | Python 客户端分页列出本人账户中转照片，下载器先写临时文件再更名。 | 可选的单向照片来源；上游明确标注接口非官方。未验证当天账户登录、接口现网成功或配方下发。 [列表源码](https://github.com/petrushy/nikon_image_transfer_downloader/blob/master/src/nikon_downloader/api.py) · [下载源码](https://github.com/petrushy/nikon_image_transfer_downloader/blob/master/src/nikon_downloader/downloader.py) |
| Nikon Imaging Cloud Recipes Local Viewer | 中国区社区项目，包含配方列表和详情文档、Node 服务和本地浏览页。可研究目录层及已有云配方的相机关联。 | 与照片下载器是不同数据通道。其源码可查询已有配方及“已添加”标记；本次没有在该项目找到修改机身配方槽或上传任意新 NP3 的实现。 [服务源码](https://github.com/zhangzining/Nikon-Imaging-Cloud-Recipes-Local-Viewer/blob/main/server.js) · [上游文档](https://github.com/zhangzining/Nikon-Imaging-Cloud-Recipes-Local-Viewer/tree/main/api) |
| NikonNP3 | README 描述 142 条目录资料，本次 GitHub 默认分支文件树实际含 **32 个 NP3 文件**。封面、元数据、可下载二进制是不同资产。 | 做用户自备配方的样本与目录参考。仓库未标明统一许可；发布相册封面或打包原配方需核对各自授权。 [目录及数据说明](https://github.com/Timor88/NikonNP3) |

检索官方用户手册、GitHub 的 Nikon Imaging Cloud、recipe、downloader、local viewer 等词及上述客户端，未找到面向一般开发者、有文档和支持承诺的云配方写入 API。可落地的“自建云创”是自己的原片收件箱、版本化配方库、预览与选片服务；联网时两端共享收藏、评分、调整与导出。机身消耗卡文件，云服务故障时本地拍摄、导入和调色仍能继续。移动通知可作为附加功能；前台页面可先通过事件流或轮询显示新缩略图。

## 4. CameraSync 与 pictune 的现状

**CameraSync 适合作为 Windows 采集端。** 默认分支的 `python_version/camera_sync_pro.py` 使用 Tkinter、pywin32 和 Windows Shell。程序扫描“此电脑”设备，在 Shell 文件夹中递归枚举媒体，展示日期分组，用户勾选后调用 `CopyHere` 复制。品牌名用于识别和显示，不能据此认定相机协议或型号已经过测试。源码没有常驻 FTP 监听、PTP/IP 客户端、手机运行时或网页 API。可复用设备发现、媒体筛选及 Windows 导入操作；适配器运行在插相机的 Windows 机器上。 [README](https://github.com/LameGz/CameraSync) · [Shell 实现](https://github.com/LameGz/CameraSync/blob/main/python_version/camera_sync_pro.py#L59)

**接入前优先解决同名和完成判定。** 例如目标目录已有 `DSC_0001.NEF`，外层会选择 `DSC_0001_1.NEF`，内层仍先删除目标目录中名为 `DSC_0001.NEF` 的暂存目标，再调用异步 `CopyHere`。该路径可能移除前一张照片。轮询最长约 60 秒，出现非零长度即退出；随后只检查存在性即可报告完成。大 NEF 或慢链路可能比界面显示更晚写完。**建议每次下载使用独立暂存目录，以可靠完成信号和可获取的预期字节数确认，再发布到从未占用的最终路径**；对无法可靠获得大小的 Shell 对象，保留待复核状态。摄影者原来的照片目录不能充当这个暂存区。本次仅静态核验这条代码路径。 [同名选择](https://github.com/LameGz/CameraSync/blob/main/python_version/camera_sync_pro.py#L644) · [删除、复制与完成判定](https://github.com/LameGz/CameraSync/blob/main/python_version/camera_sync_pro.py#L248)

**pictune V3 已有移动网页基础和调色 API。** FastAPI 声明应用版本 3.0，Studio 路径实际为 `/api/v2`。已有创建会话、带 revision 的预览、修改、撤销、上传 LUT、参考图、QA 以及 JPG/TIFF16 导出；页面有 960px 和 720px 断点。RAW 入口支持 NEF，rawpy 在支持的模式下输出线性 sRGB；遇到部分解码错误会退回嵌入 JPEG，并记录 `fallback_embedded_jpeg`。新库应把这类图标为“内嵌预览”，高效率压缩等 NEF 变体以实际解码结果判定。现有 SessionStore 默认最多 6 个会话，输入用临时目录；长期照片库、跨设备配方和重启恢复需单独实现。 [服务入口](../server/app.py) · [Studio 路由](../server/studio.py) · [手机断点](../server/static/studio.css) · [RAW 解码](../retouch_pipeline/raw_io.py) · [会话存储](../retouch_pipeline/studio_engine.py)

## 5. 手机和网页共用的三条候选架构

| 候选 | 拍摄现场 → 原片库 | 手机与网页体验 | 适合何时拍板 |
|---|---|---|---|
| **A · 常驻接收器 + PWA（首选）** | 支持机型 → 家中/现场局域网 FTPS → Windows/NAS；老机身 → Windows CameraSync 或工作站读卡 → 同一收件箱。NAS 采集与 Windows GPU 渲染可分开。 | 一套响应式网页显示新片、选片、调色和导出。为已有网页增加 manifest、图标、HTTPS 与缓存策略；离线可看已缓存代理图，后端离线时排队。 | 有常开主机，想最快在 iPhone、Android、桌面浏览器取得一致结果。手机只看图时不承担接收服务。 [PWA 安装条件](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable) · [FTP 完成回调](https://github.com/giampaolo/pyftpdlib/blob/master/pyftpdlib/handlers/ftp/control.py#L912) |
| **B · 同一 Web 前端 + Capacitor / Tauri Mobile** | 复用 A 的后端与配方协议；现场手机用系统选择器导入卡文件，先存本机，再经 HTTPS 上传。确有需要时，给 Android 增加 USB Host/PTP 或前台接收服务。 | Web 界面保留，Swift/Kotlin 插件实现相册、系统文件授权、局域网发现或上传。aero-shutter 的移动包实际使用 Vite、Capacitor 和本地 TCP 插件，并附 iOS/Android 目录，给出了同栈连接尼康的具体先例。Capacitor 对现有 JS 改造直接；团队若已有 Rust 原生组件，可选 Tauri Mobile。iOS 需 macOS/Xcode 构建签名。 | 需要脱离家中网络在手机暂存原片，或用户必须从系统相册/共享菜单进入应用，同时想保留一套调色界面。 [现成相机移动包](https://github.com/subhashraveendran/aero-shutter/blob/main/mobile/package.json) · [Capacitor 插件桥](https://github.com/ionic-team/capacitor/blob/main/core/src/runtime.ts) · [Tauri 移动插件](https://github.com/tauri-apps/tauri/blob/dev/crates/tauri/src/plugin/mobile.rs) · [iOS 局域网权限](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy) |
| **C · Flutter / React Native 独立采集端 + 共用后端** | 外拍客户端直接完成 AP/STA PTP/IP 或受支持的 USB 会话，按对象排队、保存代理与原片，恢复联网后上传。网页版保留现有 Studio。 | 首选验证 MIT 的 Zync Android 传输层；Flutter UI 与现有网页分别维护，协议和照片身份共用。React Native 可用原生模块接 Swift/Kotlin 协议实现，但还要维护独立客户端；本轮找到的直接相机实例以 Flutter/Android 证据更强。独立 iOS 连接按目标机型另验。 | 核心诉求是无 NAS、无互联网也能持续现场选片/接相机，且可以投入两平台维护。CameraSync 本身是 Windows Python，现有项目没有可原样沿用的 Flutter/RN 界面。 [Zync](https://github.com/sa1to-asuka/Zync) · [React Native 原生模块](https://github.com/facebook/react-native/blob/main/packages/react-native/Libraries/BatchedBridge/NativeModules.js) · [Immich 的 Flutter 客户端](https://github.com/immich-app/immich/blob/main/mobile/pubspec.yaml) |

**网络拓扑决定“随身用”的含义。** A 在家可让手机经 Tailscale Serve 的 HTTPS 访问受限网页；需要通过域名访问时可选 Cloudflare Tunnel 并设置访问控制。相机通常无法运行这些客户端，所以在相机所在 LAN 接 FTP，再由 Windows/NAS/手机中继向家中发 HTTPS。普通 Tunnel 的 HTTP 发布不能直接承担相机的 FTP 控制和被动数据连接，Cloudflare 的任意 TCP 客户端模式另有要求。无蜂窝、无 Wi-Fi 上行时，B/C 仍需本机空间保存原片，回网后续传。 [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) · [Cloudflare 路由说明](https://developers.cloudflare.com/tunnel/concepts/routing/) · [任意 TCP 客户端要求](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/non-http/cloudflared-authentication/arbitrary-tcp/)

**手机后台与硬件边界。** PWA 可在用户选择文件后上传，浏览器不提供这套工作流所需的通用监听 TCP 服务或跨 iOS/Android 的原始 USB/PTP 接口。手机前台 FTPS 服务可以做原生插件，仍需真机测热点网段可达、锁屏和省电策略。Apple 支持由系统后台 URLSession 承接合规的 HTTP 文件传输，这不能证明应用可以锁屏常驻 FTP 监听。Android 从文件提供器读外置卡，与直接用 USB Host 打开相机接口，是两套权限与驱动路径。苹果设备还须确认外置读卡器供电和本地网络访问授权。 [Apple 后台传输](https://developer.apple.com/documentation/foundation/urlsession) · [iPhone 读卡](https://support.apple.com/guide/iphone/external-storage-devices-iph95baac91f/ios) · [Android USB Host](https://developer.android.com/develop/connectivity/usb/host) · [Android 文档存储](https://developer.android.com/training/data-storage/shared/documents-files)

### 三条路线共用的最小数据流（设计建议）

1. **收件并确认完成。** 分开保存原片、嵌入预览、pictune 渲染和机内 JPEG。FTPS 成功回调才发布；不完整回调留下待重传状态。读卡/USB 从私有暂存目录完成后再发布。以数据库生成的资产 ID 作为主键，另记来源、卡/文件夹、原名、拍摄时间、长度及传输记录。重复事件幂等；拍摄序号回卷、双卡同名和不能判定的重复件保留待复核。相机对象句柄限于当前连接，不充当跨重启主键。
2. **先看代理，再跑 RAW。** NEF/JPEG 先分别登记，结合相机标识、原始目录、基础文件名与 EXIF 时间匹配拍摄对。已到 JPEG 可以先上手机，RAW 稍后到达自动关联；配对证据不足时仍可独立浏览。调色作业记录输入资产、完整配方版本、LUT 标识、解码方式、产物；全分辨率渲染交给 Windows GPU 或能力足够的 NAS，手机只取适合屏幕的代理图。
3. **持久化选片及配方。** 照片评级、收藏、配方及修订号写到本机数据库，二进制原件和导出落磁盘。双端修改基于前一修订号，冲突时保留版本供选择。保存完整 pictune 配方、原始 Nikon 文件、可写回的子集、输入空间以及参考图。只有用户选择“生成机内版”才启动拟合与卡文件导出。
4. **相册接在原片入库之后。** 要成熟手机相册可让 Immich 扫只读外部图库，或把成片通过 API 导入指定相册，两者择一，避免一份作品重复出现。PhotoPrism 可取已完成目录作索引/导入，Lychee 可同步精选成片。事件摄影项目 PhotoLive 展示了 FTP + 目录观察 + 网页播片；camera-wifi-autoimport 展示了 JPEG → Immich，不能直接接全格式 NEF。外部相册故障只需重试发布，已经收到的原片留在本地。 [Immich 外部库](https://github.com/immich-app/immich/blob/main/server/src/services/library.service.ts) · [PhotoPrism 导入](https://github.com/photoprism/photoprism/blob/develop/internal/photoprism/import.go) · [Lychee 同步](https://github.com/LycheeOrg/Lychee/blob/master/app/Console/Commands/Sync.php)

### 拍板前的真机验收

| 需要回答的问题 | 最小验证及记录 | 决策影响 |
|---|---|---|
| 我的机身能否边拍边传？ | 记录机型、固件、卡槽、网络模式和 NEF 压缩模式；连续拍 RAW+JPEG，核对相机标记、接收字节数、RAW 解码、两端配对。传一张大文件时断网再恢复，区分排队重试和从中断处继续。 | FTPS 跑通就采用 A；无内置功能时验 USB 或读卡，不以通用协议名判定。 |
| 外拍必须依赖哪种手机能力？ | 同一路由器、手机热点和无互联网的相机 AP 分别测；前后台、锁屏、拔卡、断电重启后核对已完成/待传/失败，验证 iPhone 与实际 Android 型号。 | 只需预览/调色选 A；需系统导入和离线缓存选 B；相机直连为主才选 C。 |
| 生成的机内风格是否可用？ | 先验 NX Studio 可导入，再验空槽导入及机内 JPEG。固定曝光/WB，在同一光源下拍色卡、肤色、深暗部、高饱和物体；统一输出空间与尺寸，比较原片配方、拟合版及机内结果。如测 ΔE00，记载参考白点、色块区域、逐块误差与最差色块。 | 读写通过即可做配方管理；看到机内结果并达到摄影者接受的偏差后，再把该机型列为支持机内导出。 |
| 能否放心自动归档？ | 两张卡都有 DSC_0001.NEF、同一原片重复传、RAW 晚于 JPEG、超过六个会话、重启后恢复。检查历史文件、版本与导出可追溯。 | 此项通过后才把 GUI 手工导入或收件回调作为无人值守入口。 |

## 6. GitHub 仓库清单

以下 36 个仓库按用途列出。点击仓库名查看项目，点击“证据”查看源码、机型表或实际配方。星数用于定位快照；工程选择依据是协议实现、许可和目标机型证据。表内“未标明”表示 GitHub API 未识别统一许可，不据此推定可复制代码或素材。

### 传输与采集

| GitHub 仓库 | Stars | 主语言 | License | 最近推送（UTC） | 机制、局限与复用价值 |
|---|---:|---|---|---|---|
| [LameGz/CameraSync](https://github.com/LameGz/CameraSync) | 0 | Python | 未标明 | 2026-06-18 | Windows Shell 枚举与手选复制；接为 USB 导入适配器，先解决重名删除及异步完成判定。 [证据](https://github.com/LameGz/CameraSync/blob/main/python_version/camera_sync_pro.py) |
| [horshack-dpreview/airnef](https://github.com/horshack-dpreview/airnef) | 12 | Python | GPL-3.0 | 2024-03-20 | Python 实时下载、事件/轮询、历史记录；适合对照旧机协议，七款 Z 无完整上游实测表。 [证据](https://github.com/horshack-dpreview/airnef/blob/main/airnefcmd.py) |
| [mmattes/ptpip](https://github.com/mmattes/ptpip) | 59 | Python | Apache-2.0 | 2017-01-22 | Python PTP/IP 连接与封包；作者只测 D5300，可读协议实现，维护时间较早。 [证据](https://github.com/mmattes/ptpip/blob/master/ptpip/ptpip.py) |
| [gphoto/libgphoto2](https://github.com/gphoto/libgphoto2) | 1,439 | C | LGPL-2.1 | 2026-11-30 | PTP2 机型能力表、对象访问，另有 PTP/IP 端口后端；优先给 Linux/NAS 做 USB 适配。 [证据](https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/library.c) |
| [gphoto/gphoto2](https://github.com/gphoto/gphoto2) | 921 | C | GPL-2.0 | 2026-06-22 | CLI 可等待事件并下载，适合作为独立设备进程；事件质量需按机型测。 [证据](https://github.com/gphoto/gphoto2/blob/master/gphoto2/main.c) |
| [bachmmmar/PTPIPCameraSync](https://github.com/bachmmmar/PTPIPCameraSync) | 11 | C++ | BSD-3-Clause | 2019-04-05 | Python 2 同步循环调用 gphoto_if，附 Linux 服务；适合参考轮询和入库，移植前要替换过时运行时。 [证据](https://github.com/bachmmmar/PTPIPCameraSync/blob/master/SyncCamera.py) |
| [dukus/digiCamControl](https://github.com/dukus/digiCamControl) | 740 | C# | API 未定；README 含 MIT 型授权 | 2026-11-05 | Windows C# 联机库，GetObject/TransferFile 及 Nikon 专用类；可比较事件与下载实现。 [证据](https://github.com/dukus/digiCamControl/blob/master/CameraControl.Devices/BaseMTPCamera.cs) |
| [hubaiz/DslrDashboardServer](https://github.com/hubaiz/DslrDashboardServer) | 173 | C++ | GPL-3.0 | 2024-12-31 | OpenWrt/Linux 用 libusb 把已接入的 USB 相机桥接到网络；适合树莓派现场中继，只覆盖服务端。 [证据](https://github.com/hubaiz/DslrDashboardServer/blob/master/src/communicator.cpp) |
| [subhashraveendran/aero-shutter](https://github.com/subhashraveendran/aero-shutter) | 6 | Go | MIT | 2026-07-24 | Go 有整对象/分块读取，另附 Capacitor 移动端及 TCP 插件；机型 profile 仍需实测。 [证据](https://github.com/subhashraveendran/aero-shutter/blob/main/internal/ptpip/client.go) |
| [vdavid/mtp-rs](https://github.com/vdavid/mtp-rs) | 51 | Rust | MIT 或 Apache-2.0（Cargo.toml） | 2026-12-01 | Rust 异步 MTP/USB、设备事件与对象流；可作 Tauri 原生模块候选，网络 PTP/IP 要另外实现。 [证据](https://github.com/vdavid/mtp-rs/blob/main/crates/mtp-rs/src/mtp/mod.rs) |
| [sa1to-asuka/Zync](https://github.com/sa1to-asuka/Zync) | 5 | Dart | MIT | 2026-11-30 | 与需求最接近的 Flutter/Android 应用；USB、PTP/IP、配方工作室可分层参考，作者只把 Z30 标为已验证的槽写入机型。 [证据](https://github.com/sa1to-asuka/Zync/blob/main/lib/protocol/nikon_driver.dart) |
| [AchooLuv/NikonLink](https://github.com/AchooLuv/NikonLink) | 11 | Kotlin | 未标明 | 2026-11-29 | Android/Kotlin 分块下载、断线续传；AP/STA 实现可参考，推广到其他机身需验证及授权。 [证据](https://github.com/AchooLuv/NikonLink/blob/main/app/src/main/java/com/achooluv/nikonlink/transfer/Downloader.kt) |
| [Cooljoes/PixelBridge](https://github.com/Cooljoes/PixelBridge) | 11 | Swift | MIT | 2026-11-26 | Swift 原型含 BLE、会话、下载与模拟；上游七机型硬件矩阵均未测。 [证据](https://github.com/Cooljoes/PixelBridge/blob/main/PixelBridge/Core/Protocol/PTPEngine.swift) |
| [noisetta/Nikon-Pull](https://github.com/noisetta/Nikon-Pull) | 0 | Kotlin | GPL-3.0 | 2026-08-04 | Android 旧 WMU 相机目录/原片下载；D5300 有上游实测，SnapBridge-only 明确不支持。 [证据](https://github.com/noisetta/Nikon-Pull/blob/main/docs/COMPATIBILITY.md) |

### FTP 收件与相册

| GitHub 仓库 | Stars | 主语言 | License | 最近推送（UTC） | 机制、局限与复用价值 |
|---|---:|---|---|---|---|
| [giampaolo/pyftpdlib](https://github.com/giampaolo/pyftpdlib) | 1,824 | Python | MIT | 2026-11-19 | 显式 FTPS 示例，成功和中断文件各有回调；适合首选方案，生产证书、登录和落盘流程需配置。 [证据](https://github.com/giampaolo/pyftpdlib/blob/master/demo/tls_ftpd.py) |
| [ollijunes/camera-wifi-autoimport](https://github.com/ollijunes/camera-wifi-autoimport) | 0 | Python | MIT | 2026-12-01 | 稳定 JPEG 目录 → Immich，相册归档/重试值得参考；过滤器排除 NEF，需独立接收服务。 [证据](https://github.com/ollijunes/camera-wifi-autoimport/blob/main/camera_import.py) |
| [LightD31/photolive-obs](https://github.com/LightD31/photolive-obs) | 0 | TypeScript | README 明示 Private | 2026-08-19 | Electron/Node FTP 服务、目录监听、网页播片，作者样机为 Sony A7IV；可取设计思路，未验 Nikon/FTPS。 [证据](https://github.com/LightD31/photolive-obs/blob/main/apps/server/src/services/ftpService.ts) |
| [immich-app/immich](https://github.com/immich-app/immich) | 120,647 | TypeScript | AGPL-3.0 | 2026-12-02 | 外部图库扫描 + 移动和网页相册。适合作为展示端，需另接 FTP 和 pictune。 [证据](https://github.com/immich-app/immich/blob/main/server/src/services/library.service.ts) |
| [photoprism/photoprism](https://github.com/photoprism/photoprism) | 40,504 | Go | API 未定；仓库 LICENSE 为 AGPL-3.0 文本 | 2026-12-01 | Go 导入与索引既有照片目录。可接原片库或成片库，另配采集和实时通知。 [证据](https://github.com/photoprism/photoprism/blob/develop/internal/photoprism/import.go) |
| [LycheeOrg/Lychee](https://github.com/LycheeOrg/Lychee) | 4,343 | PHP | MIT | 2026-12-01 | PHP 命令从指定路径导入相册；适合精选成片展示，无机身协议或 RAW 调色入口。 [证据](https://github.com/LycheeOrg/Lychee/blob/master/app/Console/Commands/Sync.php) |

### 格式、配方和云端

| GitHub 仓库 | Stars | 主语言 | License | 最近推送（UTC） | 机制、局限与复用价值 |
|---|---:|---|---|---|---|
| [ssssota/nikon-flexible-color-picture-control](https://github.com/ssssota/nikon-flexible-color-picture-control) | 19 | TypeScript | MIT | 2026-03-08 | Flexible Color NP3 读写与样本测试；首选 Web 端编解码器，未知字段须保留。 [证据](https://github.com/ssssota/nikon-flexible-color-picture-control/blob/main/src/deserialize.ts) |
| [b-z/Nikon-Recipes-to-LR-Profiles](https://github.com/b-z/Nikon-Recipes-to-LR-Profiles) | 22 | Python | MIT | 2026-11-27 | Python 解析 NP3、生成 Lightroom XMP profile/sidecar；含对照及误差工具，可作跨端校准参考。原配方另有权利。 [证据](https://github.com/b-z/Nikon-Recipes-to-LR-Profiles/blob/main/src/nikon_recipes_lr/profile.py) |
| [gerard662/nikon-picture-control-matcher](https://github.com/gerard662/nikon-picture-control-matcher) | 62 | Python | MIT | 2026-11-16 | 比较色卡，在 macOS 借本机 NX Studio 渲染拟合 NP3；适合校准台，无公开稳定的官方命令行保证。 [证据](https://github.com/gerard662/nikon-picture-control-matcher/blob/main/camera-match-test/scripts/np3fit.py) |
| [YCX81/lut-to-np3](https://github.com/YCX81/lut-to-np3) | 13 | HTML | 未标明 | 2026-11-30 | 离线浏览器实现 LUT 拟合/0310 导出。第三方 MIT 声明明确，整页代码授权仍须核对。 [证据](https://github.com/YCX81/lut-to-np3/blob/main/LUT-to-NP3.html) |
| [tvgenious89/nikon-pc](https://github.com/tvgenious89/nikon-pc) | 4 | JavaScript | 未标明 | 2026-07-21 | 前端含 NCP 编码、0300/0310 NP3 编码和解码，仓库附 manifest、离线脚本及夹具。适合研究传统格式与 PWA 界面。 [证据](https://github.com/tvgenious89/nikon-pc/blob/main/assets/js/core.js) |
| [Leme34/FujiKon](https://github.com/Leme34/FujiKon) | 2 | Kotlin | README 限个人学习与摄影工作流 | 2026-11-30 | Android 解析 NCP/NP2/NP3，含 nikonpc 目录和 NCP 下载代码；适合研究手机配方预览交互，授权范围有限。 [证据](https://github.com/Leme34/FujiKon/blob/main/app/src/main/java/com/fujikon/app/ncp/PictureControlParser.kt) |
| [horshack-dpreview/NikonPictureControlsDev](https://github.com/horshack-dpreview/NikonPictureControlsDev) | 29 | 未识别 | 未标明 | 2026-02-24 | 传统基底曲线、测算表及 NCP 文件，适合验证旧机风格；未见通用 Flexible Color SDK。 [证据](https://github.com/horshack-dpreview/NikonPictureControlsDev/blob/main/readme.md) |
| [Timor88/NikonNP3](https://github.com/Timor88/NikonNP3) | 51 | 未识别 | 未标明 | 2026-08-02 | 中国区云创目录及部分二进制，可做样本来源；目录条数不等于可下载文件数。 [证据](https://github.com/Timor88/NikonNP3/blob/main/README.md) |
| [yunmin311/nikon-np3-recipes](https://github.com/yunmin311/nikon-np3-recipes) | 5 | Python | API 未定；README 明示配方可署名使用/修改/再分发 | 2026-11-09 | 三套 NP3、CUBE、XMP 及校准说明，可做跨端试片；作者对配方授权要求署名，照片等另列。 [证据](https://github.com/yunmin311/nikon-np3-recipes/blob/main/docs/methodology.md) |
| [petrushy/nikon_image_transfer_downloader](https://github.com/petrushy/nikon_image_transfer_downloader) | 0 | Python | 未标明 | 2026-07-05 | 海外官方云照片的社区单向下载器，可作可选入口；非官方接口，未实连。 [证据](https://github.com/petrushy/nikon_image_transfer_downloader/blob/master/src/nikon_downloader/downloader.py) |
| [zhangzining/Nikon-Imaging-Cloud-Recipes-Local-Viewer](https://github.com/zhangzining/Nikon-Imaging-Cloud-Recipes-Local-Viewer) | 3 | HTML | 未标明 | 2026-07-01 | 中国区云配方列表、详情及已添加状态；可参考元数据模型，无任意新配方发布的验证。 [证据](https://github.com/zhangzining/Nikon-Imaging-Cloud-Recipes-Local-Viewer/blob/main/server.js) |

### 双端界面与访问

| GitHub 仓库 | Stars | 主语言 | License | 最近推送（UTC） | 机制、局限与复用价值 |
|---|---:|---|---|---|---|
| [ionic-team/capacitor](https://github.com/ionic-team/capacitor) | 17,191 | TypeScript | MIT | 2026-11-30 | Web 前端调用平台插件；需单独实现相机传输与相册/后台队列。 [证据](https://github.com/ionic-team/capacitor/blob/main/core/src/runtime.ts) |
| [tauri-apps/tauri](https://github.com/tauri-apps/tauri) | 113,413 | Rust | API Apache-2.0；README 说明 MIT/Apache 范围 | 2026-12-01 | WebView + Rust、Swift/Kotlin 插件可供 B 选用；编译部署按各平台完成。 [证据](https://github.com/tauri-apps/tauri/blob/dev/crates/tauri/src/plugin/mobile.rs) |
| [facebook/react-native](https://github.com/facebook/react-native) | 127,034 | C++ | MIT | 2026-12-02 | React Native 是独立手机客户端 UI/原生模块路线；Windows Tkinter 和当前网页 UI 不可直接复用。 [证据](https://github.com/facebook/react-native/blob/main/packages/react-native/Libraries/BatchedBridge/NativeModules.js) |
| [tailscale/tailscale](https://github.com/tailscale/tailscale) | 40,037 | Go | BSD-3-Clause | 2026-12-02 | 私有组网和 Serve 适合个人 HTTPS 访问，需要选定设备加入网络。相机原生 FTP 仍就近接入。 [证据](https://github.com/tailscale/tailscale/blob/main/cmd/tailscale/tailscale.go) |
| [cloudflare/cloudflared](https://github.com/cloudflare/cloudflared) | 16,855 | Go | Apache-2.0 | 2026-11-30 | 出站 Tunnel 发布 Web 服务；FTP 的第二条数据连接及机身客户端能力需另行处理。 [证据](https://github.com/cloudflare/cloudflared/blob/master/cmd/cloudflared/tunnel/cmd.go) |

### 搜索范围与复核办法

- 元数据取自 2026-12-02 的 GitHub REST `GET /repos/{owner}/{repo}` 或按仓库名精确限定的 `GET /search/repositories`。列出 API 的星数、主语言、最近推送 UTC 日期和许可证识别结果；有上游明确授权文本时在表内补注。部分仓库 API 的语言为空，这是数据缺项。本轮后续重复访问部分 REST 入口遇到匿名查询限额；清单数值来自先前成功返回的仓库记录或精确限定的搜索结果。默认分支和行号可能移动，可按正文给出的函数/类名复查。 [GitHub 仓库元数据](https://docs.github.com/en/rest/repos/repos#get-a-repository) · [仓库搜索 API](https://docs.github.com/en/rest/search/search#search-repositories)
- 搜索词包括 `airnef`、`snapbridge Nikon`、`ptpip in:name`、`nikon-ptp in:name`、`mtpsync camera nikon`、`camera FTP photography`、`Nikon NP3`、`Nikon Picture Control`、`nikonpc`、`nikon NP3 XMP`、`nikon imaging cloud in:description`，以及按 Go、Rust、Dart 限定的 PTP 搜索。由搜索扩展到上游项目、默认分支、实际源码和尼康逐机型文档。`mtpsync` 搜索命中多为通用设备或音乐同步，未取得用于这些 Z 机型实时采集的证据。`webdiscus/nikonpc.com` 未取得可核验的编解码源码，故选用了有实际实现的项目。CamRanger 类需求可参考 ddserver 的相机 USB → 局域网桥接；开源证据只覆盖所列代码，不能据此把商业产品或整套 qDslrDashboard 客户端算作可复用代码。 [Airnef API](https://api.github.com/repos/horshack-dpreview/airnef) · [CameraSync API](https://api.github.com/repos/LameGz/CameraSync) · [ddserver 对自身范围的说明](https://github.com/hubaiz/DslrDashboardServer)
- 实际运行了离线 NP3 读写和现有 pictune 胶片 LUT 的单样本拟合回读。传输吞吐、断线文件级/字节级恢复、目标机身接受文件、NX Studio/Lightroom 显色、手机后台行为及官方账户接口可用性均未进行现场验证。TinyFish 付费深研因余额不足未启动；资料依据为逐项取得的 GitHub API、公开源码、官方手册及上述本机实验。

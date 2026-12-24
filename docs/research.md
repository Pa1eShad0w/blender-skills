# 从绘画操作到可交付的 Blender 资产

调研日期 2026-12-23。面向 Blender 5.3。下文把公开资料中有据可查的做法、仓库已有接口和建议实验分开。链接指向论文、项目、规范或创作者说明。预印本按研究思路引用，未复现实验或采用其性能数字。本文没有引入外部模型、代码或游戏资产。

## 选型结论

**把可编辑的部件、骨架和动作作为创作单位，把最终网格和采样后的变形作为验收对象。** 用普通 Python 保留循环、递归、分支和用户函数，提供少量可组合、能独立检查的构造器。通用计算能力来自 Python。文件里的一串参数本身没有这样的能力。执行外来 Python 具有运行本机代码的权限，来源不可信时只接收经过字段和范围验证的数据。

| 目标 | 采用的表示 | 改动时应保留的关系 |
|---|---|---|
| 人体、动物、发束 | 脊线、截面、环序、沿长度的参数 | 关节与支撑环的位置，UV 缝、蒙皮渐变、左右对应 |
| 硬质护甲、机械 | 轮廓、厚度、旋转剖面、安装点与局部转轴 | 零件刚性、轴心重合、角限位和传动比 |
| 动画 | 姿势、时间、局部通道、接触区间 | 轮廓、接触、过渡速度、循环边界与动作意图 |
| 材质 | 物理参数、色阶参数、UV 与独立的贴图语义 | 替换底色时保留金属度与粗糙度，可单独验证 PBR 导出 |

例如，改前臂长度时，应由同一组肩、肘、腕锚点重建骨长、扫掠环和权重站位。腕甲随手腕刚性运动，皮肤接受沿轴扭转。把前臂单独拉长会把铰接、蒙皮和表面参数的错误推迟到动画阶段。

## 1. 国内绘画项目的线索

匹配度最高的是 **Primitive Operation Painter（POP）**。[2026 年 8 月的 B 站发布页](https://www.bilibili.com/video/BV1Xzh36PEqe/)简介同时指向[开源仓库](https://github.com/wonderfulearth/primitive-operation-painter)和[初代模型卡](https://huggingface.co/doubixz/primitive-operation-painter-weight)。[第二版中文说明](https://github.com/wonderfulearth/primitive-operation-painter/blob/main/README.zh-CN.md)明确区分两代。初代从图元前缀续画，第二版增加中文条件、全局到局部的绘制和可分支的编辑历史。矩形和椭圆携带位置、旋转、尺度与颜色，渲染器按操作记录重放。这个线索仍不足以确认用户记忆中的名称。本次查到的是项目资料，未核实到该项目对应的同行评议论文。

**可迁移部分**有三个。第一，明确声明每次操作的输入和输出。第二，先决定整体占位、运动轴和接触，再添加局部形状。第三，允许在保留部件身份的前提下回到参数层修改。仓库中 [`Asset.part`](../blender_primitives/asset.py) 接收构造函数和稳定的部件标签，[`drawing`](../blender_primitives/drawing.py) 提供可调整的笔画、轮廓和旋转剖面。完整参数应留在生成脚本中。对象标签只记录身份和来源，无法单独恢复程序、编辑历史或模型续写功能。

| 如果记得的特征是…… | 对应原始资料 | 对 3D 的借鉴 |
|---|---|---|
| 看参考图，逐步决定下一笔 | [Learning to Paint，ICCV 2019](https://arxiv.org/abs/1903.04411) 用神经渲染器与基于模型的强化学习规划笔触 | 给每一次局部修正设定可测目标，例如侧面轮廓误差下降，同时要求正面和关节验收不退步 |
| 用参数化画笔逼近图像 | [Stylized Neural Painting，CVPR 2021](https://arxiv.org/abs/2011.08114) 搜索画笔参数并拆分形状与着色 | 分开优化控制点与材质，先用纯色轮廓验收比例 |
| 一次预测多笔 | [Paint Transformer，ICCV 2021](https://arxiv.org/abs/2108.03798) 将绘制建模为笔触集合预测 | 一次构造环、面和关键点数组，按照依赖顺序提交给 Blender |
| 文本或图像生成可编辑矢量图 | [OmniSVG](https://arxiv.org/abs/2504.06263) 对 SVG 命令和坐标分别编码 | 保持命令类型稳定，曲线控制点、采样密度、世界尺度作为独立参数 |
| 从图元记录中归纳可重复程序 | [Learning to Infer Graphics Programs from Hand-Drawn Images](https://arxiv.org/abs/1707.09627) 从绘图轨迹提取变量、循环与条件 | 同样的轮毂、指节或装甲片写成带参数的函数，阵列只传数量、间距与局部变换 |

二维叠画可以用后一笔遮住前一笔。三维遮挡随镜头和姿态改变。最少要同时检查正面、侧面、斜后方、UV 和弯曲后的轮廓。上表的三维建议是工程推导，没有调用这些模型，也没有把二维论文的推理速度套用到 Blender。

## 2. 相近的三维系统和可复用边界

| 已有方案 | 已公开的能力 | 本项目的取舍 |
|---|---|---|
| [MeshCoder 论文](https://arxiv.org/html/2508.14879v1) · [实现](https://github.com/InternRobotics/MeshCoder) | 点云到分部件 Blender Python，包含截面沿轨迹移动、桥接、倒角、布尔与阵列 | 最接近本项目的几何接口。优先保留参数到顶点环的映射，方便 UV 和权重。布尔改拓扑后需重验这些对应关系 |
| [ShapeAssembly](https://arxiv.org/abs/2009.08026) · [ShapeLib](https://arxiv.org/abs/2502.08884) | 前者用层级、对称和附着关系组织代理几何，后者用少量样例和设计意图检验一组候选函数 | 让同一函数跨比例和类别复用。只适用于某一角色造型的逻辑留在样例 |
| [ArtiCAD](https://arxiv.org/abs/2604.10992) · [Procedura](https://arxiv.org/abs/2608.26238) | 两项预印本分别强调先确定连接信息、按可验证配合坐标系放置零件 | 机械先定父子坐标系、轴向、限位，再画外壳。骨骼铰链只管运动学，不能据此宣称碰撞或动力学正确 |
| [Geometry Script](https://github.com/carson-katri/geometry-script) | 用代码生成几何、材质与合成节点 | 高频交互调参或大量实例适合考虑节点后端。需要顶点级权重或 UV 的部件，先明确何时把实例转为可编辑网格 |
| [Rigify](https://docs.blender.org/manual/en/5.3/addons/rigify/basics.html) · [MPFB 骨架开发文档](https://static.makehumancommunity.org/mpfb/developer/rigging_and_posing.html) | 可重新生成的元骨架，按基础网格位置拟合的骨骼和附属骨架 | 人形高阶控制可另接成熟工具。本库只依赖 Blender，本地锚点和骨架定义保留在脚本中。变拓扑时不要沿用旧顶点编号 |
| [UniRig](https://arxiv.org/abs/2504.12451) · [RigAnything](https://arxiv.org/abs/2502.09615) | 从既有模型推测骨架树与蒙皮。后者用关节坐标和父索引把树表示成序列 | 导入来源不明的网格时可考虑把预测结果当候选。新建资产已知锚点，直接用 [`profiles`](../blender_primitives/profiles.py) 定义骨架，可免去反推。预测骨架也需补控制器、限位与修正 |
| [BlenderProc](https://github.com/DLR-RM/BlenderProc) · [BlenderArena 预印本](https://arxiv.org/abs/2612.19785) | 前者批量输出 RGB、深度、法线和分割，后者以最终交付件的结构、视觉和可用性判分 | 将资产生成、检查和多视角取证分离。需要更严格验收时，对导出并重载的文件重复检查 |

**操作路径**取决于是否掌握构造历史。重建、批量调参、骨架和曲线编辑用 Python。交互中可由 MCP 发起同一程序，回归测试直接用后台 Blender。[BlenderGym](https://arxiv.org/abs/2504.01786)考察了代码驱动的重建及验证。[ViSculpt 预印本](https://arxiv.org/abs/2608.24169)则研究了在 Blender 视口中对任意现有网格做局部修改。面对没有生成历史的手工网格，可先用视口和选择集界定区域，编辑后核对未选区顶点和 UV 是否保持。两者没有提供同一任务下 MCP 与桌面操作的可比速度数据。

### 具体到网格和 UV

1. 骨架端点和零件装配关系先于几何。构造截面时同时保留环号、周向次序和弧长。弯曲处多给支撑环。扫掠路径的切向突然反转、截面半径大于局部弯曲半径时，必须另做自交检查。
2. Blender [Mesh API](https://docs.blender.org/api/5.3/bpy.types.Mesh.html) 的 UV 按面角记录。一个三维顶点可在接缝两侧拥有不同 UV。几何顶点权重和面角 UV 不能共用一种索引。导出器在缝处分裂顶点很常见，应用三角面、接缝、权重和变形去比较结果。
3. [xatlas](https://github.com/jpcy/xatlas) 将岛生成和装箱分开。对可解析建模优先在构造时展开侧壁、端盖，再做整件排布。现有任意网格若没有参数域，可评估通用展开库。仓库没有集成 xatlas。
4. 项目把边距、非重叠和落在单张图集内当作默认约束。镜像复用、多个 UDIM 和特殊贴花需要另订规范。即使通过几何和 UV 检查也要看棋盘格拉伸、缝的位置和远景 mip 渗色。单张 2048 图集上的 4 像素在第 3 级 mip 只剩半像素，纹理制作阶段还需做岛外扩色。

## 3. 骨骼、蒙皮与动画

### 变形的优先级

| 情况 | 优先做法 | 验收重点 |
|---|---|---|
| 已知环序的手臂、尾巴 | 沿链做连续渐变，关节区用支撑环控制弯曲 | 中段不塌陷，近腕扭转连续，肩部不受邻近手指影响 |
| 互相靠近的腿、披风、工具 | 显式限制候选骨，再核查权重图。薄片和紧邻零件尤其容易串权重 | 非负、总和接近 1、有效骨存在、控制骨不误变形。四影响是这里的预算约定 |
| 护具、机械臂、舱盖 | 刚性骨父级，或按目标平台约定单骨满权重 | 任意两点距离不变，轴心重合，副轴角满足传动比 |
| 肩、胯、手腕极端姿势 | 先修拓扑与权重，再分布扭转，剩余局部问题用姿势驱动形态键 | 在中间角与极限角查看修正开启和关闭的过渡 |

[Pinocchio](https://people.csail.mit.edu/jovan/assets/papers/baran-2007-ara.pdf) 探索自动骨架嵌入和表面权重，[Bounded Biharmonic Weights](https://igl.ethz.ch/projects/bbw/) 将昂贵的权重优化放在绑定阶段。它们可作为任意网格绑定的后续比较基线。当前 [`skin`](../blender_primitives/skin.py) 的距离和链式权重适用于结构已知的网格，不具备这些优化求解器的能力。

绕骨长轴的扭转应与改变指向的摆动分开。Blender [Swing/Twist 驱动器](https://docs.blender.org/manual/en/5.3/animation/drivers/drivers_panel.html) 可以提取指定轴的扭转分量。[`rig.twist`](../blender_primitives/rig.py) 通过变形辅助骨分摊局部 Y 轴扭转。若辅助骨已经继承父骨全量扭转，目标比例为 *f* 时只需额外施加 *(f − 1)θ*。另外以手腕作为独立驱动源时，需要确认两骨轴向兼容。

[双四元数蒙皮作者说明](https://users.cs.utah.edu/~ladislav/dq/index.html)指出最短路径的翻转问题。保体积蒙皮、扭转骨和姿势修正解决不同问题，均需用弯曲加扭转的组合姿态测试。超过半圈时要特别检查角度分支。连续多圈的齿轮应直接读取可累加的角通道。导出骨骼动画时要用足够密的采样保留转向，两个相同朝向的端点无法表示完整转数。

### 把 K 动画拆成有语义的区间

- [Motion Programs，CVPR 2021](https://arxiv.org/abs/2104.11216)用可组合动作描述摆动和重复。[DART](https://arxiv.org/abs/2410.05260)用历史和文本预测连续动作片段。这里借鉴的是片段与历史条件，保留可读的准备、发力、随动和恢复区间，使用原生 Action 曲线编辑。没有引入生成式运动模型。
- [四足运动控制研究与演示](https://github.com/sebastianstarke/AI4Animation/blob/master/AI4Animation/SIGGRAPH_2018/ReadMe.md)区分多种步态。设计动物时，应为每只爪分别声明接触相位和离地时刻，骨盆、肩胛和脊柱相互配合。慢走与对角小跑需要不同的相位关系，仅缩短同一周期不能完成步态切换。
- [Footskate Cleanup](https://research.cs.wisc.edu/graphics/Gallery/kovar.vol/Cleanup/)与[逆运动学和锁脚教程](https://theorangeduck.com/page/inverse-kinematics-foot-locking)提示，逐帧硬切 IK 容易在接触开关处跳变。先定义脚跟、前掌各自的接触段，记录相对支撑面的锚点，再给进入和退出接触的过渡留时间。刚体机构不能沿用论文中允许腿长微变的假设。
- [Blender Studio 的绑定流程](https://studio.blender.org/tools/artist-guide/asset-creation/rigging)将程序化控制器、人工刷权重和姿势修正结合使用。自动检查能定位问题，但不能判断动作是否有力或剪影是否清楚。录制预览时保留正面、侧面和表演镜头。

在本库中，[动作通道](../blender_primitives/animation.py)提供单键、批量曲线、变速、采样和烘焙，[姿势与机构工具](../blender_primitives/motion.py)提供静止姿态坐标转换与轴系检查。`animation.contact` 面向已知区间和固定水平地面。移动平台应先把足部轨迹转换到平台局部坐标。`motion.inspect_mechanism` 的角度检查在主值范围内，连续多圈传动还需对原始角通道检查展开后的角差。

## 4. 二次元造型与混合渲染

| 公开依据 | 可以确认的设计 | 这里如何使用 |
|---|---|---|
| [万代南梦宫工作室《破晓传说》访谈](https://www.bandainamcostudios.com/en/behind-the-game/673) | Atmospheric Shader 服务于水彩风和二维插画的温度 | 先用大色块、冷暖阴影和柔和色阶统一角色与环境。公开访谈没有给出可复刻的着色公式 |
| [《明日方舟：终末地》主创访谈](https://www.gcores.com/articles/192321)与[后续技术访谈](https://www.gcores.com/articles/207170) | 用现实参照区分材质，同时控制细节密度，笔触可随光照和视角变化 | 布料、皮革、金属分别建立物理响应，保留风格混合控制。动态排线、厚涂笔触可作为后续独立实验 |
| [《罪恶装备 Xrd》GDC 讲义，第 16 页](https://media.gdcvault.com/gdc2015/presentations/Motomura_Junya_GuiltyGearXrd.pdf#page=16) | 角色细节可直接建模，法线、顶点色、UV 都能传递美术意图 | 发束的明暗形状首先由几何与法线控制。需为面部阴影单独留控制空间，避免把所有明暗烘死在底色上 |
| [MToon 1.0 规范](https://github.com/vrm-c/vrm-specification/blob/master/specification/VRMC_materials_mtoon-1.0/README.md) · [Unity Toon Shader](https://github.com/Unity-Technologies/com.unity.toonshader) | 前者分开定义明暗边界、过渡宽度、边缘光和描边。后者明确不同渲染后端的能力差异 | 借鉴可编辑参数的组织方式。本项目没有实现 VRM 扩展或 Unity 专用着色器 |

### 本版固定的材质边界

[`BP.Hybrid.v1`](../blender_primitives/surface.py) 在 Blender 内将 Principled BSDF 与分段明暗混合。卡通分支以独立方向 `key`、法线、阈值 `cut` 和过渡半宽 `feather` 决定明暗，`rim` 控制视角相关边光。**场景灯移动时不会自动更新这个方向**。若需同步，应同时修改材质组的 `To Light`。这层没有完整阴影可见性、面部阴影图、笔触合成或描边。

建议用同一套灯光做下列试片，数值是本项目的起始假设，未声称来自游戏内部。

| 试片 | metallic | roughness | cel | 检查内容 |
|---|---:|---:|---:|---|
| 哑光布料 | 0 | 0.78 | 0.55 | 保留衣褶的大块明暗，远景不过碎 |
| 皮革 | 0 | 0.38 | 0.35 | 与布料同色时仍能辨认高光宽度差异 |
| 裸露金属 | 1 | 0.26 | 0.12 | 旋转镜头时读得出环境反射，涂漆部分另按电介质处理 |
| 皮肤风格测试 | 0 | 0.55 | 0.70 | 正脸、三分之二侧脸和侧脸的鼻影是否稳定，肤色是否断层 |

交换基线为 [glTF 2.0](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html) 的金属度与粗糙度工作流。按 [Blender glTF 导出约定](https://docs.blender.org/manual/en/5.3/addons/scene_gltf2.html)，底色和自发光图用 sRGB，ORM 用线性数据，红、绿、蓝依次为遮蔽、粗糙度、金属度。切线空间法线使用 +Y、非颜色数据。导出时仅承诺物理材质子集。跨引擎保留 NPR 需要另行约定和验证。

## 5. 实操教程如何转成可执行检查

| 资料 | 练习 | 建议验收 |
|---|---|---|
| [Blender Studio 角色重拓扑](https://studio.blender.org/training/stylized-character-workflow/5d52987f1afa2dafe69820c9/)与[面部支撑线](https://studio.blender.org/training/stylized-character-workflow/5e54088c8faf011a381510e5/) | 对比直臂与屈肘，找到衣服与人体拓扑应该分离的位置 | 在最大弯曲处观察内侧挤压、外侧拉伸、局部面翻转和衣物穿插 |
| [发型重拓扑](https://studio.blender.org/training/stylized-character-workflow/9-hair-retopology/) | 用同一条脊线调整发束截面，变更末端宽度和厚度 | 切至纯色检查轮廓，转动光向检查法线突变，眉毛与额头应同步变形 |
| [Toon Character Workflow](https://studio.blender.org/training/toon-character-workflow/) | 从概念、建模、绑定到明暗分组做一次完整试片 | 固定灯位改变视角，再固定相机改变灯位，分离造型问题和着色问题 |
| [Animation Fundamentals](https://studio.blender.org/training/animation-fundamentals/) | 先测弹跳的节奏，再做跳跃与落地 | 查触地段的脚滑和穿地，同时按正常速度观看重心、滞后和过冲 |

Blender Studio 部分课程的完整视频需订阅。这里依据公开课程介绍、章节说明和项目文档提出练习，未声称观看付费内容。

## 6. 新原语加入前的验收建议

以下是扩展时可采用的测试设计，不能替代本机的实际测试报告。

1. **几何和 UV**。换三组长度、曲率和采样密度，检查面面积、开边、法线方向、UV 越界与重叠。比较三角形的 UV 面积与三维面积之比，找出异常拉伸。面积比无法识别所有各向异性失真，可结合 [UV 检查中的奇异值比](../blender_primitives/uv.py)定位问题。
2. **扭转和蒙皮**。取静止、屈肘、纯扭转、弯扭组合和正负角边界。在垂直于局部骨轴的平面上比较同一顶点环的投影面积。没有环序的网格改用固定截面采样。测量修正前后差异，再人工判断是否需要局部修形。
3. **接触与刚性**。支撑面坐标系中取接触点 `p(t)`，记录整个接触段的最大漂移 `max ||p(t)-p(t0)||`。有足底滚动时分别看脚跟与前掌。机械转轴同时检查轴心距离、轴线夹角、至少三处非共线标记点的距离变化和跨整圈角度。
4. **动画和导出**。在关键帧之间加采样点，排查 Bézier 过冲。保存后新开进程重载，比较动作时长、层级、绑定、材质和关键姿态的世界坐标。GLB 与 Blender 的约束及着色能力不同，比较可交换子集。
5. **性能和稳定性**。把 Blender 冷启动、构造、图集排布、校验、导出、渲染计时拆开。固定版本、机器、输入规模和线程，热身后多次跑并看中位数与最慢值。用[集合批量读写](https://docs.blender.org/api/main/bpy.types.bpy_prop_collection.html)减少逐元素开销。按 [Blender 线程注意事项](https://docs.blender.org/api/main/info_gotchas_threading.html)，所有场景写入留在主线程。不同资产可用独立进程和输出目录并行。

判断是否值得继续抽象，一个实用标准是拿同一段函数分别构造前臂、兽尾、机械软管。只有截面、脊线、拓扑与 UV 的共性适合进入底层。关节约束、接触规则与外观应由上层分别声明。

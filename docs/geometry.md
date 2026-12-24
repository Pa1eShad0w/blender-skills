# 建模与 UV

在 Blender 5.3.1 的 Python 环境运行。依赖随 Blender 提供的 `bpy`、`bmesh`、`mathutils` 和 NumPy。使用世界坐标，Z 向上，角色面向 −Y。所有长度沿用场景单位。构造函数创建一个新网格对象，顶点直接写入指定坐标，对象变换为单位矩阵。传 `collection=` 可指定归属，默认放入场景根集合。调用不切换模式、选择或活动物件。

## 短例

```python
from blender_primitives import geometry as g, uv

arm = g.sweep(
    "Sleeve", [(0, 0, 1.2), (.16, 0, 1.04), (.20, -.01, 1.0),
               (.24, -.03, .96), (.4, -.1, .81)],
    [(.08, .07), (.072, .063), (.068, .06), (.065, .058), (.047, .046)],
    segments=20, up=(0, 1, 0), twist=.3,
)
band = g.bushing("Band", (.36, -.0825, .8475), (.4, -.1, .81), .062, .052)
for obj in (arm, band):
    result = g.audit(obj, self_intersections=True)
    assert result["ok"], result

settings = dict(resolution=2048, padding_px=6)
placement = uv.pack_atlas([arm, band], **settings)
report = uv.audit([arm, band], **settings)
assert report["ok"], report
print(placement, report["stretch_p95"])
```

每个构造函数先给自己生成一张 `UVMap`。若多个物件共用贴图，须在绘制和烘焙前打包整个集合。使用 [`Asset.finish`](../blender_primitives/asset.py) 会执行这一步。已有贴图的 UV 重新排布后必须同步重烘贴图。

## 选择原语

| [geometry](../blender_primitives/geometry.py) 入口 | 几何或索引约定 | UV |
|---|---|---|
| `box(name, center, size)` | 轴对齐，size 是完整长宽高 | 六张等比例平面 |
| `cylinder(name, start, end, radius)` | 两端面中心定义轴 | 侧条加两端面 |
| `bushing(name, start, end, outer_radius, inner_radius)` | 真正贯通的轴套，内外壁共用肩部边界 | 内外壁各一条，两肩各一环 |
| `ellipsoid(name, center, radii)` | 三个半径，极点沿 Y 轴 | 按各子午线实长展开前后半球，−Y 侧无中心接缝 |
| `sweep(name, points, radii)` | 沿折线扫掠圆或椭圆，每个采样点生成一个环 | 温和渐缩用矩形条，陡峭尖端初始分为一到四条，端盖独立 |
| `sweep_sections(points, radii)` | 返回 `(环数, 顶点数, 3)` 的 NumPy 数组，可继续编辑 | 交给 loft 或 fork 后生成 |
| `loft(name, sections)` | 等顶点数的有序截面环，按对应角点生成四边面 | 默认同扫掠，支持整张正脸 |
| `fork(name, stem, first, second)` | 一个主干和两个分支，接头共用顶点 | 分叉处断开，各支单独展开 |
| `build_mesh(name, vertices, faces, uv_faces=...)` | 任意带索引的多边形；每个面至少三个不同顶点 | 可提供逐面角坐标，省略时每面独立投影 |

二维轮廓、变宽 Bézier 笔触和旋转剖面见 [drawing.py](../blender_primitives/drawing.py)。旋转剖面可在同一轴向位置改变半径来构造台阶。锐利外壳可按需要设 `smooth=False`。扫掠不自动加圆角或支撑线。

### 环顺序与关节

- `segments=n` 时第 i 环第 j 顶点索引为 `i*n+j`。连接第 i 环和下一环的第 j 个四边面也按 `i*n+j` 索引。两端盖追加在侧面之后，底盖反向。这个约定可直接为衣袖描边、指定材质或画权重。肩、肘、腕位置取自骨架同一组锚点，关节前后加环再分配权重。
- `radii` 接受单个正数、每环一个正数或每环一个 `(半径U, 半径V)`。封尖时请留小的正半径，零半径会使整环退化。禁止相邻脊线点重复或精确折返。强弯、稀疏采样和过大的半径仍会让内壁相交，需要缩小半径或调整骨架和采样。
- `up` 是首环 U 轴的参考方向，经投影后垂直于首段。不要与首段平行。省略会选与首段最不平行的世界轴。对需要稳定缝线、左右对称和迭代造型的零件，建议显式提供。双反射法沿脊线传播局部坐标架，减少弯曲造成的额外扭转。`twist` 以弧度指定总角度并按弧长分配，或给每环一个相对传播坐标架的绝对角度。动画的骨骼扭转分配另见 [rig.md](rig.md)。
- `loft` 的每个环从末端向首端看应逆时针排列，末点不重复首点。首尾最好共面封口。`caps=False` 保留开口，使用 `g.audit(obj, closed=False)`。交付闭合部件前应修补边界。
- 默认侧面展开会检查四边面两种对角线的拉伸。峰值超过 3.5 时，尝试对原 UV 条带执行局部松弛。若发生折叠或改善不足，可在截面急转角追加接缝。仅当新图无折叠、无自重叠且峰值和均值都降低时才采用。3.5 是触发阈值，最终畸变仍应以 `uv.audit` 实测为准。该策略不改动用户传给 `build_mesh` 的 UV，也不重新展开已有贴图。
- 头部按从下巴到头顶的高度依次布置水平截面。每环从 +X 开始，依次经过 +Y、−X、−Y，顶点数为偶数。使用 `g.loft("Head", rings, front_chart=True)` 将正脸和后脑分别作球极投影，两侧缝线位于第 0 和第 n/2 条纵边。强凹陷、扭曲的头部可能引发折叠，打包会拒绝错误三角形。

### 连续分叉

场景中三个相互穿插的封闭管段会存在内部端面。`fork` 直接生成一个连通外壳，适合裆部、兽角和 Y 形管。三个环列可先交给 `sweep_sections` 生成再手工修形。

```python
stem = g.sweep_sections([(0, 0, 0), (0, 0, .45)], .20, segments=16, up=(1, 0, 0))
kids = [
    g.sweep_sections([(0, d*.12, .60), (0, d*.22, .86)],
                     .09, segments=12, up=(1, 0, 0))
    for d in (1, -1)
]
y = g.fork("Junction", stem, *kids, split=0)
check = g.audit(y, self_intersections=True)
assert check["ok"], check
```

主干的末环停在分叉处，子枝从离开分叉后的第一环开始并朝外。设主环为 n 个点，子环分别 m 和 p 个点，共用桥含 `k=(m+p-n)/2` 条边。k 必须为正整数，每支至少占主环两条边。`split` 指第一支在主环上的起始角点，它沿环序占据 m−k 条边，余下 p−k 条边归第二支。桥从第一段弧的末点返回起点，默认等分弦线。传 `bridge=` 可指定中间 k−1 个点。索引按主干、桥内点、第一支、第二支排列，分叉处用最短平方距离对齐子环起点，保持输入顶点顺序。示例有 83 个顶点、64 个四边面和三个外端盖。对弯折特别剧烈的分支仍需检查内侧轮廓和关节变形。

### 自定义面和 UV

```python
square = g.build_mesh(
    "Sheet", [(0,0,0), (2,0,0), (2,1,0), (0,1,0)], [(0,1,2), (0,2,3)],
    uv_faces=[[(0,0),(2,0),(2,1)], [(0,0),(2,1),(0,1)]],
)
assert g.audit(square, closed=False)["ok"]
assert uv.audit(square)["islands"] == 1
```

UV 可使用任意正比例单位。每个面的 UV 角点顺序对应顶点顺序，要求正面积。只有网格共边且两端 UV 都一致的面会连成岛。需要断开时传 `chart_ids`，每面一个标识。没有传入 UV 时，逐面投影适合简单硬面和调试，高面数角色应提供有意义的连续 UV。新建网格根据 UV 断口标记 seam。对已有模型，`pack_atlas` 读取活动 UV 的实际断口，单独勾选 seam 不会自动展开。

贴合帽子、护甲等曲面的徽章可用 [`Draft.applique`](../blender_primitives/illustration.py)。顶点按 `depth_fn(u, v)` 沿深度轴偏移，侧墙按轮廓平面弧长与实际深度展开，正反两面分别尝试三角网格松弛。对尖角徽章可设 `samples=1` 保留折线，用 `cuts` 增加曲面贴合的采样密度。直边上过于密集的近共线顶点容易使投影后的三角形变得细长。避免让同一张贴花越过遮挡边界或跨越不同支撑面。

对于需要整张连续贴图的规则四边面片，可在写入网格前调用 `uv.relax_grid(points, initial, iterations=32, rigidity=.4)`。输入分别为 `行×列×3` 的 XYZ 和 `行×列×2` 的初始平面布局，二者使用相同长度单位。面序先沿列前进，再沿行前进。函数会返回新布局，允许边界自由移动。rigidity 从 0 到 1 逐渐由保持相似形转为保持边长。算法同时拟合每格两条对角线对应的三角形，迭代修正各顶点的平面位置。结果折叠或重叠时会报错。见 [Sleepy 武器](../examples/sleepy_tool.py) 的 `_shell`，龙头左右脸分开松弛，避免纹理缝穿过眼睛。

## 排布与验收

**标准资产的每个网格只使用一套 UV。** 这一层可自行命名，必须同时是编辑活动层和渲染层，对应 glTF 的 `TEXCOORD_0`。即使两层当前内容相同，重新排布后也可能分离。`Asset.finish` 在改写任何 UV 前检查整组网格，`asset.audit` 会在资产和图集两个层级报告错误，`exchange.export_glb` 在导出前再次检查。失败时会列出物件名、层数以及编辑和渲染选择，不会自动删除、切换图层或覆盖旧文件。

如果工作文件还需要烘焙层、灯光贴图层等辅助 UV，可保留工作原件，在交付副本中仅保留目标图集，并核对材质引用。`uv.audit` 和 `uv.pack_atlas` 仍只检查或排布各网格的当前编辑活动层，可单独用于多层 UV 编辑。低层检查通过后仍需对交付副本执行 `asset.audit`。

[`uv.pack_atlas`](../blender_primitives/uv.py) 在一个方形 1001 瓦片打包，默认分辨率 2048、边距 4 像素。按基网格的世界空间三角面积统一每岛平均纹素密度，在两个轴上尝试分层排布。`rotate=True` 额外尝试四分之一圈旋转。默认保留纹理方向。边距同时用于瓦片边界和各岛外包矩形间隙。包围盒法会留下空白，适合需要快速验证和重现的程序化资产。若刚调整对象或父节点变换，请先 `bpy.context.view_layer.update()`。多个对象共享一个 Mesh 数据块时先做单用户副本。使用相同输入和物件顺序可复现布局。改变部件集合或尺寸可能重排整张图集。

| 验收入口 | 失败条件与指标 |
|---|---|
| `g.audit(obj)` | 默认要求基网格单一连通、闭合、流形、绕序一致、正有向体积，拒绝退化三角形与孤立点。可用 `connected=False` 或 `closed=False` 放宽前两项 |
| `g.audit(obj, self_intersections=True)` | 用 BVH 检查无共享顶点的三角形相交，再用双精度分离轴复核候选，最多返回 16 个示例。共享顶点处折叠、自定义法线、物件之间的相交和变形后网格需另验 |
| `g.audit_poses(objects, frames)` | 在当前视图层抽样修改器与蒙皮求值后的物件，包括子帧，默认检查非相邻三角形自交。自动恢复原帧。报告失败的物件名和时间，另列各件相对自己首个抽样帧的局部体积比范围。体积变化仅作诊断，整体体积稳定也可能有局部挤压 |
| `uv.audit(objects)` | 检查活动 UV 缺失、非有限值、越界、零面积、反向三角形、同物件或跨物件的正面积重叠。共边与共点允许。最多报告 16 对物件名及面号。设计上拒绝堆叠或镜像共享纹理 |
| `uv.audit(objects, resolution=2048, padding_px=4)` | 额外验证岛的外包矩形与边界间距。手排互相嵌套的凹岛可设 `padding_px=0`，仍进行三角相交检测 |
| `stretch_p95`、`stretch_max` | 每个三角形 UV 到三维线性映射的最大与最小奇异值之比。1 最理想。按三角形数量统计，不按面积加权。仅提供诊断，合格阈值由项目按部位指定 |
| `coverage`、`texels_per_unit_median` | 各 UV 三角形面积绝对值之和与每单位长度的局部纹素密度中位数。存在重叠时 coverage 会重复计数。小饰件仍需检查占用像素是否够用 |

UV 打包检查每个待写 UV 层后再批量提交，读写对象模式下的原始网格，无视修改器、表情和姿势。测试入口为 [tests/test_geometry.py](../tests/test_geometry.py)，在仓库根运行 `blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_geometry.py`。回归测试包括克隆物件重叠、故意破坏的 UV、边距不足、跨对象等密度、变截面拉伸、弯管截面、Y 形接头、前脸接缝、形态键动画的单帧塌陷、三角相交与 Blender 原生函数对照，以及大网格候选对与穷举对照。

在测试命令末尾加 `-- --benchmark` 可复测两个固定分辨率的椭球。Blender 5.3.1 后台运行三次取中位数，结果如下。耗时包含 Python 调用和 Blender 网格写入，排除启动、保存和渲染。单一两岛椭球的结果不能外推到大量独立部件或高度重叠的 UV。

| 三角形数 | 生成及初始 UV | 基网格审核，不含可选 BVH | UV 审核，含重叠与边距 |
|---:|---:|---:|---:|
| 48,896 | 302 ms | 44 ms | 163 ms |
| 196,096 | 1,249 ms | 252 ms | 699 ms |

## 设计参考

- [Computation of Rotation Minimizing Frames，Wang 等，2008](https://doi.org/10.1145/1330511.1330513) 和[论文正文](https://i.cs.hku.hk/GraphicsGroup/publications/pdf/Computation%20of%20rotation%20minimizing%20frames.pdf) 提供双反射构造。这里用离散折线方向估计切向，尖角处没有连续曲线的精度保证。
- [B-Mesh，2010](https://onlinelibrary.wiley.com/doi/10.1111/j.1467-8659.2010.01805.x) 与 [Blender Skin Modifier](https://docs.blender.org/manual/en/latest/modeling/modifiers/generate/skin.html?highlight=mark+loose) 展示骨架引导的有机基网格。这里选显式环和共用桥来控制接头拓扑，未实现任意骨架自动蒙皮建模。
- [Blender UV 编辑教程](https://docs.blender.org/manual/en/3.3/modeling/meshes/uv/editing.html) 介绍统一岛比例和排布。[xatlas](https://github.com/jpcy/xatlas) 将展开与打包分开。此处直接由形状构造器提供连续参数域，无须编译第三方库。
- [Karras 的 BVH 构建研究](https://developer.nvidia.com/blog/parallelforall/wp-content/uploads/2012/11/karras2012hpg_paper.pdf) 与[层次碰撞检测教程](https://developer.nvidia.com/blog/thinking-parallel-part-ii-tree-traversal-gpu) 提供空间排序和候选剪枝思路。这里对小集合扫描区间，2048 个矩形以上按二维 Morton 码排序并合并邻接包围盒，再用分离轴测试实际三角形，在 CPU 上批量运行。
- [Liu 等人的局部与全局参数化方法](https://doi.org/10.1111/j.1467-8659.2008.01290.x) 讨论相似变换和保刚性变换的混合。这里借用局部拟合思路，用面积倒数加权的同步顶点更新来松弛规则网格，没有复现论文的全局稀疏线性求解器。

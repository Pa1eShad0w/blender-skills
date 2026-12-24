# 从骨架到可编辑的动作

适用于 Blender 5.3.1，在对象模式下运行。场景采用 Z 向上、角色面向 −Y，长度按场景单位，角度按弧度。新骨架的物体矩阵为单位矩阵，因此构骨时传入的头尾坐标和世界坐标一致。移动骨架后，静止骨的 `head_local`、`tail_local` 仍在骨架空间。单骨局部 Y 始终从头指向尾，`roll` 绕此轴旋转。

## 最小可执行例子

在已将仓库根目录加入 `sys.path` 的 Blender Python 环境中执行。脚本生成一段截面略扁的前臂，输出变形检查结果。在第 13 帧观察两端的角度差，然后拖动时间轴观察过渡。

```python
from math import radians
import bpy
from blender_primitives import animation, geometry, rig, skin

r = rig.armature("Forearm", [
    rig.Bone("arm", (0, 0, 0), (0, .30, 0)),
    rig.Bone("hand", (0, .30, 0), (0, .40, 0), "arm", connected=True),
])
parts = rig.twist(r, "arm", count=4, driver="hand")
rings = [(0, .30 * i / 12, 0) for i in range(13)]
mesh = geometry.sweep("Sleeve", rings, [(.045, .033)] * 13, segments=16)
skin.bind(mesh, r, skin.chain_weights(mesh, r, parts))
assert skin.audit(mesh, r)["ok"]

animation.clip(r, "Turn")
for t, angle in [(1, 0), (13, 100), (25, 0)]:
    animation.key(r, "hand", t, rotation=(0, radians(angle), 0))
animation.loop(r)
bpy.context.scene.frame_set(13)
print(animation.audit(r))
```

第 13 帧四根辅助骨的轴向扭角约为 0°、33.3°、66.7°、100°。时长按关键帧间隔计算，1 到 25 形成 24 帧的周期。导出无重复首帧的循环预览时使用第 1 到 24 帧。

## 构骨和控制

| 目标 | 调用 | 约定 |
|---|---|---|
| 骨架 | `rig.armature(name, bones, collection=...)` | `rig.Bone(name, head, tail, parent=None, deform=True, connected=False, roll=0.)` 的后三项为关键字。可乱序声明，构建前检查父链、重名、长度和连接点。名字最多 63 个 UTF-8 字节。 |
| 末端约束 | `rig.ik(r, "shin", "foot_ctrl", chain=2, pole="knee_ctrl")` | 解算末骨的尾到目标骨的头。给目标和极点单独建 `deform=False` 控制骨，放在求解链之外。默认禁用伸长。 |
| 扭转 | `rig.twist(r, "forearm.L", count=3)` | 在蒙皮前调用。返回近端至远端的变形骨名，原骨保留动画控制并关闭 `use_deform`。 |
| 单轴转动 | `rig.hinge(r, "elbow", axis="Y", limits=(-1., 1.))` | 转轴通过骨头起点，沿骨长转动选 Y。局部旋转范围应在 ±π 内。约束夹紧旋转，界面锁住平移与缩放，保留骨骼已有的旋转模式。 |
| 齿轮传动 | `rig.gear(r, "follower", "motor", -0.5, axis="Y", source_axis="Y", offset=0.)` | 使用主动轴约束前的 XYZ 欧拉通道，保留多圈。外啮合用负齿数比。限位与齿轮只约束运动学关系，不模拟物理碰撞。 |
| 刚体 | `skin.rigid(part, r, "follower")` | 给尚无父级和骨架修改器的物体设置骨骼父级，保留当前世界变换。建议在静止姿态下挂接。 |

构骨会短暂进入编辑模式，结束后恢复原先的活动物体和选择。把骨架挂到当前视图层可见、可选择的集合。在 Blender 中切换编辑模式后，重新按名称取骨，避免保留过期的 `EditBone` 引用。

`rig.audit(r, ik_tolerance=.001)` 在当前帧检查骨架、变换、约束和驱动器，同时报告本库 IK 末端相对目标的最大世界空间距离。省略容差时只记录距离，避免将故意超出可达范围的目标判为错误。扭转辅助骨保留 `.L` 和 `.R` 镜像后缀。

**给齿轮打键。** 主动骨和从动骨都使用 XYZ 欧拉模式。只给主动骨写旋转，例如 `animation.key(r, "motor", 25, rotation=(0, 4*pi, 0))`（先用 `from math import pi` 导入常量）。如果当前动作中任一端已有四元数曲线，或从动轴已有欧拉键，`rig.gear` 会拒绝安装驱动。安装后，原语会拒绝给主动骨写四元数或给从动骨写旋转。位置和缩放通道仍可编辑。手动切换模式后用 `rig.audit` 检查两端。

**IK 的奇异姿态。** 两段骨完全共线时，Blender 的迭代求解器可能只对准目标方向，无法缩短到目标距离。本库对首尾相接、完全伸直且末关节 XYZ 通道为零的二骨链默认给出约 0.01 rad 的初始弯曲。可用 `seed=False` 关闭。生产骨架推荐静止姿态预弯膝肘，把极点放在弯曲平面中，避开髋到踝的直线，再按骨骼滚转调整 `pole_angle`。目标超出链长时，请直接比较约束后的末端轨迹和目标轨迹。

**扭转的两个输入。** 默认从原骨最终局部旋转中用 `SWING_TWIST_Y` 提取有符号角 θ。辅助骨继承原骨运动，再加 `(f - 1) × θ` 反向抵消部分旋转。`f` 由近到远从 0 增加到 1。若传入独立腕骨 `driver`，则添加 `f × θ_wrist`，同时保留原骨运动。腕骨应沿预期的扭转轴排列。不要用依赖同一组辅助骨的控制器反向驱动它们。该分解在 ±π 切口可能跳变，多圈轴请用 `gear` 或连续角度曲线。

在原骨或腕骨上打键，带驱动的扭转辅助骨会拒绝旋转键。每段辅助骨按实际单精度端点计算，长度至少为 `1e-5` 场景单位。若分段太短，可减少段数，或把静止骨架建在局部原点附近，再移动整个骨架物体。

## 用世界目标生成两段 FK 动作

需要在视窗拖动控制器时用 `rig.ik`。已知落脚点、抓握点或机械臂运动路径时，可以用 `motion.two_bone_ik` 逐帧解析求解，写入可编辑的局部四元数曲线。它不添加控制骨、约束或逐帧回调。先给骨架对象和祖先骨打好关键帧，再求解末端。修改祖先轨迹后用 `replace=True` 重算。

下面让骨盆横移，脚掌保持平放。两段骨分别是大腿和小腿，目标在小腿尾端，也就是脚踝。脚掌骨另行锁定朝向，使脚趾也保持接地。

```python
from blender_primitives import animation, motion, rig

ankle = (0, 0, .06)
r = rig.armature("Planted", [
    rig.Bone("pelvis", (0, 0, 1), (0, 0, 1.2)),
    rig.Bone("thigh", (0, 0, 1.1), (0, -.2, .56), "pelvis", roll=.3),
    rig.Bone("shin", (0, -.2, .56), ankle, "thigh", connected=True, roll=-.4),
    rig.Bone("foot", ankle, (0, -.19, 0), "shin", connected=True),
])
animation.clip(r, "Weight shift")
for frame, x in [(1, 0), (13, .13), (25, 0)]:
    animation.key(r, "pelvis", frame, location=(x, 0, 0))
frames = range(1, 26)
goals = [(t, ankle, (0, -1, .5)) for t in frames]
report = motion.two_bone_ik(r, "shin", goals, effector="foot", reach="ERROR")
assert not report["clamped"]
assert animation.contact(r, "foot", frames, tolerance=1e-5)["ok"]
```

- 每行是 `(帧, 世界目标点, 世界极点)`，按时间递增，支持子帧。极点是膝、肘弯曲一侧的参考点。传 `None` 或极点与目标轴共线时，沿新目标方向平行移动上一帧弯曲方向，首帧参考静止姿态。返回的 `pole_fallback` 列出这些帧。目标经过完全伸直姿态时，沿用连续的骨骼滚转方向。突然移到弯曲平面另一侧的有效极点仍会改变肘膝位置。
- 可省略 `effector`，此时只控制末端位置。若指定相接的子骨如 `hand.L`，默认保持它在首个样本的世界朝向。逐行增加第四项 `(w, x, y, z)` 可指定该帧的世界朝向。
- 两段长度为 `a`、`b` 时，距离范围为 `[abs(a-b), a+b]`。默认 `reach="CLAMP"` 在超程时取最近边界，`clamped` 返回超程帧，`max_reach_error` 给出最大的世界空间径向修正量。边界附近按总长的百万分之一吸附，减少伸直时的数值抖动。`reach="ERROR"` 遇到超出容差的目标会在写入前抛错。等长链折回起点时由极点决定肘部方向。
- 各段需要头尾相接、无局部约束或旋转驱动、使用默认旋转和缩放继承。支持运动父级和继承的正均匀缩放。求解只写局部旋转，不处理铰链角限、碰撞或非均匀缩放。`replace=True` 重写对应整条四元数轨道，已有欧拉轨道要先另建动作或显式转换。
- 默认使用 `LINEAR` 插值。只在所给样本时刻求解，接触区间建议逐帧给目标，高速动作可加子帧，并用 `animation.contact` 复查实际轨迹。

## 权重与修形

`skin.bind(obj, r, weights, max_influences=4, preserve_volume=True, parent=True)` 绑定可编辑、单用户的网格，返回骨架修改器。提供权重前应完成改变顶点编号的拓扑操作。重绑时覆盖当前骨架对应的变形组，保留其他遮罩组。锁定权重、多个骨架修改器、骨骼父级重复蒙皮会触发错误。未挂父级的物体默认成为骨架对象的子物体并保留世界变换。

批量绑定同一骨架的零件时，可在循环前调用一次 `bpy.context.view_layer.update()`，计算 `inv = r.matrix_world.inverted()`，再对每件执行 `skin.bind(obj, r, weights, parent_inverse=inv)`。只在骨架世界变换保持不变期间复用该矩阵。显式权重与单骨绑定可省去逐件刷新依赖图，自动距离权重仍会刷新以计算顶点世界坐标。全部挂接后再次更新视图层再读取世界变换。

| 场合 | `weights` 的来源 | 风险或检查 |
|---|---|---|
| 整块衣扣或护甲 | 单个变形骨名 | 全部顶点权重为 1。独立机械件还可用 `rigid`。 |
| 生成器知道环和关节关系 | 按顶点索引排列的字典，例如 `[{"A": .7, "B": .3}, ...]` | 行数必须等于顶点数。拒绝非有限、负数、空行和未知骨，按强度截断后归一化。 |
| 尾巴、手臂、发束 | `skin.chain_weights(obj, r, bones, stations=None, smooth=False)` | 按最近线段投影到链长，最多相邻两骨影响。默认控制站在骨段中心，单一扭转链使用首尾端点。自定义站位在 [0,1] 内严格递增。自交或回折链请用显式环序。 |
| 快速预绑定 | `skin.bind(obj, r, bones=[...], falloff=4)` | 使用静止姿态世界坐标到线段距离的负幂。可用 `skin.distance_weights` 单独获取。相邻手指、贴身手臂会串权，先限制候选骨。 |
| 相邻壳层、弯曲肢体 | `skin.harmonic_weights(obj, {0: "A", 42: {"A": .2, "B": .8}})` | 沿网格边传播，断开的壳层不会互串。每个连通分量至少给一个钉点。肘膝推荐钉整圈，关节附近留出若干自由环。 |

调和权重求解固定顶点边界值下的图拉普拉斯方程，每条边的系数为世界空间边长的倒数。内部使用对角预条件共轭梯度，逐个骨名求解，只保留最强的若干影响，额外内存与边数和顶点数乘影响上限同阶。默认相对残差目标 `1e-7`、最多 512 轮。遇到折叠边、未覆盖分量、求解不收敛时拒绝生成结果。高密度、极长或稀疏锚定的表面可增加钉点或 `max_iterations`。这里实现的是边图调和插值，未实现体积笼或有界双调和优化。

`skin.audit(obj, r)` 读取实际顶点组，检查骨架修改器、无权重顶点、越界权重、最大影响数和归一化误差。数值合格仍需查看关节轮廓。`preserve_volume=True` 使用 Blender 的保体积模式。目标引擎走线性蒙皮时，在交付前另用 `False` 验证收缩。

**姿态修形。** `skin.corrective(mesh, r, "elbow", "Flex", {17: (.002, 0, .001)}, axis="X", start=.3, end=1.5)` 在 Basis 上添加网格局部、蒙皮前的稀疏位移，返回可继续雕刻的相对形态键。驱动器用指定局部轴的扭角在起止角之间线性激活，两端截断到 0 和 1。支持反向区间。顶点 17 必须存在。修形键驱动及 Blender 约束在目标引擎上的保真度需单独验证。

## 动作、采样与烘焙

对于左右对称的角色，可以把半个步态复制到另一侧。`capture` 读取约束之前的局部通道，默认跳过本库的扭转和齿轮输出。`mirror` 使用 Blender 的左右命名规则、静止骨轴和滚转来做骨架 X 平面反射。`pose` 在写入之前逐骨检查输入，接受部分骨骼或部分通道，返回写过的 F-Curves。下例假设 `r` 已有活动动作和成对的腿部控制骨。

```python
left = animation.capture(r, ["thigh.L", "shin.L", "foot.L"], frame=1)
right = animation.mirror(r, left)
animation.pose(r, 13, right)
```

左右命名例外可传 `pairs={"leftFoot": "rightFoot"}`。静止头尾必须镜像对称，父级关系和继承方式也应匹配。局部基底仅有符号变化时保留欧拉整圈数，滚转不对称时欧拉角会折回主值，连续旋转建议改用四元数轨道。会产生剪切的非均匀缩放会被拒绝。若要复制含约束的实际结果，先用 `bake` 在独立骨架上采样。

- `animation.clip(r, name)` 建立动作和活动对象槽位，默认保留虚拟用户，便于同一骨架保存多个动作。切换动作会保留未被新动作覆盖的姿态通道，应显式写首帧。在不同动作中保持同一骨骼使用同一种旋转模式。
- `animation.key(r, bone, t, rotation=(x, y, z), location=..., scale=..., interpolation="BEZIER")` 写局部通道。给 `quaternion=(w, x, y, z)` 时省略 `rotation`。用于 Blocking 可选 `CONSTANT`，匀速轴选 `LINEAR`。写完后用 `scene.frame_set(t)` 求值。单个四元数键的符号连续性由调用者保证。
- `animation.track(r, bone, "quaternion", samples)` 接受时间递增的 `(帧, 值)` 序列，用批量写入创建整条轨道，自动统一相邻四元数半球。通道还可选 `location`、`rotation`、`scale`。`replace=True` 允许覆盖该轨道的键。四元数轨道使用通道插值，未提供逐帧球面插值保证。
- `animation.curves(r)` 返回当前槽位的原始 F-Curves。`animation.retime(r, scale=1.5, pivot=1, offset=2, bones=["ear.L"])` 按基准帧重定时并移动手柄。`animation.loop(r)` 对至少两键的曲线增加循环修改器，各曲线周期取自己的首尾键。要同步循环需统一首尾时间和姿态，并另查切线。
- `animation.sample(r, frames, bones=[...])` 返回 `{帧: {骨名: 世界矩阵}}`。`animation.trajectory(r, bone, frames, point="TAIL")` 返回世界坐标列表。`point` 还可用 `"HEAD"` 或局部三维偏移。`animation.contact(r, "foot.L", range(3, 11), point=(0, .09, -.05), floor_z=0)` 检查已知着地区间相对首帧的水平滑动、离地与穿透。偏移应按足底实际接触点测量。采样后恢复原帧和子帧。
- `animation.audit(r)` 检查通道路径、骨骼旋转模式与曲线是否相符、时间、数值、关键帧手柄与驱动有效性。`animation.bake(r, range(1, 26), deform_only=True)` 把求值后的动作复制到新骨架，使用位置、WXYZ 四元数、缩放轨道。省略控制骨时重连到最近的保留祖先。烘焙会逐帧比较源与副本的骨世界矩阵，默认单元素误差上限 `0.0002`，实际最大误差保存在 `out["bp_bake_error"]`。局部剪切等不可表达变换超过容差时清除失败的副本。副本不含网格、形态键、控制器或弯曲骨细分。密集运动请逐帧采样，采样点之间的误差没有上界保证。

**子帧和重定时。** Blender 5.3.1 用 float32 存储键时间，并会自动合并过近的键。写入和重定时时，同一曲线的相邻存储时间差须大于 0.01 帧。`key` 和 `pose` 在完全相同的存储时间更新旧键。批量写入 `track`、`beats`、`two_bone_ik` 和 `bake` 时，输入时间需严格递增。比如 1、1.005、2 会在写入前报错。在第 1,000,000 帧附近，float32 的间隔已达 0.0625 帧。需要密集子帧时，把动作移到时间轴起点附近再编辑。

`animation.sample(..., include_object=True)` 同步返回 `(骨骼矩阵表, {帧: 骨架对象世界矩阵})`。`motion.inspect_mechanism(r, pivots, frames)` 使用每帧的骨架变换检查轴心、转轴、连杆长度、刚性和限位，适用于装在移动底座上的机构。

## 验证

在仓库根目录使用 PowerShell 运行。测试在独立的后台进程执行，不操作已打开的 Blender 文件。

```powershell
$blender = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_rig.py
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_rig.py -- --recipes
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_rig.py -- --sleepy
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_motion.py
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/bench_rig.py
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/bench_rig.py -- --vertices 100000 --bones 96 --frames 600
```

回归覆盖无效骨架与权重、重复绑定、相邻壳层、±90° 扭转后的实际顶点、独立腕驱动、修形键、保存重载后的驱动引用、齿轮多圈、铰链限位、刚体世界变换、重定时、循环、接触、滚转不同的姿态镜像和 IK 烘焙。追加 `--recipes` 还会对三个样例分别逐帧烘焙 73 帧并复查变形骨世界矩阵。

`--sleepy` 检查角色双手的自交和权重，并对 73 个整数帧逐帧读取蒙皮后的三角形。四指和掌心应压入握柄外包带并避开内芯，三爪应接合各自转轴并避开外壳，机械手应避开膝甲、裙、靴等指定部件。测试只覆盖列出的接触关系，未检测帧间运动、整体包裹和其他任意零件组合。

基准使用固定随机种子 42，生成无面的独立顶点，记录三次运行的中位毫秒数。`distance` 和 `bind` 是生成字典、显式写入的两个阶段。`auto_bind_including_distance` 是直接自动绑定的总耗时，内部按紧凑数组处理，已含距离权重计算。`track` 项写入 `骨数 × 3 × 帧数` 个标量键。`eval_10_frames` 触发十次依赖图求值，不含绘制、贴图或布料模拟。

`tests/test_motion.py` 覆盖运动骨架上的机构检查、足底固定、极点过轴、近远端超程、等长折叠、整圈转向及无效输入。Blender 5.3.1 本机实测，骨盆和骨架同时运动时，121 个半帧采样点的足底水平漂移上限为 `4.36e-7` 场景单位。机械臂整圈测试的最大末端误差为 `1.11e-6`，相邻局部四元数点积最小值为 `0.99957`。这些数值对应测试中的尺寸和轨迹。

## 参考与取舍

- [Blender Studio 的绑定流程](https://studio.blender.org/tools/pipeline-overview/asset-creation/rigging)和 [CloudRig 的分层控制](https://studio.blender.org/tools/addons/cloudrig/introduction)展示了由简单元骨架生成控制骨、再迭代权重与修形的流程。这里用直接可编辑的骨、约束和形态键复现相关工作步骤，无需安装 CloudRig。
- [Blender Studio 骨骼与约束教程](https://studio.blender.org/training/blender-fundamentals-45-lts/bones-and-constraints/)、[IK 手册](https://docs.blender.org/manual/en/5.2/animation/armatures/posing/bone_constraints/inverse_kinematics/introduction.html)和[旋转驱动的分解模式](https://docs.blender.org/api/3.6/bpy_types_enum_items/driver_target_rotation_mode_items.html)分别对应控制链、运动限制与扭转提取。具体求值通过本地 Blender 5.3.1 验证。
- [Blender 5.0 Python API 迁移说明](https://developer.blender.org/docs/release_notes/5.0/python_api/)说明旧版 `Action.fcurves` 的移除。本库经 `action_slot` 和 `channelbag` 访问曲线。
- [Kavan 等人的双四元数蒙皮](https://users.cs.utah.edu/~ladislav/kavan08geometric/kavan08geometric.html)分析了线性混合造成的旋转收缩。[Blender 骨架修改器说明](https://docs.blender.org/manual/en/5.2/modeling/modifiers/deform/armature.html)同时指出 180° 附近的保体积跳变风险。
- [libigl 的拉普拉斯与调和插值教程](https://libigl.github.io/tutorial/)、[Pixar 的 Harmonic Coordinates](https://graphics.pixar.com/library/HarmonicCoordinatesB/paper.pdf)和 [Jacobson 等人的 Bounded Biharmonic Weights](https://igl.ethz.ch/projects/bbw/)是不同精度与成本的参考。此实现限定在可直接从 Blender 读取的边图，复用其自带的 NumPy。

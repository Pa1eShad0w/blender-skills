---
name: blender-skills
description: 用可编辑的 Blender Python 原语制作角色、四足、机械或笔触造型，生成 UV、绑定、扭转修正、动作、混合 NPR/PBR 材质并做逐帧验收。适用于用户要求建模、K 动画、制作可复用资产或排查导出偏差。
---

把本文件所在目录当作工具库根目录。运行时需要 Blender 自带 Python 和 NumPy，已测 5.3.1。代码以米为长度，Z 向上，正面朝 −Y，.L 对应角色自身左侧（+X）。库内旋转用弧度，examples.common.pose 才接受角度。

## 在已有文件里工作

先用 Blender MCP 查看当前场景、模式和文件状态。通过 execute_blender_code 在对象模式下运行可信的 Python。将下列 root 换成本文件所在目录的绝对路径。导入本身不会生成物体。

```python
import bpy, sys
from pathlib import Path
root = str(Path.home() / "Repos" / "blender-skills")
if root not in sys.path:
    sys.path.insert(0, root)
from blender_primitives import live, asset, geometry, drawing, drapery, rig, skin, animation, surface
from blender_primitives import motion, profiles, exchange, contact
from blender_primitives.illustration import Draft
print([(c.name,c.get("bp_asset")) for c in bpy.data.collections if "bp_asset" in c])
```

用户需要现有样例时，运行 `a = live.generate("ember", location=(2,0,0))`，用 `info = live.summary(a)` 和 `print(info)` 返回集合名。支持 ember、piper、beacon、sleepy。后续调用用 `a = live.find(info["collection"])` 或传入记下的实际集合名，可能含 .001 后缀。用 `a.parts["brush"]` 访问稳定部件 ID。默认保留用户相机与时间轴。样例的摄影棚、Freestyle 和渲染设置只在独立构建的 .blend 里配置。

用户需要新作品时，按 [建模](docs/geometry.md) 或 [绑定](docs/rig.md) 组织自己的生成函数。可调用任意 Python，优先以函数及参数保存构造过程。用 `with asset.build(name) as a` 隔离新集合，`a.skeleton` 建骨，`a.part` 提交带唯一标签的部件，最后调用 `a.finish()`。在骨架物体变换不变的情况下，用 `with a.batch()` 批量绑定。未绑定静态物体可显式用 `a.finish(require_skin=False)`。不要把已有物件搬入失败时将回滚的集合。tools 里的后台构建、视频、布局、合批和回读测试会重置或打开场景，只在新的后台进程中运行。

## 选择参考与验收

- 先定剪影、深度、关节和接触区间，再加装饰。沿环扫掠、分叉、转轴和 UV 看 [geometry](docs/geometry.md)。弯曲表面的眉眼、纹章与气泡看 [Sleepy](examples/sleepy.py) 与 [材质和交付](docs/pipeline.md)。
- 身体蒙皮、骨骼局部 Y 扭转、IK、姿态镜像与烘焙看 [rig](docs/rig.md)。画 FK 动作时先写父级再用 motion.aim。移动父级时锁脚或固定握点可用 motion.two_bone_ik。铰链用指向转轴的骨局部 Y，写键用 `motion.beats(..., space="LOCAL")`。多次整圈不要依赖有 ±π 分支的 swing/twist。
- 检查静止网格、激活的整套 UV、变形权重和动作。抽取极姿和中间帧查看侧面与背面，重要变形用 geometry.audit_poses，站立用 animation.contact，机构用 motion.inspect_mechanism。不同部件间的碰撞需定义预期接触和避碰对。
- 贴面细节用 Draft.project、Draft.line 或 Draft.mount。弯曲的布料参考 [曲面布片](docs/drapery.md)。用 contact.audit 对指定的相交和避碰关系做抽样，留意完全包含在另一网格内时不会触发表面相交。
- 行走、跳步和根骨运动参考 [Stride](docs/stride.md)。先标脚掌支撑、离地和落地点，再算躯干与腿，最后做附件跟随。Stride 完整动作的导出范围为 `frames=(1,120), fps=24`，使用独立配方。
- 多足行走用 [gait](docs/gait.md) 定义步长、支撑相和各足极向。Trot 的导出范围为 `frames=(1,97), fps=24`。需要降低密集动作的编辑负担时，用 [reduction.simplify](docs/reduction.md) 保留原动作，锁定支撑期，重测世界空间的末端漂移。
- 标准资产每个网格保留一套编辑和渲染共用的 UV。避免在同一曲线上写入相距不超过 0.01 帧的两个键。刚体齿轮源骨用 XYZ 欧拉角，写键前先检查目标是否由驱动器控制。
- 保留 .blend 作为工程源，游戏侧导出另存 GLB。exchange.export_glb 默认按场景范围和帧率采样。导出这四个原始样例时显式传入 `frames=(1,73), fps=24`，避免当前镜头截断动作。用 [命令与复核方法](README.md) 在独立后台进程跑示例和验证。报告检查范围、单位、未验证的角度或引擎。不可把 Blender 专用线稿、程序色带或约束称为 glTF 运行时功能。

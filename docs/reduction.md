# 降低密集动作的编辑负担

[打开减键工程](../build/stride-edit.blend) · [原动作](../build/stride.blend) · [实测误差](../build/stride-edit.json) · [实现](../blender_primitives/reduction.py)

在 `Stride.Rig` 的动作编辑器中对比 `Piper.Stride.Edit` 和 `Piper.Stride`。前者在不改变足底支撑区间的前提下减少了上身、衣料和摆动腿的关键点。后者保留求解时的密集轨迹。示例视频和 GLB 使用原动作，动作编辑副本单独交付。

## 在其他动作中使用

打开原版 stride.blend，先按[主说明](../README.md)把仓库加入 Blender 的导入路径。以下代码复制当前动作，不切换时间轴，也不改原曲线。

```python
import bpy
from blender_primitives import reduction
from examples import stride

r = bpy.data.objects["Stride.Rig"]
keep = {
    "foot" + side: reduction.support(1, 120, [(a, b) for a, b, *_ in steps])
    for side, steps in stride.STEPS.items()
}
edited, report = reduction.simplify(
    r, name="Stride.Work", protect=keep, translation=.0002, angle=.001, scale=.001,
    precision={"chest": 2, "spine": 2},
)
print(edited.name, report)
```

用 `stride.select(r, edited)` 显示新动作，`stride.select(r, stride.FULL)` 返回原动作。完整交付版用[单独脚本](../tools/editable.py)调整了更多骨的误差预算。想在自己的骨架上操作时，改用相应骨名、帧段和静止姿态，不要套用本例的离地时刻。

- `support(first, last, swings)` 把离地开区间转成接触闭区间。比如脚在 7 帧离开、17 帧落下，保留 7 和 17。多个区间必须按时间顺序，互不重叠。也可以直接把 `{"hand.R": [(24, 41)]}` 传给 `protect` 来保护抓握段。
- `protect` 保护该骨及其所有父骨的原始线性段。区间边界落在两个键之间时，保留边界两侧的键。若有外部约束、驱动、IK 目标或平台运动，要另外保护对应控制源，或先烘焙。
- `bones` 可限制为骨名列表。`translation` 限制单骨局部位置向量差，`angle` 用弧度，`scale` 限制缩放向量差。`precision` 的值至少为 1，数字越大，分给该骨的容差越小。上游骨骼的角度偏差会在远端放大，适合给髋骨、胸骨和肩部更严格的限制。
- 只处理激活的单槽、单层、单片段动作。要求位置、欧拉角、四元数或缩放轨道分量完整且时间同步，使用线性键与常量外推。跳过被锁定、静音、带修改器或使用其他插值方式的向量组。保留动作原来的时间范围、已有其他轨道和通道分组。重写过的轨道不保留原键的选择和手柄属性。
- 默认先尝试直线，再尝试使用三次 Bézier 段。设 `cubic=False` 可只保留线性段。每一组向量的分量共用保留时刻。欧拉角不折回主值。相邻四元数应连续同号，有符号翻转会拒绝处理。可先用 `animation.track` 写入连续轨迹。

## 算法与限度

固定两端，在时间的三分之一和三分之二处最小二乘拟合两个自由手柄。分段减去原始线性轨迹，用细分后的 Bézier 控制向量凸包限制局部误差。超过预算时沿偏离弦线最远的原始节点切分，再分别拟合两侧。四元数的局部向量预算使用原轨迹最短模长和半角正弦换算。写入 Blender 后，按每个原始区间的四分点复核实际 F-Curve。超过预算就移除失败副本。

局部误差不能直接代表最终世界坐标的误差。交付验证在重新打开的工程中按半帧检查所有 124 个部件、支撑、取景和避碰关系。改了手柄或时间后仍须重测。这里的保证仅适用于采样点与所选支撑约定。

| 对比 | 实测 |
|---|---:|
| 标量关键点 | 13,656 → 8,624，减少 36.85% |
| 重写向量组 | 26 组，含 354 个三次区间 |
| 世界空间顶点样本 | 3,668,650 个，239 个时刻 |
| 最大 / 均方根位置差 | 1.453 / 0.146 毫米 |
| 最大偏差位置 | 第 75.5 帧，帽羽 feather0 |
| 支撑期最大水平滑移 | 原动作和副本均约 1.55 微米 |
| 指定的部件关系 | 每时刻检查 1,039 对，均未检出相交 |

## 复现

先在 build-local 中生成 [Stride](stride.md)。接着执行以下两行。生成器拒绝覆盖现有编辑副本。

```powershell
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/editable.py -- --out build-local
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_reduction.py -- --out build-local
```

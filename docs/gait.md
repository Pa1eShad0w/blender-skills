# Ember 的对角小跑与多足步态

[4 秒小跑](../build/trot.mp4) · [回望定帧](../build/trot.png) · [验收结果](../build/trot.json)

打开 [trot.blend](../build/trot.blend) 按空格播放。Ember 从画面右侧跑向左侧，中途向镜头扭头，两耳先后抖动，六段尾巴依次跟随。固定正交机位为 960 × 540。第 1 帧到第 97 帧相隔 4 秒，24 fps，根骨沿世界 −Y 前进 2.16 米。

| 动作 | 范围 | 用法 |
|---|---|---|
| `Ember.Trot` | 1–97 | 六个周期。左右对角组每隔 8 帧交换，时间轴上有落脚和转头标记 |
| `Ember.Listen` | 1–73 | 原来的原地聆听。切换时新增的腿部与根骨通道回到中立位 |

在摄影表的动作编辑器中选择 `Trot.Rig` 的动作并设置对应帧范围。若仓库根目录已在 Blender 的 Python 路径中，也可以用下面的代码同时切换动作和播放范围。

```python
import bpy
from examples import trot

trot.select(bpy.data.objects["Trot.Rig"], trot.ORIGINAL)
```

将第二个参数换成 `trot.FULL` 可切回小跑。[trot.glb](../build/trot.glb) 只包含小跑动作和角色。首尾姿势在扣除根骨平移后重合。要连续向前跑，下一段应累加 2.16 米位移，并让第 97 帧和下一段第 1 帧共用同一时刻。直接循环播放会回到原起点。

## 后台重建

在仓库根目录运行。生成器仅写入 `trot.blend`、`trot.glb`、`trot.json`，同名文件已存在时会停止。明确要替换时，在第一条 Blender 命令末尾加 `--force`。

```powershell
$blender = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/trot.py -- --out work/gait-local
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_trot.py -- --out work/gait-local
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/preview.py -- --source work/gait-local/trot.blend --frames work/gait-frames --width 960 --samples 16 --count 96
```

第二条 Blender 命令可省略 `-- --out work/gait-local` 来独立重建并验证临时文件。第三条输出 96 张 PNG，正好 4 秒。需要末端对照姿势时用 `--count 97`。

## 用自己的骨架

[gait.py](../blender_primitives/gait.py) 用平地匀速前进的周期规划各足的世界落点。给每条腿提供上段 → 下段 → 足骨的连续链。后腿可以在下段与足骨之间增加一段跖骨。多条腿可共用躯干，每个被求解的关节只属于一条腿。

以下代码可在一个新建的 Ember 骨架 `r` 上生成两周期基础动作。根骨采用 `profiles.quadruped` 的约定。美术版的身体表演与蒙皮调整见 [examples/trot.py](../examples/trot.py)。

```python
from blender_primitives import animation, gait
from examples import trot

cycle = gait.Cycle(period=16, stride=0.36, duty=9/16)
frames = [1 + i/2 for i in range(65)]
animation.clip(r, "TwoCycles")
inverse = r.data.bones["root"].matrix_local.to_3x3().inverted()
animation.track(r, "root", "location", [(t, inverse @ cycle.root(t)) for t in frames])
report = gait.solve(r, cycle, trot.legs(), frames)
```

1. `Cycle.period` 计同一只脚两次触地之间的帧数，`stride` 计这段时间的前进距离。默认沿 −Y 运动，`forward` 可指定其他水平向量。`origin` 是起始时整个角色的平移，`start` 为参考帧。
2. `Leg(end, foot, phase, pole)` 中的 `end` 是下段骨名，`foot` 是足骨名。落脚相位 `phase` 取值范围为 [0, 1)。`pole` 是相对于静止髋或肩的世界偏移，会跟随名义根骨平移。Ember 的前肘朝后，膝盖朝前，两者极向相反。
3. 每足可单独覆盖 `duty` 支撑占比，范围为 (0, 1)。`gait.sample(cycle, leg, t)` 返回支撑标记、步次、相对静止足骨起点的世界位移及两个角度。支撑期维持落点不动，摆动期用平滑三次函数向前过渡，另加两端斜率为零的抬脚弧。抬高量由 `height` 决定，`lateral` 沿上轴叉乘前进方向偏移，`pitch` 为脚尖先下压再上挑的弧度系数。
4. 三段腿指定 `pastern` 和摆角幅度 `rock`。先确定跖骨朝向，由脚踝目标减去跖骨向量得到跗关节目标，再调用 [双骨 IK](rig.md) 求大腿与小腿，最后补偿足骨旋转。支撑时跖骨仍可以转动，脚掌保持世界朝向。
5. 先给根骨和祖先骨打键，再求解四肢。每个目标必须可达。解算前会检查重复骨骼、关节连接、姿态与距离，超出可达范围会报错。调整躯干高度、步幅、支撑占比或跖骨角度后重算。已有四元数曲线需要明确传入 `replace=True` 才会被替换。返回值按足骨名保存每条链的采样与极向诊断。

骨架对象应保持单位变换，+Z 向上，足底在静止姿势与水平地面接触。腿链采用默认旋转与缩放继承，无约束或驱动占用旋转通道。输出为可编辑的局部四元数曲线，锁足成立于求解采样点。任意足数、相位组合和摆幅都需要另行检查平衡、足尖净空与肢体碰撞。此原语没有坡面探测、转向规划或动力学平衡求解。[测试脚本](../tests/test_trot.py) 另建了沿 +X 移动的六足骨架，三条两段腿与三条三段腿错开六个相位，供复用参考。

## 实测与检查边界

Blender 5.3.1 后台实测。Ember 保留原模型的 44 件网格、26 根骨骼和材质。小跑副本使用兼容 glTF 的线性蒙皮，固定肩部第一圈的权重，并沿后腿七圈分配膝关节和跗关节权重以防关节内侧折叠。原始 Ember 配方不变。

| 检查项 | 结果 |
|---|---|
| 每半帧取样，共 193 个时刻 | 各足 115 个支撑样本，同时至少两足支撑。脚掌与趾部最大水平滑移 0.36 微米，最大穿地约 0.09 微米 |
| 抬脚与关节 | 前掌最高 5.5 cm，后掌最高 4.6 cm。肘、膝和跗关节屈曲分别为 31.4°–82.7°、60.1°–107.5°、74.9°–108.2°，没有反折。任一骨骼半帧最大转角 8.33° |
| 整段形变与取景 | 五件柔性网格共 965 次自交与形变检查通过，最小画边余量约 4.9%。扣除位移后全身首尾最大顶点偏差 0.48 微米 |
| 部件相交 | 每个时刻检查 111 对部件。除原模型的髋尾连接处外，未检出相交 |
| 切回聆听 | 和同样采用线性蒙皮的原配方对照七个姿势，最大顶点偏差约 0.033 微米 |
| GLB 回读 | 固定首帧顶点映射。97 帧共 812,375 个顶点样本，最大位置偏差约 1.28 微米，最大 UV 偏差约 `2.98e-8` |
| 额外每四分之一帧取样 | 385 个时刻，比较支撑期足部全部顶点。BLEND 最大水平滑移和高度误差约 0.056、0.138 mm，GLB 回读后约 0.212、0.492 mm |

部件检查覆盖不同腿之间、脚与躯干之间、四肢与头部、项圈和尾巴之间，以及尾巴与头部、围领和双耳之间。髋尾接缝只容许两者起始面环和封口的相交。检查不穷举所有组合，也不保证采样间的连续无碰撞。GLB 采用整帧采样，其他播放器的插值误差可能不同。

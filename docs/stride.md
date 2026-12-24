# Piper 快步与跳步

[播放 5 秒动画](../build/stride.mp4) · [跳跃定帧](../build/stride.png) · [逐帧检查记录](../build/stride.json)

想手工改节奏时，可打开另外的 [stride-edit.blend](../build/stride-edit.blend)。它默认激活减键副本，仍保留以下四个原动作。[减键与误差](reduction.md) 说明如何保留支撑区间与复查误差。

打开 [stride.blend](../build/stride.blend)，按空格播放。默认镜头为 960 × 960 的固定正交机位，24 fps，120 帧，时长 5 秒。Piper 先快走四步，停下看向观众，蓄力小跳，落地后边跟步边挥手。根骨沿世界 −Y 前进 1.60 米。播放到结尾会回到起点，适合作为一次性表演。

## 切换动作

选中 `Stride.Rig`，在摄影表的动作编辑器中选择动作并设置播放范围。源文件保存了四个动作，[stride.glb](../build/stride.glb) 只导出完整表演。两段短动作保留各自的世界位置，共用一个衔接姿势。

| 动作 | 帧范围 | 位移 | 内容 |
|---|---|---|---|
| `Piper.Stride` | 1–120 | 1.60 m | 完整表演，时间轴标记起跳、落地与挥手 |
| `Piper.Quickstep` | 1–57 | 0.90 m | 预备换重心，快走四步后并脚 |
| `Piper.Skip` | 1–64 | 0.70 m | 蹲下、跳起、错脚落地、跟步和挥手 |
| `Piper.Greeting` | 1–73 | 0 m | 原地问候，原有控制器和新增控制器均有复位通道 |

如已将仓库根目录加到 Blender 的 `sys.path`，也可以在 Python 控制台同时切换动作和播放范围。

```python
import bpy
from examples import stride

stride.select(bpy.data.objects["Stride.Rig"], stride.SKIP)
```

## 修改步伐

[examples/stride.py](../examples/stride.py) 复用 Piper 的 124 件网格与原材质。在原骨架上增加帽子、帽羽、左右发束、飘带、衣摆共六根骨骼，局部重新分配相关附件的权重。帽羽和发束错开跟随重心起伏，衣摆在摆腿时略微上提和张开。原模型文件和原生成器保留不动。

1. 调整 `STEPS`。每行依次为离地帧、触地帧、落点累计前进距离、脚底离地高度和脚掌俯仰幅度。支撑阶段脚底位置与朝向固定。
2. 在 `_travel`、`_shift`、`_bob` 中调整前进、左右移重和起伏。先确定根骨、髋骨与上身动作，再求解双腿。不要让脚踝超出大腿和小腿的可达范围。
3. `_foot` 用旋转后的鞋底最低顶点反推脚踝高度。`_legs` 用 `motion.two_bone_ik` 每半帧求解一次，保持脚的世界朝向，再用实测残差微调目标。它只写局部四元数。 `reach="ERROR"` 会报告够不到的目标。
4. 调整 `_act` 的手臂弧线、转头、眨眼和附件延迟。重建后检查衣摆、手腕、膝盖及鞋底。需要手动修曲线时，完整动作中髋部以上以整帧为主，腿与脚掌每半帧有键。三个新动作各自保存曲线，修改一个动作不会自动更新其余动作。

## 后台重建与测试

在仓库根目录运行。首条命令只生成 `stride.blend`、`stride.glb` 与 [stride.json](../build/stride.json)。已有同名输出时默认停止。要覆盖这三个文件可在命令末尾添加 `--force`。

```powershell
$blender = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/stride.py -- --out build-local
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_stride.py -- --out build-local
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/preview.py -- --source build-local/stride.blend --frames work/stride_preview --width 960 --samples 16 --count 120
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/preview.py -- --frames work/stride_preview --count 120 --encode build-local/stride.mp4
```

第二条命令省略 `-- --out build-local` 时，会在 `work/` 下的临时目录独立重建并测试。第三条渲染 120 张 PNG。第四条编码为 MP4。导出用现有 PBR 分支，Blender 预览保留分层着色与摄影棚，GLB 不含灯光、地板和相机。

## 实测与边界

Blender 5.3.1 后台实测如下。数值仅适用于上述动作和尺寸。

| 检查 | 结果 |
|---|---|
| 239 个整帧与半帧时刻 | 左右脚支撑期最大水平滑移分别为 1.28 和 1.55 微米，最大穿地约 0.32 微米 |
| 跳步与取景 | 双脚同时离地时，较低一只脚的最大离地高度为 15.6 cm。固定机位最小画边余量为 6.1% |
| 指定部件间的三角面检查 | 每个时刻测试 1,039 对，未检出相交 |
| 11 件多骨权重网格 | 逐整数帧检查 1,320 次，均通过形变检查 |
| 切回问候动作 | 7 个关键时刻与原配方对照，最大网格位置偏差约 0.52 微米 |
| GLB 回读 | 固定首帧顶点映射，比较 120 帧共 2,543,520 个顶点样本，最大偏差约 0.015 mm，最大 UV 偏差约 `2.98e-8` |

指定部件包括两腿之间、两臂之间、手臂与身体及腿之间、腿与外套侧壁之间。袖笼的设计接缝、腿穿过的衣摆封口面不计入碰撞。检查没有穷举所有网格组合，也不覆盖半帧之间的连续碰撞。GLB 按整帧采样，各播放器的子帧插值可能不同。

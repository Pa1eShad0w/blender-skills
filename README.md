# Blender 建模与动画原语

用可读的 Python 程序生成可继续编辑的网格、UV、骨架、蒙皮、材质和动作。在 Windows 的 Blender 5.3.1 上验证。核心只依赖 Blender 自带的 Python、NumPy、bmesh、mathutils 和 glTF 导出器。

**先看作品**　[五段样片与逐帧播放](review.html) · [Sleepy 工程](build/sleepy.blend) · [正面表演](build/sleepy.mp4) · [360° 转台](build/sleepy-turntable.mp4) · [标准 GLB](build/sleepy.glb) · [合批 GLB](build/sleepy.compact.glb) · [UV 图](build/sleepy.uv.svg) · [逐帧验收](build/validation.json)

克隆仓库或解压后直接打开 `review.html`。用左右方向键逐帧看动作，点播放速度可切换半速和四分之一速。页面使用同一目录下的 `build` 文件，可以离线播放。

<p align="center"><img src="build/sleepy.png" alt="Sleepy 的 Blender Cycles 正面渲染，含机械爪、鼠骑手、龙头杖和虹彩气泡" width="36%"><img src="build/sleepy-side.png" alt="转台第 37 帧，斜侧" width="32%"><img src="build/sleepy-back.png" alt="转台第 109 帧，背面" width="32%"></p>

原始概念由用户提供。Sleepy 按示意图右侧的造型和姿势以实体网格重建，背侧结构、各部件深度、材料和动态由本项目设计。无需源图、联网服务或外置贴图。静帧用 Blender Cycles 和 Freestyle 渲染。打开工程，空格播放，F12 看当前帧。默认实体视图显示材质底色，线条和纸面效果在最终渲染里。要看骨架，在视口右上方打开叠加层双圆图标，从大纲视图选择 Sleepy.Rig 后切到姿态模式。

## 入口

| 需要 | 入口 |
|---|---|
| 在 Blender 或 MCP 中生成已有样例，保留当前文件 | [live.py](blender_primitives/live.py) 和 [SKILL.md](SKILL.md) |
| 建立双面曲面布片、披风和衬里 | [布片与搭接](docs/drapery.md) |
| 写新的几何、脊线、分叉、图集和验收规则 | [建模与 UV](docs/geometry.md) |
| 编辑控制骨、蒙皮、扭转、动作、姿态与关键帧 | [骨架与动画](docs/rig.md) |
| 调脚步、跳跃、锁脚、根骨运动和跟随动作 | [5 秒示例](build/stride.mp4) · [拆解和动作切换](docs/stride.md) |
| 把密集动作变成较少的可编辑关键点，保留支撑期 | [减键工程](build/stride-edit.blend) · [减键与误差](docs/reduction.md) |
| 按步长和相位控制多足步态 | [小跑动画](build/trot.mp4) · [四足与六足](docs/gait.md) |
| 从线稿到三维，设置材质、预留贴图、导出与验收 | [工作流和材质](docs/pipeline.md) |
| 优化单骨架色块资产的运行时批次 | [合批说明](docs/compact.md) |
| 查看同类工作、绘画原语论文、游戏开发者访谈与教程 | [技术调研](docs/research.md) |
| 重建全部文件、运行基准、确认误差和适用范围 | [验证记录与复现](docs/validation.md) |

### 当前 Blender 会话

以下代码可以放进 Blender 文本编辑器运行，或由 Blender MCP 的 `execute_blender_code` 执行。将 root 改为本机仓库根目录。在对象模式下执行一次会添加一个新集合。

直接使用 Blender 时不需要 MCP。已经启用 MCP for Blender 插件时，可在 3D 视口按 N，在 MCP for Blender 页选择 Connect to MCP server，交互结束后选择 Disconnect。只让可信的本地客户端连接。项目自带 [Codex 技能说明](SKILL.md)，不改全局技能设置。

```python
import sys
from pathlib import Path
root = str(Path.home() / "Repos" / "blender-skills")
if root not in sys.path:
    sys.path.insert(0, root)
from blender_primitives import live
a = live.generate("ember", location=(2, 0, 0))
info = live.summary(a)
print(info)
```

同一会话再编辑时，用 `a = live.find(info["collection"])` 取回对象，直接操作 `a.parts["brush"]` 或 `a.rig.pose.bones["head"]`。跨会话传入上次输出的实际集合名。同名集合会自动添加编号。生成器保留已有相机、时间轴和渲染设置。建议在独立工程里检查有专用布光的成片。导出这四个示例的完整动作时，给 `exchange.export_glb` 指定 `frames=(1,73), fps=24`。

### 第一个自定义动作

把下面这段接在导入仓库之后。生成一段扭动的椭圆截面软管。把长度、脊线、截面和站点参数改成手臂、尾巴或机械护套，就能保持同一套几何和绑定逻辑。

```python
from math import radians
from blender_primitives import asset, geometry, rig, skin, animation, surface

with asset.build("Flex") as a:
    r = a.skeleton([rig.Bone("roll", (0, 0, 0), (0, 0, .5))])
    helpers = rig.twist(r, "roll", count=4)
    tube = a.part("cuff", geometry.sweep,
                  [(0, 0, i/32) for i in range(17)], [(.09, .05)]*17,
                  up=(1, 0, 0), segments=24,
                  mat=surface.surface("Teal", "257583", cel=.6),
                  bone=lambda mesh: skin.chain_weights(mesh, r, helpers))
    animation.clip(r, "Flex.Turn")
    for frame, angle in [(1, 0), (13, 100), (25, 0)]:
        animation.key(r, "roll", frame, rotation=(0, radians(angle), 0))
    animation.loop(r)
    print(a.finish(resolution=2048, padding_px=4)["atlas"])
```

Python 是这套原语的通用计算层。可以用条件、递归、循环和自定义算法，直接操作 bpy、bmesh，或实现遵守 `op(name, *args, collection=..., **kwargs) -> Object` 的新构造器。资产上的标签用于定位部件，完整生成历史保存在源码中。不要执行来源不可信的 Python。

## 独立构建

以下是仓库根目录下的 PowerShell 命令。构建器只接受独立的后台进程。默认不会覆盖同名文件。下载含预构建结果的包后，建议像下面一样输出到新的目录。

```powershell
$blender = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/build.py -- --asset all --out build-local --preview --gpu --size 1600 --samples 24
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/layouts.py -- --out build-local
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/stride.py -- --out build-local
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/editable.py -- --out build-local
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/trot.py -- --out build-local
& $blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/compact.py -- --out build-local --asset sleepy
python tools/verify.py --blender $blender --out build-local --stride --edit --trot --compact --report build-local/validation.json
```

去掉 `--preview` 跳过渲染，去掉 `--gpu` 走 CPU。若只生成主样，仅执行前两行，并把 `--asset all` 改为 `--asset sleepy`。build.py 生成的循环均为 24 fps，第 73 帧是第 1 帧的闭合点，播放 1–72 帧恰好 3 秒。另行生成的 Stride 有 120 帧，Trot 在第 97 帧到达终点。各工程有独立 JSON 记录。合照使用三个独立资产各自的图集。视频重建与可选 Khronos 校验见[复现说明](docs/validation.md)。

| 样例 | 工程与程序 | 练习重点 |
|---|---|---|
| Sleepy | [工程](build/sleepy.blend) · [配方](examples/sleepy.py) | 概念图、睡眠呼吸、机械手、握杆、三段披风、鼠骑手、气泡 |
| Piper | [工程](build/piper.blend) · [配方](examples/piper.py) | 双足、视线和眨眼、挥手、三段前臂去扭转、发束 |
| Stride | [工程](build/stride.blend) · [配方](examples/stride.py) · [动画](build/stride.mp4) | 复用 Piper，快走四步、跳起、落地挥手，根骨前进 1.60 米 |
| Ember | [工程](build/ember.blend) · [配方](examples/ember.py) | 四足、耳朵、六段尾链的延迟与脚掌接触 |
| Trot | [工程](build/trot.blend) · [配方](examples/trot.py) · [动画](build/trot.mp4) | 对角步态、三段后腿与跖骨补偿，前进 2.16 米 |
| Beacon | [工程](build/beacon.blend) · [配方](examples/beacon.py) | 五个旋转关节、局部限位、刚性零件和轴心误差 |
| Team | [合照工程](build/team.blend) · [动画](build/team.mp4) | 三套独立资产在同一场景复用 |

![Piper、Ember 和 Beacon 的实际渲染](build/team.png)

## 适用边界

- 已验证的是程序生成的分件角色、四足与转轴机构。角色采用分件造型加局部连续蒙皮，未提供任意人体扫描的一键重拓扑、完整面部表情系统、全自动 IK/FK 切换或布料动力学。
- 基础材质预留标准贴图。GLB 采用金属度／粗糙度 PBR，保留骨骼动画。手绘轮廓、程序笔触、泡膜和自定义节点请看 .blend 或视频。目标游戏引擎仍需做自身的导入和着色检查。
- 标准资产每件网格只有一套 UV，编辑、渲染和导出使用同一通道，全资产打包为单个 1001 瓦片。标注的像素间距按指定分辨率计算。检查覆盖单件自交和显式声明的部件关系，不保证任意新姿态无穿插。
- 详见 [验证记录与复现](docs/validation.md)。程序运行性能、图集利用率和误差数字仅对应这批文件。

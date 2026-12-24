# 从参考图到能继续编辑的工程

先确定交付画面、世界尺度和关节，再选网格构造方法。角色在 Blender 里保留分件、骨架、约束、驱动和关键帧。导出时另存一份包含标准 PBR 和求值后动作的 GLB。项目使用 Blender 内置的 Python，生成程序可以按需增加分支、循环、数值计算和自定义函数。

## 1　把轮廓变成空间结构

[Sleepy](../examples/sleepy.py) 的输入是一张 3280 × 2352 的正面比较图。右侧形象是主要参照。生成程序记录测量和重画后的轮廓控制点，运行时不读取参考图。原图没有指定深度，每一件的厚度、截面、侧背造型和动作都是设计选择。

`Draft((2400,2070), .001)` 把像素坐标 `(u,v)` 和设计深度 `d` 转成 `((u-2400)*.001, d*.001, (2070-v)*.001)` 米。正视相机在 −Y 一侧。正深度向远，正 v 向下。可以用 `Draft.inverse` 反查造型点。镜头略向下看，拍摄中心是图面 (2440,1185)，正交长边跨度 2 米。更换参考图时按目标身高和画面高度重设比例。

| 任务 | 推荐方法 | 样例 |
|---|---|---|
| 头、腰、靴筒等多层横截面 | `Draft.shell` 自上而下给出中心、深度、横向和纵深半径、可选的 dv/du 斜率 | [脸、服装和靴子](../examples/sleepy.py) |
| 手套、发绺、绳子、爪尖 | `Draft.brush` 传每个结点的 u、v、深度和全宽。可调压扁、扭角、样条张力 | [手套和爪](../examples/sleepy_hands.py) |
| 贴合头盔的星章、眼睑、刺绣 | `Draft.project` 对支撑面建立深度采样器。`Draft.applique` 按轮廓贴合。`Draft.line` 沿插值后的每个站点贴合 | [帽带、发束和口袋](../examples/sleepy_back.py) |
| 垫圈、螺丝和绳头 | `Draft.mount` 在指定点求刚性坐标系，整组零件共用一次变换 | [曲面帽檐](../examples/sleepy_visor.py) |
| 鸟翼、围巾、皮革和厚布 | `drapery.panel` 从点阵和厚度场构造前后面与封闭侧墙 | [布片约定](drapery.md) 和[披风](../examples/sleepy_scarf.py) |
| 硬表面车削件及特殊曲面 | `drawing.lathe`、`geometry.bushing`、`geometry.loft` 和 `geometry.build_mesh` | [喇叭](../examples/sleepy_mouse.py) 和[龙头杖](../examples/sleepy_tool.py) |

### 可直接运行的曲面标记

先把仓库根目录加入 Blender 的 `sys.path`，见[主说明](../README.md)。下例构造一个带铜质铆钉和装饰线的曲面徽章。更改椭球半径后，重新执行会得到与新曲率匹配的笔触和铆钉。

```python
from blender_primitives import asset, geometry, surface
from blender_primitives.illustration import Draft

d = Draft((128,128))
with asset.build("Insignia") as a:
    enamel = surface.surface("Enamel", "286970", cel=.55, roughness=.38)
    brass = surface.surface("Brass", "F4B858", metallic=.8, cel=.17, roughness=.29)
    cap = a.part("hull", geometry.ellipsoid, (0,0,0), (.12,.062,.119),
                 segments=48, rings=24, mat=enamel)
    near = d.project(cap, lift=.4)
    a.part("swoosh", d.line, [(43,117,.8),(88,150,5),(166,142,7),(202,83,1)],
           near, samples=9, mat=brass)
    mount = d.mount(near, 167, 103, radius=5)
    stud = a.part("stud", geometry.cylinder, (0,.004,0), (0,-.008,0), .008,
                  segments=16, mat=brass)
    stud.data.transform(mount)
    stud.data.update()
    result = a.finish(resolution=1024, padding_px=4, require_skin=False)
    assert result["ok"]
```

采样器保存网格的静止快照。默认使用网格局部坐标，针对已摆放的静态物体可以传 `transform=obj.matrix_world.copy()`。修改支撑面后要重建采样器。正面和背面分别用 `side="FRONT"` 和 `side="BACK"`。正值 `lift` 沿视线向外，单位和 u、v 相同。射线没有命中时会报错。一个位置有多层网格时，只取选定侧最先命中的面。

`mount` 的 X 轴沿画面水平切线，Z 轴沿曲面向上，−Y 朝前。参数 `radius` 定义估算斜率的半间距。安装点过于靠近轮廓，差分的四个样本可能落空。先减小半间距，或换一张视图布置。铆钉应与底座有少量交叠，避免视角改变后漏出缝隙。沿曲线画线时还要核对全宽，半径比弯曲半径大的笔画会自交。

## 2　构造与运动的边界

- 先用 `profiles.biped`、`profiles.quadruped` 或 `profiles.mechanism` 把地标变成骨架。源脚本用米、弧度和 Z 向上。示例里的 `common.pose` 是单独的角度便捷接口。骨局部 +Y 从头指向尾。
- `asset.build` 创建一个新集合。部件以 `bp_part` 查找，改物体显示名称不影响这个标识。创建失败会清理新集合和专属子集合里的自有对象、所属动作和孤立数据，恢复原活动物体、选择集、帧和子帧。夹在失败构建中的独立同级集合以及仍被外部引用的子集合会保留。外部数据块的手工修改、第三方代码的副作用和文件写入不在回滚范围内。
- `a.batch()` 在骨架物体静止时缓存逆矩阵。批次结束检查骨架是否移动。先绑定再整体布置角色。轨道程序中的施力、随动和停顿用原生 Action 表达，便于动画师调整。运动父级下固定手脚请参见[两骨 IK 与姿态烘焙](rig.md)。
- 电子眼等刚性零件可用骨父级，或单骨 100% 权重。前臂、衣袖和尾巴用可控的骨链权重。先分离局部 Y 扭转，再对极限姿势做局部修形。标准样例关闭保体积模式，以便与 glTF 线性蒙皮比较。
- `a.finish()` 打包整个资产，复查几何、UV、权重和材质。关节变形用 `geometry.audit_poses`。参考[建模和 UV](geometry.md)。所有几何改动完成、最终图集固定后再开始画贴图。

### 声明应该相交和应该分开的部件

在生成或找回 Sleepy 的 `a` 后运行。下例检查握杆、披风和转轴。传入的帧可以包含小数。检测器按帧读取变形后的世界坐标，先剔除包围盒分离的组合，再用三角形 BVH 检查其余表面。

```python
from blender_primitives import contact
report = contact.audit(a.parts, range(1,74),
    touch=[("glove.palm","tool.grip.wrap4"), ("mantle","vest"),
           ("glove.talon0","glove.talon0.pivot")],
    clear=[("glove.palm","tool.grip.core"), ("glove.talon0","glove.guard")])
assert report["ok"], report["errors"]
```

`touch` 的定义是两组表面相交，适合略有搭接的接缝。`clear` 要求两组表面没有交线。漏在采样帧之间的接触、共面相切、完全包在另一密闭物体内的几何，或要求特定间距的装配需要另做检查。脚底位置用 `animation.contact` 单独测量。

## 3　固定材质与后续贴图

[BP.Hybrid.v1](../blender_primitives/surface.py) 使用可共享的节点组和独立的 Principled BSDF。首版默认不透明。十六进制色值按 sRGB 转线性，三元浮点按线性 RGB 读取。`cel` 控制相机可见的卡通着色比例。次级光线仍使用物理分支，避免发光式色阶给邻近表面染色。金属和玻璃一般保留更多物理分支。

| 调整项 | 对画面的作用 |
|---|---|
| `key` / To Light | 世界空间的明暗分界方向。独立于灯对象，改变场景灯具不会自动同步 |
| `shadow`、`cut`、`feather` | 阴影乘色、法线点积阈值、平滑过渡的半宽。脸部通常用较宽过渡 |
| `rim` | 掠射视角的冷色边光。它与外轮廓线分别控制 |
| `metallic`、`roughness`、`emission` | 物理分支的金属度、粗糙度、发光强度。带自发光图且强度为零时会将强度设置为 1 |

未来可调用 `surface.connect_maps(mat, base=..., orm=..., normal=..., emission=...)`，文件参数是 PNG 路径，可只传一部分。标准交付要求每个网格恰有一套活动 UV 并用于渲染，对应导出的 TEXCOORD_0。多套 UV 需先另存副本并明确保留哪一套。若要角落和背面继续保留颜料笔触，先接底色图，再叠加[程序材质效果](../blender_primitives/finish.py)。重新接底色图会替代 Cel 的 Base 输入。用[材质测试](../tests/test_exchange.py)生成的临时小图验证通道，不需下载贴图。

| 名称 | 色彩空间和约定 | 去向 |
|---|---|---|
| `base` | sRGB RGB | PBR 的 Base Color 与 Cel 的 Base |
| `orm` | Non-Color，R 遮蔽、G 粗糙度、B 金属度 | glTF Occlusion、Cel AO、PBR Roughness 和 Metallic |
| `normal` | Non-Color，+Y 切线空间 | PBR 和 Cel 的法线 |
| `emission` | sRGB RGB | PBR 的 Emission Color |

[Sleepy 的调色和线稿](../examples/ink.py) 使用固定生成坐标的颜料噪声、脸部椭球局部晕染和独立的泡膜高光，配合 Cycles 与 Freestyle。泡膜是单独的透明特例，GLB 使用普通 alpha 混合。该工程没有交付绘制过的外部贴图，GLB 也没有携带 Freestyle、卡通分段、程序笔触、灯光舞台或材质节点图。跨引擎保留相同笔触需另做着色器或烘焙。

## 4　交互和交付

在已有 Blender 工程中，先确认处于对象模式。调用 `live.generate("sleepy")` 只追加资产集合，保留镜头、渲染设置和用户时间轴。它不安装插件、不设置摄影棚也不保存当前文件。再次编辑前可通过 `live.find` 取回导入时报告的真实集合名。MCP 用于运行同一段 Python、读返回数据和查看视口。大批量构建、回读和渲染使用[独立后台命令](../README.md)，避免占用当前编辑会话。

[exchange.export_glb](../blender_primitives/exchange.py) 默认只导出资产集合中的直属网格、骨架和空物体。需要可见、可选、处于对象模式。只导出当前活动动作，按场景帧段采样。要在其他镜头里导出标准示例，显式提供源动作的帧范围和帧率。

```python
from pathlib import Path
from blender_primitives import exchange
target = Path(root) / "build-local" / "my-character.glb"
print(exchange.export_glb(a.collection, target, frames=(1,73), fps=24))
```

两端帧都参与采样，1–73 对应 3 秒。导出后恢复原时间轴、帧率基数、活动对象和选择。默认拒绝覆盖已有目标。构建时会临时切换到 PBR 分支，临时三角化多边面用于切线，导出后还原。含自定义法线的多边面应在制作法线前确定好三角化。平移、旋转或带对象动画的骨架保留根变换，避免导出时将其错误并入关节。GLB 使用 +Y 向上，重新导入时按 Blender 世界坐标比对。

需要直接在工程里编辑时打开分件版。需要减少材质切换时可使用[单网格合批版](compact.md)。两者均须针对目标引擎另做角色尺度、透明排序和实际绘制耗时测试。

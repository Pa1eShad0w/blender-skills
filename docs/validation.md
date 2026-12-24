# 验证记录与复现

本次在 Windows 的 Blender **5.3.1** 上做了两轮干净后台构建。第二轮跳过预览图，生成的 7 份 GLB 与 4 份 UV 边界 SVG 的 SHA-256 均与交付件逐一相同。这个结论只针对同机、同版本、这组输入。保存时间、机器相关设置、计时字段和渲染采样会影响其他文件。

[验收原始记录](../build/validation.json) · [主样构建记录](../build/sleepy.json) · [正面](../build/sleepy.png) · [斜侧](../build/sleepy-side.png) · [背面](../build/sleepy-back.png) · [360° 视频](../build/sleepy-turntable.mp4)

## 网格、骨架和图集

| 资产与记录 | 网格 | 静止顶点 | 三角形 | 骨数 | UV 岛 | 覆盖率 | 拉伸 P95 / 最大 |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Sleepy](../build/sleepy.json) | 528 | 83,108 | 164,120 | 39 | 1,683 | 59.20% | 1.59 / 3.56 |
| [Piper](../build/piper.json) | 124 | 15,350 | 30,204 | 30 | 347 | 64.02% | 1.59 / 2.55 |
| [Stride](../build/stride.json) | 124 | 15,350 | 30,204 | 36 | 347 | 64.02% | 1.59 / 2.55 |
| [Ember](../build/ember.json) | 44 | 6,630 | 13,084 | 26 | 118 | 60.35% | 1.73 / 3.07 |
| [Trot](../build/trot.json) | 44 | 6,630 | 13,084 | 26 | 118 | 60.35% | 1.73 / 3.07 |
| [Beacon](../build/beacon.json) | 66 | 5,166 | 10,100 | 5 | 202 | 61.05% | 1.27 / 1.60 |

六份资产均通过单资产、单 UV 层、1001 瓦片的检查。记录中无越界、反向、退化或重叠。Sleepy 使用 4096² 参考分辨率，其余使用 2048²，打包边距参数为 4 px。分辨率用于计算排布，当前没有外置成品贴图。拉伸统计使用三角面局部 UV 映射的最大、最小奇异值之比，1 表示该处各向同性。面积占用、方向性拉伸和接缝位置需分别评估。开始做贴图前，还要看棋盘格、低阶 mip 边界与岛外扩色。

单独在浏览器中打开 [Sleepy](../build/sleepy.uv.svg)、[Piper](../build/piper.uv.svg)、[Ember](../build/ember.uv.svg) 或 [Beacon](../build/beacon.uv.svg) 的 SVG。悬停岛上可看到部件 ID、岛序号、P95 和最大值。青、蓝、黄、红对应岛内 P95 不超过 1.5、不超过 2、不超过 3、超过 3。Stride 沿用 Piper 的图集，Trot 沿用 Ember 的图集。

## 运动与变形

- [Sleepy](../examples/sleepy.py) 的 39 根骨骼中有 36 根参与变形。4 个驱动器，42 条动画曲线，210 个键。在 73 个整帧样本上，握杆标记点最大相对偏移约 0.15 微米，鞋底漂移和循环首尾误差均为 0。29 件带混合权重的网格通过 2,117 次变形检查，体积比范围 0.964–1.034。
- [装配检查](../tests/test_rig.py) 逐帧核对 Sleepy 的 35 对搭接与 3,052 对避碰关系。分别检查扭转骨和腕部驱动、组合弯扭、修正形态键、链式与调和权重、齿轮和限位、镜像、IK 与烘焙。各测试的覆盖对象见源码，主样没有启用所有技术。
- [Stride](stride.md) 在 239 个整帧与半帧时刻检查支撑脚、取景和 1,039 对部件。根骨前进 1.60 米，落地前双脚离地高度最少的一侧峰值约 15.6 厘米。支撑期最大水平滑移约 1.55 微米。没有检出所选表面的相交。
- [减键副本](reduction.md) 将 Stride 从 13,656 个标量关键点减至 8,624 个。源动作与副本在 3,668,650 个网格顶点样本上最大位置差约 1.453 毫米，支撑脚滑移没有增加。这是修改动作曲线产生的近似误差，单独统计。
- [Trot](gait.md) 对角小跑前进 2.16 米，半帧采样时支撑足最大水平滑移约 0.36 微米。加密到每四分之一帧后，.blend 的滑移约 0.056 毫米，GLB 回读后约 0.212 毫米，最大高度误差约 0.492 毫米。整帧导出的插值细节不等同于源动作。另测六足骨架和两段、三段腿的组合。
- [接触检查](../blender_primitives/contact.py) 按声明的部件组合测试求值后的三角形表面。完全包含、共面接触、未声明的部件组合和采样时刻之间的穿插仍需另查。造型本身允许装配缝搭接。测试没有证明新动作始终无穿插。
- [会话测试](../tests/test_live.py) 在非空场景中覆盖重名集合、已有对象与时间轴、保存再读、带变换和动画的骨架物体，以及刚体与蒙皮混用。另有[构造失败回滚、曲面投影和变换后的接触测试](../tests/test_pipeline.py)。这些测试直接调用 Blender 的 Python 接口，不依赖正在运行的桌面 MCP 服务。
- 另用 MCP for Blender 2.7.0 和本机插件在独立、离线的 Blender 窗口完成真实连接测试。首次调用生成 Ember，第二次用集合名找回尾部网格并核对三个姿势、44 件网格、26 根骨和 118 个 UV 岛。场景原方块、30 fps、155 帧范围和第 13.5 帧均保留。测试结束后关闭临时实例。

## GLB 回读

[逐帧脚本](../tests/roundtrip.py) 先重开 .blend，保存求值后的世界坐标。清空测试进程，按相同帧率导入 GLB，禁止焊接分裂顶点。在部件内用首帧位置建立固定顶点对应关系，要求所有源顶点有映射，之后每帧沿用。保留接缝处分裂出的多个顶点，按源顶点双向核对面角 UV 集合，同时核对部件标签、三角形数、材质名称与动作起止。这里的计数单位是导出顶点乘以取样帧数。

| 文件 | 帧数 | 顶点样本 | 最大位置误差，毫米 |
|---|---:|---:|---:|
| [sleepy.glb](../build/sleepy.glb) | 73 | 9,421,380 | 0.001015 |
| [piper.glb](../build/piper.glb) | 73 | 1,547,308 | 0.003865 |
| [ember.glb](../build/ember.glb) | 73 | 611,375 | 0.000914 |
| [beacon.glb](../build/beacon.glb) | 73 | 660,285 | 0.000863 |
| [stride.glb](../build/stride.glb) | 120 | 2,543,520 | 0.014788 |
| [trot.glb](../build/trot.glb) | 97 | 812,375 | 0.001276 |
| [sleepy.compact.glb](../build/sleepy.compact.glb) | 73 | 9,421,380 | 0.001015 |

六份分件版合计 **15,596,243** 个整帧顶点样本。最大 UV 分量误差约 2.98 × 10⁻⁸。位置容差为 0.02 毫米，UV 容差为 2 × 10⁻⁶。另测[合批版](compact.md)的有向三角形、法线、切线、最终线性颜色、UV、材质、关节权重和动画数据。Khronos glTF Validator 对七份文件均报告 0 项错误、0 项警告，信息项数量见原始记录。

验证范围为 glTF 结构和 Blender 回读。没有在外部游戏引擎测试帧率、透明排序和子帧插值。标准 GLB 只携带 PBR 子集与动作。Blender 专用的手绘轮廓、颜料、泡膜和混合光照请看工程和本地渲染视频。[贴图通道测试](../tests/test_exchange.py) 使用临时图检查底色、ORM、法线、切线、自发光和导出后的状态恢复。

## 正面参考与成片

[剪影检查](../tools/silhouette.py) 使用用户提供的 3280 × 2352 比较图右侧，矩形为 (1750, 245) 至 (3130, 2125)。以 (2440, 1185) 为光学中心，正交长边对应 2000 个原图像素。没有做事后缩放寻优或非刚性配准。用边界中位数估算纸色，将相对背景的 RGB 最大通道差超过阈值的像素作为前景。

[记录](../build/silhouette.json) 中阈值 20、30、40 分别给出 **85.13%、84.68%、84.37%** 的前景交并比。这只是单一视角的面积重合。背景阴影、白色高光、半透泡泡和笔画均会影响掩膜。该值不能衡量美术品质或背面造型。图中未提供侧背与动作，这些部分由本项目补全。未打包用户原图，生成和播放均不需要原图。若有原图，可用带有 NumPy 和 OpenCV 的系统 Python 运行 `python tools/silhouette.py "原图.png" build/sleepy.png`。

[五段视频](../review.html)使用 Blender 渲染 PNG，再由 Blender VSE 编码为无声 H.264。交付件已逐帧解码检查尺寸、帧数、24 fps 帧率和帧间变化。Sleepy 两段预览另做了前景到画边的抽样间距检查。

装有 NumPy 与 OpenCV 时，可用 `python tools/check_media.py --out build` 复核成片。该脚本的尺寸、帧数与前景阈值针对本次样片设定。局部漏帧或动作观感还需人工查看。

| 预览 | 尺寸 | 帧数 | 说明 |
|---|---:|---:|---|
| [正面表演](../build/sleepy.mp4) | 1080 × 1490 | 144 | 6 秒，呼吸循环两次，镜头左右摆动 |
| [整圈转台](../build/sleepy-turntable.mp4) | 960 × 1324 | 216 | 9 秒，镜头绕三维模型一周 |
| [快步与跳步](../build/stride.mp4) | 960 × 960 | 120 | 5 秒，固定机位 |
| [四足小跑](../build/trot.mp4) | 1280 × 720 | 96 | 4 秒，六个周期 |
| [同场演示](../build/team.mp4) | 1280 × 720 | 72 | 3 秒，双足、四足、机械同场 |

## 性能记录

以下数据仅用于同机比较。Sleepy 构造约 3.71 秒，图集打包和初检约 1.89 秒，取自这次交付文件的单次生成。两者均不含启动、后续动作与变形检查、保存、导出或渲染时间。其余项目用三次运行的中位数。

| 工作负载 | 项目 | 用时 |
|---|---|---:|
| 196,096 个三角形的椭球 | 构造含 UV / 几何检查 / UV 检查 | 1,268 / 253 / 715 毫秒 |
| 20,000 个点、32 根骨 | 自动绑定，含距离权重 | 109 毫秒 |
| 32 根骨、600 帧、57,600 个标量键 | 批量写曲线 / 检查曲线 | 51 / 6.88 毫秒 |
| Sleepy，分件 / 合批 | Blender 重新导入 GLB | 1.731 / 0.571 秒 |

合批版本从 528 个网格、565 个 glTF 图元降至 1 个网格、21 个图元。图元数不能直接换算成目标引擎的绘制调用次数。详见[几何基准](../tests/test_geometry.py)、[骨架基准](../tests/bench_rig.py)与[合批比较](../tests/test_compact.py)。

## 复现命令

在仓库根目录打开 PowerShell。以下命令生成到新目录，保留包内的 build。若只验证交付件，可把验收命令的 `--out` 改成 `build`，报告路径仍写在新目录。构建和回读必须在独立进程运行。去掉 `--preview` 跳过静帧，去掉 `--gpu` 使用 CPU。安装 Node 验证器仅用于 `--khronos`，可以一起省略。

```powershell
$blender = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
$bg = @("-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", "-P")
& $blender @bg tools/build.py -- --asset all --out build-local --preview --gpu --size 1600 --samples 24
& $blender @bg tools/stride.py -- --out build-local
& $blender @bg tools/editable.py -- --out build-local
& $blender @bg tools/trot.py -- --out build-local
& $blender @bg tools/layouts.py -- --out build-local
& $blender @bg tools/compact.py -- --out build-local --asset sleepy
npm install --prefix work/validator --no-fund --no-audit --ignore-scripts gltf-validator@2.0.0-dev.3.10
python tools/verify.py --blender $blender --out build-local --stride --edit --trot --compact --khronos --benchmark --report build-local/validation.json
```

不读已保存资产时可单独运行 `python tools/verify.py --blender $blender`。每次失败均以非零退出码报告。不要在已经打开用户工程的脚本编辑器运行这些后台脚本。

### 重建镜头

接着在同一 PowerShell 窗口运行。默认跳过已存在的帧。修改机位、模型、尺寸或采样后请使用新目录，避免混用旧帧。已有同名视频默认拒绝覆盖。

```powershell
& $blender @bg tools/preview.py -- --source build-local/sleepy.blend --frames work/front --gpu --width 1080 --samples 12 --arc 34 --margin 0.05 --count 144
& $blender @bg tools/preview.py -- --frames work/front --count 144 --encode build-local/sleepy.mp4
& $blender @bg tools/preview.py -- --source build-local/sleepy.blend --frames work/spin --gpu --width 960 --samples 12 --turntable --margin 0.055 --count 216
& $blender @bg tools/preview.py -- --frames work/spin --count 216 --encode build-local/sleepy-turntable.mp4
& $blender @bg tools/preview.py -- --source build-local/team.blend --frames work/team --gpu --width 1280 --samples 10 --count 72
& $blender @bg tools/preview.py -- --frames work/team --count 72 --encode build-local/team.mp4
& $blender @bg tools/preview.py -- --source build-local/stride.blend --frames work/stride --gpu --width 960 --samples 16 --count 120
& $blender @bg tools/preview.py -- --frames work/stride --count 120 --encode build-local/stride.mp4
& $blender @bg tools/preview.py -- --source build-local/trot.blend --frames work/trot --gpu --width 1280 --samples 18 --count 96
& $blender @bg tools/preview.py -- --frames work/trot --count 96 --encode build-local/trot.mp4
Copy-Item -LiteralPath work/spin/frame-0037.png -Destination build-local/sleepy-side.png
Copy-Item -LiteralPath work/spin/frame-0109.png -Destination build-local/sleepy-back.png
Copy-Item -LiteralPath work/stride/frame-0071.png -Destination build-local/stride.png
Copy-Item -LiteralPath work/trot/frame-0043.png -Destination build-local/trot.png
```

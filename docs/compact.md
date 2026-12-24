# Sleepy 的单网格 GLB

精简版适合在运行时加载完整角色。它把所有部件合并成一个蒙皮网格，保留原骨架，移除逐件标签和原材质名称。需要单独隐藏部件、替换配件或重做材质时，请继续使用分件的 `sleepy.blend` 和 `sleepy.glb`。

## 复现

在仓库根目录运行。若 Blender 没有加入 PATH，可将 `blender` 换成安装目录中的可执行文件。每条命令启动独立的后台进程。生成精简版只读取 `build/sleepy.blend`，校验还会读取同次构建的 `build/sleepy.glb`。

```powershell
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/compact.py -- --out build --asset sleepy
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_compact.py -- --out build --asset sleepy --benchmark
node tools/validate_glb.cjs build/sleepy.glb build/sleepy.compact.glb
```

默认输出为 `build/sleepy.compact.glb`，已有同名文件时退出。显式加 `--force` 只替换精简版。省略 `--benchmark` 可跳过导入计时。独立的 Khronos 校验脚本依赖 `work/validator` 下的 gltf-validator，安装命令见 [validate_glb.cjs](../tools/validate_glb.cjs) 首行。

## 本机实测

Blender 5.3.1，动画第 1 至 73 帧。两个 GLB 均通过 Khronos glTF Validator，错误和警告均为 0。

| 指标 | 原版 | 精简版 |
|---|---:|---:|
| 网格 | 528 | 1 |
| glTF primitive | 565 | 21 |
| PBR 材质 | 340 | 17 |
| GLB 字节数 | 10,606,168 | 9,985,132 |
| 导出顶点 | 129,060 | 129,060 |
| 三角形 | 164,120 | 164,120 |
| 骨骼 / 动画通道 | 39 / 117 | 39 / 117 |
| Blender 导入耗时中位数，完整验收期间 | 1.731 秒 | 0.571 秒 |

在同一个后台进程交替导入两版，各三次。每次重置场景，计时只包含 glTF 导入操作。详见[验收原始结果](../build/validation.json)的 compact.import 字段。耗时会随机器负载、缓存和版本而波动。实际游戏中的绘制次数、GPU 帧耗时和透明排序取决于引擎、渲染通道与场景。合并部件会降低单部件剔除和独立选择的能力。

## 保留的数据

[compact.py](../tools/compact.py) 先在临时目录中调用项目的 PBR 导出器，再按 glTF 中实际写出的三角形分组。网格保持导出器生成的分裂顶点、索引绕序、UV、法线、切线与手性。骨节点的索引、层级和变换不变，逆绑定矩阵、动画采样时间、关键帧值与插值方式直接沿用。只有完成检查和写入后才将临时文件移到目标位置。

- 线性浮点 `COLOR_0.rgb` 等于原 `baseColorFactor.rgb` 乘以已有顶点色。无原始颜色层时使用白色乘数。龙头保留 1,662 个导出顶点上的 Patina 渐变。渲染端须支持 glTF 顶点色乘法。
- 粗糙度、金属度、双面标记、透明模式、不透明度、自发光颜色或强度不同的材质分开。泡泡仍是独立的 `BLEND` 图元，alpha 约 0.73。原版 PBR 回退中未包含的 Blender 描线、颜料节点和泡膜虹彩仍需查看原始场景。
- 每个顶点只有一个非零权重且该权重恰等于 1 时，该图元的权重可以用归一化无符号字节无损表达。混合权重按原 float32 存储。四个材质同时含这两种权重布局，因而共有 21 个图元。

## 验证和适用范围

[test_compact.py](../tests/test_compact.py) 独立读取两版 GLB。按三个 UV 角排序，逐个有向三角形比较位置、UV、法线、切线、有效线性 RGBA、关节和权重以及材质参数。本次上述最大差值均为 0。逆绑定矩阵和全部动画通道一致。

随后在 Blender 中求值源场景，清空数据并重新导入精简 GLB。利用单一无重叠图集建立一次固定顶点对应关系，跨帧保持不变。83,108 个源顶点对应 129,060 个导出顶点，73 帧共检查 9,421,380 个样本。最大位置误差约 0.00102 毫米，均方根误差约 0.00026 毫米，最大重导 UV 误差约 2.98×10⁻⁸。位置误差验收阈值为 0.02 毫米。

工具面向本仓库的单资产、单动作、单骨架、单位变换、线性蒙皮、每点最多四骨影响、单 UV 图集和静态色块 PBR 样例。支持一个半透明泡泡和名为 `Patina` 的 RGB 颜色层。不支持多骨架、骨骼父子挂接的刚体、双四元数蒙皮、额外修改器、形态键、实例、NLA 叠加、多 UV、贴图、任意材质节点或多个半透明图元。超出该范围时保留分件原版。校验脚本还会在内存副本上测试错误输入的拒绝路径。

# 有厚度的曲面布片

[`drapery.panel`](../blender_primitives/drapery.py) 适合围巾、披风、叶片、皮革饰边和沿曲面铺设的色带。提供一个规则的三维点阵即可生成闭合四边面网格。可沿两条边线插值生成每行，再按褶皱函数改变深度。

```python
import numpy as np
from blender_primitives import drapery, geometry, uv

v, u = np.mgrid[0:1:31j, 0:1:13j]
x = (.06 + .04*np.sin(np.pi*v))*u + .05*v
y = .04*np.sin(v*5.) + .012*np.cos(u*4.)
grid = np.stack((x, y, .4-.35*v), axis=2)
cloth = drapery.panel("Tail", grid, .012-.005*v, edge=.4)
assert geometry.audit(cloth, self_intersections=True)["ok"]
assert uv.audit(cloth, padding_px=4)["ok"]
```

## 几何约定

- 输入点阵形状为 `(行数, 列数, 3)`，至少两行两列。默认沿 +Y 轴加厚。正视图中，列向右、行向下。自定义 `axis` 时，列方向叉乘行方向须指向该轴。若布料翻转到背面导致投影折叠，应分成多片并分别指定轴向。
- `thickness` 是沿轴向的完整厚度，可传正数或能广播到整个点阵的厚度场。它与沿局部法线测量的厚度可能不同。`edge` 控制边缘厚度占比，范围为大于 0 且不超过 1。值为 1 时边缘保留原厚度。较小的值会按投影到外缘的最短距离向内平滑过渡，避免狭窄尖端突变。
- 点阵共 N 个点时，前 N 个顶点位于轴的负侧，后 N 个位于正侧，两面均按行优先顺序排列。两面各有一个连续 UV 岛，四条侧边分别展开。侧边的横坐标为投影轮廓弧长，纵坐标为真实轴向位置。正反面默认尝试局部松弛，峰值和平均拉伸均改善且无折叠时采用。可用 `relax=False` 保留平面投影。

## 分层和动画

[Sleepy 围巾](../examples/sleepy_scarf.py) 让橙色布面与三片绿色衬边共享同一弯曲函数，并在接缝处小幅搭接。装饰线通过 `Draft.project` 采样真实布面上的左右边界，正反两侧分别投影。布片和线条全部使用同一组三节骨骼的权重函数。该方法适合预先设计的运动轨迹，不求解布料动力学或自动避碰。

在仓库根目录执行 `blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_drapery.py`。测试覆盖厚度、绕序、UV、错误输入，以及 24 个部件在 73 帧的 1,752 次形变检查。独立围巾测试逐帧检查 23 对指定接缝或装饰与其支撑面是否仍有接触。这里允许指定部件相互搭接，未验证任意部件之间都不存在穿插。

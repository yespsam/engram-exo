# 延长探索方向后的行走与归档偏好 · 待用户确认

**两批都未达到采用条件，继续使用原行走规则。** 在相同训练历史、权重和探索步长下，令探索方向保持一段时间，两侧的典型完整停留都更接近真实单蝇。逐帧换边却更多，自己的归档和互换归档产生的偏好都没有达到原交接门槛。[运行前协议](ODOR_HEADING_PROTOCOL.md) · [评分 JSON](odor-heading/score.json)

## 同一分钟内的行为

模型每批取 64 条自己档轨迹。真实参照沿用已公开的 28 份单蝇记录。换边按逐帧跨越气味分界线计，另列在新一侧停满一秒才计入的次数。典型完整停留先在每条轨迹内取中位数，再在有完整停留的个体间取中位数；括号给出有效个体数与总数。离开率以该侧可观察到下一帧的累计秒数为分母。[原模型与实测的计数口径](ODOR_WALK_BOUT_RESULTS.md)

| 来源 | 换边/分钟 | 满一秒换边/分钟 | 高侧占时 | 高侧完整停留（秒） | 低侧完整停留（秒） | 高侧离开率（次/秒） | 低侧离开率（次/秒） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 初测 · 原规则 | 20.97 | 2.20 | 87.0% | 0.87（63/64） | 0.13（64/64） | 0.200 | 1.354 |
| 初测 · 候选 | 26.12 | 13.25 | 55.0% | 1.87（64/64） | 1.60（64/64） | 0.399 | 0.481 |
| 复验 · 原规则 | 18.88 | 1.95 | 87.9% | 0.57（63/64） | 0.13（63/64） | 0.177 | 1.321 |
| 复验 · 候选 | 24.11 | 13.23 | 54.7% | 1.97（64/64） | 1.63（64/64） | 0.368 | 0.444 |
| 真实单蝇参照 | 2.71 | 2.43 | 65.8% | 11.17（11/28） | 7.53（17/28） | 0.032 | 0.071 |

真实记录只有部分个体出现了首尾都可见的完整停留。较长的典型停留与更多换边可以同时出现：前者先在每只个体的完整停留中取中位数，后者统计整分钟的全部跨线。同一设定重用了两批既有模拟历史和同一组实测参照，结论只覆盖这个预先选定的 0.50 秒设置。

## 行为偏好是否跟着归档走

偏好指数从 −1 到 +1，正值表示在旧实例较常得到食物的气味侧花费更多时间。按原协议，旧实例和自己档均须至少 +0.30，两者均值差的绝对值至多 0.10，空档均值的绝对值至多 0.15，互换档至多 −0.30，且互换档的六个时间窗须逐对等于对侧自己档。

| 批次与目标气味 | 旧实例 | 自己档 | 互换档 | 空档 | 互换后与对侧六窗全同 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 初测 A | +0.148 | +0.154 | -0.045 | +0.056 | 32/32 |
| 初测 B | +0.032 | +0.045 | -0.154 | -0.056 | 32/32 |
| 复验 A | +0.103 | +0.036 | -0.154 | -0.056 | 32/32 |
| 复验 B | +0.081 | +0.154 | -0.036 | +0.056 | 32/32 |

两批的 A、B 目标均保留了换档后逐对一致的行为；旧实例、自己档和互换档的偏好强度三项均未达标。原模型此前的冷归档交接判定继续有效。本轮检验软件代理的行走规则，实测数据用于比较行为分布。[原模型交接结果](ODOR_WALK_HANDOFF_RESULTS.md)

## 封存与复算

依次公开了[协议](https://github.com/yespsam/engram-exo/commit/b462777b4af9ea8d759e03ea939baf6596219378)、[实现](https://github.com/yespsam/engram-exo/commit/bbe0b124aeef68c5e029dc2ed36f19e3c2dfc2ba)和[两批行为账本与封存回执](https://github.com/yespsam/engram-exo/commit/083c580208dd3ca1dab39038d920e66aaae7b58b)。评分前从封存提交提取回执，核对原六窗和自己档原逐帧侧别。另在空目录重放，两批四份行为文件、回执与评分均逐字节相同。独立按连续段复算了自己档的候选换边与高低侧完整停留。修改复验账本的预期摘要后评分退出码为 1，标准输出为空。

在仓库的研究用 Python 环境分开运行。第一次循环只生成旧实例与冷归档读端的行为，评分读取已发布的封存回执。

```sh
for batch in initial replication; do
  python -m tools.odor_heading source build/odor-heading --batch "$batch"
  python -m tools.odor_heading blind build/odor-heading --batch "$batch"
done
git show 083c580:docs/odor-heading/receipts.json > build/odor-heading/sealed.json
python -m tools.odor_heading seal build/odor-heading > build/odor-heading/replayed.json
cmp build/odor-heading/replayed.json build/odor-heading/sealed.json
python -m tools.odor_heading score build/odor-heading --receipts build/odor-heading/sealed.json > build/odor-heading/score.json
cmp build/odor-heading/score.json docs/odor-heading/score.json
```

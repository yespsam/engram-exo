# 杯子定位能否改善冷读取物 · 待用户确认

**两批均未通过采用门槛。** 初测换用定位器后，写入前多看对 2 张，按自己的冷归档多取到 2 次。独立复验的原图判断净增为 0，取物反而少 4 次。两批的错托盘率均超过原定 15% 上限。[运行前协议](CUP_LOCATOR_PROTOCOL.md) · [评分 JSON](cup-locator/score.json)

## 写入前，杯子在哪一侧

定位器只用上一轮的 384 张原片和杯框学习局部外观。权重冻结后才读取 104 张留出原片。亮度规则和定位器看同一份 48×16 灰度输入，没有真值框。每批 52 张原片，左、右各 26 张，固定猜一侧能答对 26 张。新增与丢失都按同一张图配对，镜像单列。[训练权重及训练清单摘要](cup-locator/model.json) · [留出原片、位置与输入摘要](cup-locator/sources.json) · [COCO 数据来源](https://cocodataset.org/#download)

| 批次与输入 | 亮度规则看对 | 定位器看对 | 新增正确 | 丢失正确 | 净增 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 初测原片 | 24/52 | 26/52 | 12 | 10 | +2 |
| 复验原片 | 25/52 | 25/52 | 16 | 16 | 0 |
| 初测镜像 | 24/52 | 29/52 | 15 | 10 | +5 |
| 复验镜像 | 26/52 | 23/52 | 14 | 17 | −3 |

复验的两种观察器各答对 25 张，具体错误并不相同。定位器纠正了亮度规则的 16 张错误，同时在另外 16 张原先答对的照片上报错。本轮没有把分辨率、训练集规模和模型结构分开干预，无法从这个结果判定哪一个限制了定位。[逐批配对计数](cup-locator/score.json)

## 冷归档能否帮助取物

每批 104 次计分机会，来自 52 张原片及其镜像。每次交接仍有 192 次首发和 64 次冲突优先 A 复测，其中 140 个首发槽装入两方法共用的均衡通信负载，取物统计只用预先选定的 52 个照片槽。近侧、远侧身体朝向分别评分，本轮两种朝向的下列计数均相同。表内每行只计一种朝向。[评分与朝向拆分](cup-locator/score.json)

| 批次 | 观察器及档案 | 取到 | 错托盘 | 同侧夹空 | 弃抓 |
| --- | --- | ---: | ---: | ---: | ---: |
| 初测 | 亮度 · 自己档 | 35 | 50 | 3 | 16 |
| 初测 | 定位器 · 自己档 | 37 | 41 | 9 | 17 |
| 初测 | 定位器 · 互换档 | 36 | 46 | 5 | 17 |
| 初测 | 无档 | 45 | 52 | 7 | 0 |
| 复验 | 亮度 · 自己档 | 32 | 43 | 3 | 26 |
| 复验 | 定位器 · 自己档 | 28 | 43 | 6 | 27 |
| 复验 | 定位器 · 互换档 | 39 | 34 | 4 | 27 |
| 复验 | 无档 | 46 | 52 | 6 | 0 |

- **更换观察器的收益。** 同样使用自己档，初测新取到 10 次、丢失 8 次，净增 2 次；复验新取到 16 次、丢失 20 次，净减 4 次。协议要求两批各朝向均净增。[配对数](cup-locator/score.json)
- **对照收益。** 原门槛要求自己档相对无档、互换档的取到率各提高至少 10 个百分点。初测的定位器相对无档少 8 次，相对互换档多 1 次；复验分别少 18 次和 11 次。两批均未达标。[门槛与计数](cup-locator/score.json)
- **错误从哪一步开始。** 定位器初测实际伸手 87 次，伸错 41 次（47.13%），其中 35 次在写入前已看错、6 次原先看对而通道反向。复验实际伸手 77 次，伸错 43 次（55.84%），分别为 39 次和 4 次。两批均超过 15% 上限。两种朝向均正确执行了冷档里的方向与弃抓指令，动作映射错误和未知冒抓均为零。[错因及门槛](cup-locator/score.json)

本轮只测了这一个冻结定位器、同一来源的照片和软件接触模型。它给出了输入误判、传输误差和动作结果的逐槽记录。实体抓取和人的记忆不在本轮测量范围内。

## 复核顺序与命令

[先登记协议](https://github.com/yespsam/engram-exo/commit/057c8a756ad58d4062990096edf19279b0976f95)，再[锁定代码和训练权重](https://github.com/yespsam/engram-exo/commit/49b5cec676c82c6fcffad57f95d6d8d0b0d9e2fa)、[锁定留出照片](https://github.com/yespsam/engram-exo/commit/19c47a26bf5445f0d328e837f35de5752b6a1999)，最后[封存两批盲动作及独立参照](https://github.com/yespsam/engram-exo/commit/4b222467da2e35cabb253f9b8715293c60e021de)并评分。仓库只发布来源、哈希、权重、实验记录与评分；重放时从 COCO 取原片。

从原片重放后，两个观察器在两批的 16 份日志及回执、最终评分 JSON 均与封存版本逐字节一致。对盲动作副本追加一个字节后，评分程序报错退出，标准输出为空，也未生成评分文件。

在研究用 Python 环境中运行。仅复算封存日志用 `cup-locator-score`，从原片重放用 `cup-locator`。两条命令最后都逐字节比较评分 JSON。

```sh
python -m pip install -r tools/research-requirements.txt Pillow==11.3.0
make PYTHON=python cup-locator-score
make -j2 PYTHON=python cup-locator
```

重新训练权重、从官方标注重建名单，在独立目录复核摘要。

```sh
python -m tools.cup_locator train build/photo-intake docs/photo-tabletop build/cup-locator-fit/model.json
cmp docs/cup-locator/model.json build/cup-locator-fit/model.json
python -m tools.cup_locator_trial prepare build/photo-intake build/cup-locator-sources
cmp docs/cup-locator/sources.json build/cup-locator-sources/sources.json
cmp docs/cup-locator/source-receipt.json build/cup-locator-sources/source-receipt.json
```

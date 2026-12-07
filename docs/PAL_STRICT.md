# 学过的搭配相同，开口前脑电能否辨别这次说了哪个词？

严格组从 2 人 5 题扩大到 **4 人 7 题**。新增两人各做一题，脑电配对成功 **1/2**。合并原来的五题，脑电答对 **3/7**，随机配对期望 3.5 题。先计算每人的正确率，再给四人等权，结果为 **50%**。这批数据没有显示稳定超过随机的识别能力。[评分前的登记和镜像清单](https://github.com/yespsam/engram-exo/blob/bfce6e49ecdc671ee66446c1452dce0344efbeed/docs/PAL_STRICT_PROTOCOL.md) · [逐人结果](pal-strict-result.json)

## 两道新增题

每题都给出两段开口前的颅内脑电和两个已知词，让程序把词配回对应的试次。两次提示和正确搭配都相同，学习列表也无法决定哪次说了哪个词。脑电窗口为标注开口前 750 至 250 毫秒。参考来自同一人、同一场录制的其他提示和列表。窗口、五个频带、计算相似度和选择两词配法的规则均沿用上轮。

| 两次都看到的提示 | 两次都学过的搭配词 | PAL1 实际口述 | PAL2 实际口述 | 脑电的配对 |
| --- | --- | --- | --- | --- |
| FOOD | CORD | CORD | CART | 正确 |
| OAR | BOY | BOAT | BOY | 配反 |

两人均为首次进入严格组，以前参加过一般组。FOOD 题的一段 PAL1 记录曾用于一般组，OAR 题的 PAL1 测试窗口未在上轮已登记试题或参考中使用。两个 PAL2 窗口和两道跨任务配对均为新增。旧五题的测试、参考和预测逐项保持一致。[揭晓前的预测](https://github.com/yespsam/engram-exo/blob/2f9f4662a8067a3187725dbb65a511522d8ce929/docs/pal-strict-choices.json)

| 组别 | 人数 | 题数 | 脑电答对 | 随机期望 | 按人等权正确率 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 上轮严格组 | 2 | 5 | 2 | 2.5 | 50% |
| 新入严格组 | 2 | 2 | 1 | 1 | 50% |
| 全部 | 4 | 7 | 3 | 3.5 | 50% |

合并后，相对随机配对的单侧逐人符号翻转 p = 0.6875。学习情境在七题上全部打平，仅依发声延迟得 1 分。本轮正确答案取每次最先说出的词；可验证的是两个候选口述词与脑电窗口之间的对应。即使辨别成功，开口前也可能包含言语准备。

## 哪些记录能增加参与者

PAL2 有 20 人的 26 张事件表。25 场有双极元数据，从中筛出 108 张学习和提问均标记为无刺激、且整张没有刺激事件或活动标记的列表，共 259 次合格口述。PAL2 会话的其他列表可以包含刺激，因此本次成绩限于来自这些会话的无刺激列表。[PAL2 任务说明](https://github.com/OpenNeuroDatasets/ds005494/blob/7a7e5916a6bc5a0f6686f2d089e3faaf222b417b/README)

| 同提示、同搭配、口述不同且列表线索打平的组合 | 仅 PAL1 | 加入 PAL2 后 |
| --- | ---: | ---: |
| 原始组合 | 106 | 112 |
| 两词都缺其他提示下的口述参考 | 28 | 28 |
| 只有一个词有参考 | 65 | 68 |
| 两词都有参考，但分属不同场次 | 6 | 7 |
| 两词都有同一参考场次和共用导联 | 7 | 9 |
| 每人每提示只留一题后 | 5 | 7 |

112 个组合来自 10 人。只有 4 人的题目满足全部参考条件。我们额外核查了这 10 人在无刺激自由回忆数据 FR1 中的覆盖。6 人有记录，共 8 张事件表；在同一场自由回忆中真正说过一题的两个候选词的，仅有一位已进入严格组的人。按这个必要条件也无法再增加一人。分类自由回忆 catFR1 的对应发布版目录里没有这 10 人的事件表。这两项核查仅用于判断参考词覆盖，未纳入脑电成绩。[FR1 逐表指纹与计数](pal-strict-coverage.json) · [FR1 发布版](https://github.com/OpenNeuroDatasets/ds004789/tree/d11145061fdd9b8996ce0ccd5ef30690bca560f6) · [catFR1 发布版](https://github.com/OpenNeuroDatasets/ds004809/tree/2af9e88db8d4517883dd71733b5be654aa80f088)

另一项多语言人类颅内脑电数据报告 6 人重复过词对提示回忆任务，并提供具体词、口述及时间标注。数据集采用 EBRAINS 数据使用协议。该数字仅表示重复任务的人数，本轮没有取得并逐题筛查这批记录。需要核对两次是否都是相同的视觉提示、同一搭配、出现两种实际回答，以及两词是否另有同人参考。[研究论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC12119873/) · [EBRAINS 数据集](https://doi.org/10.25493/4FZH-ZCG) · [后续公开资料与口述参考核查](PAL_MULTILINGUAL.md)

## 复算

前一轮的 10 枚 PAL1 镜像逐字节复用。两枚新增镜像来自不同于对应 PAL1 录制的 PAL2 EDF；按发布版指纹核对原文件，再从 EDF 字节独立回读两枚镜像的全部 36 个窗口，重算开口时钟和五频段特征。另一个程序从事件表重建全部七道题、候选和参考，独立重现了预测、得分及逐人符号计数。[新增 EDF 来源与散列](../tools/pal-strict-sources.json) · [筛选和评分程序](../tools/pal_strict.py)

解压复算包，在仓库根目录执行下列命令。包中包含公开事件和采样元数据、12 枚模拟芯片镜像、计划和锁定结果，另附 FR1 覆盖核查所用的 8 张公开事件表。

```sh
python -m tools.pal_strict enroll 解压目录
python -m tools.pal_strict plan 解压目录 > plan.json
python -m tools.pal_strict freeze 解压目录 plan.json
python -m tools.pal_strict predict 解压目录 plan.json > choices.json
python -m tools.pal_strict score 解压目录 plan.json choices.json
python -m tools.pal_strict_coverage 解压目录 解压目录/fr-events
```

需要从 EDF 重建镜像时运行 `python -m tools.pal_strict seal 解压目录 EDF目录`。本次复算使用 NumPy 2.0.2、SciPy 1.13.1；读取 EDF 使用 pyedflib 0.1.42。

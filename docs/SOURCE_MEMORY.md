# 来源记忆实验 v1

验证的问题是：参与者第二次看到一个物品词时，作答前的脑电是否携带它最初所属房间的信息？客观房间和本人报告分别计分。当前已验证浏览器任务、采样链路和盲测程序，尚无本协议的真实参与者脑电结果。

## 体验两场实验

在仓库根目录运行 `make source-task`，打开 [本机实验页](http://127.0.0.1:8742/)。选择「行为演练」即可体验。这个模式只导出行为记录，程序会拒绝把它当成脑电会话。浏览器仅将匿名配对码和配对组保存在本机，下载文件也由本机保存。

1. 在标定场记住 16 个物品词及其房间，每个房间各 8 个。房间使用名称和两种背景提示。每个词呈现约 1.7 秒，随后显示十字。实验者按平衡表为参与者选择组别，组 2 对调全部配对。
2. 进入回想阶段后，物品以新的随机顺序单独出现。约 1.2 秒后才显示两个房间和「不记得」。两个房间的按钮位置每个试次重新随机化。切换标签页或按 Esc 会中止本场。
3. 下载评分键。它含物品、客观房间、本人答案、选项位置与浏览器计划时间和帧时间。刷新后选择盲测场，沿用同一配对码和组别，在独立场次使用另一套 16 个物品。匿名试次 ID 每场重新随机生成。

## 接入同步信号

有适用的独立采集设备时选择「外接脑电与光敏同步设备」，在开始前下载同步清单。清单含场次、配对码、阶段和按呈现顺序排列的随机 ID。物品和房间仅写入评分键。

回想词出现时页面右下角的光敏同步块变白，选项出现时变黑。用采集设备的辅助通道记录光敏信号，与 EEG 共享采样时钟。设备桥输出已经判定高低电平的 TTL 序列，列名严格为 `sample,uv,optical`。采样号从 0 连续递增，`uv` 为统一参考的 Pz 微伏电位，`optical` 为 0 或 1。第一次亮起前至少记录 200 ms 基线，并记录到最后一次下降沿之后。标定场和盲测场保持导联、参考和采样配置一致。

```sh
python3 -m source_memory ingest CAL-MANIFEST.json cal-stream.csv data/source/cal --rate 256
python3 -m source_memory ingest EVAL-MANIFEST.json eval-stream.csv data/source/eval --rate 256
```

输入使用 `-` 可接收设备桥的有限标准输入流。每场生成 `record.exo`、`edges.csv`、`epochs.json`。16 对光学边沿须齐全，每个高电平须在 1.10–1.35 秒的采样边界内。丢样、额外脉冲、窗口重叠、缺失下降沿或来源不匹配会使导入失败。每一份同步清单必须由操作者配对到同一场实际采集文件；电平信号自身不带场次身份。实机试验还需测量光敏同步块与屏幕中央刺激之间的扫描延迟和抖动。可用同一服务内的双探头校准台进行体外测试。[同步校准和报告解读](OPTICAL.md)浏览器帧时间只用于诊断，不能代替这个测量。

EXO1 继续承载波形。来源记忆事件由版本化清单和边沿文件解释，事件栏为空。若已持有 EXO1 文件及设备采样时钟的边沿，可直接执行：

```sh
python3 -m source_memory epochs data/source/eval/record.exo EVAL-MANIFEST.json data/source/eval/edges.csv data/source/eval-epochs.json
python3 -m engram program data/source/eval/record.exo build/source-eval.nor
build/exo-robot build/source-eval.nor
```

镜像中的标签形如 `sm-<16位场次编号>:Pz`。机器人端仍回放电位波形，房间预测在主机评分链路中产生。重建实验必须随波形保留对应的清单和边沿。

## 冻结模型、预测和揭盲

```sh
python3 -m source_memory fit data/source/cal/epochs.json CAL-KEY.json data/source/model.json
python3 -m source_memory predict data/source/model.json data/source/eval/epochs.json data/source/predictions.json
python3 -m source_memory score data/source/predictions.json EVAL-KEY.json data/source/score.json
```

由采集人员保管同步清单，由评分人员单独保管留出评分键。将模型和留出 EEG 窗交给预测端；冻结预测文件后再交评分人员。文件分离支持盲测，同一台电脑的文件权限由实验者负责。预测文件含模型和 EEG 窗的摘要，评分记录预测文件的摘要。

- EEG 窗取刺激前 200 ms 至刺激后 800 ms，终点不含。逐个试次去除前 200 ms 均值，在 200–400、400–600、600–800 ms 三个窗各求平均，得到三个微伏特征。峰峰值大于 150 µV 时拒判。
- 标定端按客观房间计算两个类别的特征中心。预测端选择欧氏距离较近的中心，完全等距时拒判。每个输入试次只允许随机 ID 和波形。严格检查配对码、不同场次、标定与评估方向、采样率、数据来源和试次数。
- 报告包含按客观配对统计的混淆矩阵、拒判数、覆盖率、已判定试次的平衡准确率，以及预测与本人选择一致的数量。「不记得」单独统计。当某个房间全部拒判时，平衡准确率记为空值。

## 无设备复验

```sh
make source-demo
make test
python3 -m source_memory ingest build/source-demo/evaluation-manifest.json build/source-demo/evaluation-stream.csv build/source-import --rate 128
```

合成夹具故意注入正负两种波形，供验证帧切割、分类和揭盲。以不同测试覆盖答案交换、预测输入私带标签、设备丢样、按键后信号污染、拒判和错配场次。它的准确率只用于程序回归。

## 尚待验证

现场采集前先用台架信号源验证采样标定和屏幕光敏同步。真实参与者数据要在获得适用批准与同意后采集。正式分析还需多个独立场次或参与者、按组置换与区间估计、眼动和动作对照，以及物品词特征的对照。当前两套固定词表用于原型验证，词频、视觉特征和熟悉度仍需匹配。一个场次的分类结果不足以证明能够重建个人往事。

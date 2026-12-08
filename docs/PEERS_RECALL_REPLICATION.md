# 在新参与者中复验开口前脑电的增益

这 116 题已开封，逐题预测和答案可按原提交的哈希独立复算。[公开账本、答案及核验方法](open-ledgers/README.md)

上一轮 23 人的 46 道具体词二选一，行为模型答对 23 道，加入开口前脑电后答对 24 道。本轮使用同一项 PEERS 实验中尚未用这两套模型评分的参与者，每个人仍有 8 条个人早期训练记录和两道较晚的测试题。[原盲测报告](PEERS_RECALL_BLIND.md) · [早先固定的完整题目清单摘要](peers-concrete-recall-inventory.json)

## 提取新组波形前固定的规则

1. 使用先前登记的“相同呈现先后顺序”组，完整排除上一轮严格组的所有人员。保留原先为每人选定的两个测试列表和八张训练列表。测试词均出现在两张较晚列表中，一次先说甲、另一次先说乙，两个词在两张列表中的相对顺序一致。新组的逐词确切位置和开口延迟可以变化。由此形成同一数据集内、人员不重叠且任务匹配程度较宽的复验。
2. 复用原来的行为模型、个人脑电权重拟合、干扰词、窗口、频带、纳入通道及决策阈值。波形解析沿用上轮已核实的带 EEG 类型前缀的通道名匹配。报告每人两张列表的开口延迟差，以及两词呈现位置变化较大的那个差值。上述信息只用于描述试题。
3. 先公开锁定全体试题的摘要，再分别封存模型输入与口述答案。预测程序只接收输入、学习事件、回忆开始标记和脑电。发布全部逐题预测的 SHA-256 摘要后才评分。以本组完整题数为分母，遇到数据读取或校验失败时核查原始记录，记录缺失情况。人员级题目、脑电和逐题答案均存放在本地。
4. 主指标为相同题目中加入脑电后净多答对几题，另列改对、改错、都对及都错的数目。按人重抽样给出差值的描述性 95% 区间，在人内交换两模型标签计算单侧精确 p 值。以净增且 p≤0.05 为本组改善门槛。两组分别报告，不合并判断门槛。评分后从记录字节独立复核模型选择。


## 开封结果

58 位新参与者的 116 道题全部计分。行为模型答对 **72/116（62.07%）**，加入开口前脑电、与两个候选词的学习脑电作比较后答对 **69/116（59.48%）**，净少答对 **3 题**。

| 同一道题的结果 | 题数 |
| --- | ---: |
| 两种模型都对 | 59 |
| 行为模型错，加入脑电后对 | 10 |
| 行为模型对，加入脑电后错 | 13 |
| 两种模型都错 | 34 |

按人看，8 人各多答对 1 题，7 人各少答对 1 题，2 人各少答对 2 题，41 人持平。准确率差为 **−2.59 个百分点**，按人重抽样的 95% 区间为 **−11.21 至 +5.17 个百分点**。预设的“加入脑电后改善”单侧配对交换检验 p=0.7952。上轮严格组的净增 1 题没有在这批人身上重现。区间仍容许小幅增益，两次测试都未显示用当前方法加入脑电可以稳定提高正确率。[开封评分](peers-recall-replication-result.json)

本组 58 对中有 8 对的两个目标词分别处于相同的六词区间，有 20 对开口延迟相差至多一秒，同时满足这两项的为 0 对。每对取两个词中较大的呈现位置变化，其中位数为 9 个位置；两次开口延迟差的中位数为 1.331 秒。行为模型在两个组的绝对正确率涉及不同的人和题目；本轮增益使用同一组同一道题的配对比较。[队列与匹配程度](peers-recall-replication-plan.json)

## 封存与复核

先固定队列和方法，再为 116 张列表核验 232 个学习片段及 116 个开口前片段，每张表的三个片段有 119–128 条共同有效通道。两套模型使用 464 条个人早期回忆记录。全部逐题预测及分差的 SHA-256 摘要已在开封前发布。[输入与独立答案摘要](peers-recall-replication-questions.json) · [评分前的预测封存提交](https://github.com/yespsam/engram-exo/commit/db0a118fda018a4a4933c6e7822a3e8c008c8bda)

复用本次代码重跑上轮严格组，预测与证据摘要和原封存值逐字节一致。本轮换用不同并发数重跑，预测文件和原始字节凭据逐字节一致。独立程序在质量筛选后换算通道单位，跳过不合格片段上的非电压单位标记，再从原始字节复算了全部 232 个选择，每一个都与封存记录相同。分差最大绝对误差小于 8.2×10⁻⁸。另按人数枚举净变化为一题和两题时的交换组合，得到相同的单侧 p 值。[独立重算](peers-recall-replication-audit.json)

## 复现

按前期数据准备说明重建 PEERS 元数据、波形缓存及题目。下列命令在项目根目录执行，逐人资料写入本地工作目录。[输入准备](PEERS_PERSONAL_RECALL.md)

```sh
src=work/peers-personal-recall
out=work/peers-recall-replication
mkdir -p "$out"
python -m tools.peers_recall_replication plan "$src" "$out" > "$out/plan-summary.json"
cmp "$out/plan-summary.json" docs/peers-recall-replication-plan.json
python -m tools.peers_recall_replication prepare "$src" "$out" > "$out/questions.json"
cmp "$out/questions.json" docs/peers-recall-replication-questions.json
python -m tools.peers_recall_replication predict "$src" "$out" > "$out/seal.json"
cmp "$out/seal.json" docs/peers-recall-replication-predictions.json
python -m tools.peers_recall_replication score "$src" "$out"
python -m tools.peers_recall_replication audit "$src" "$out"
```

# 已开封的 PEERS 逐题结果

下列文件是当时参与计分的原始字节，保留原有顺序和文件结尾。首次锁定的 Git 提交可用于独立检查本次发布。**46 题现列为已开封探索集**，此后基于这 46 题选特征、调参或更换模型所得成绩只作探索。116 题复验的口述答案也已公开，新的验证性结论需要另行留出数据。

| 题组 | 逐题文件 | 开封前的固定记录 | 行为答对 | 加入脑电答对 |
| --- | --- | --- | ---: | ---: |
| 23 人、46 题 | [预测账本](peers-46/ledger.json) · [答案表](peers-46/answers.json) | [预测摘要](https://github.com/yespsam/engram-exo/blob/3b59e7d49710009e9b366df9006f6765045ff958/docs/peers-recall-blind-predictions.json) · [答案摘要](https://github.com/yespsam/engram-exo/blob/6bcf2e1eca183c8a9ef597e51a11bbe36e3de6ad/docs/peers-recall-questions.json) | 23 | 24 |
| 58 人、116 题 | [预测账本](peers-116/ledger.json) · [答案表](peers-116/answers.json) | [预测摘要](https://github.com/yespsam/engram-exo/blob/db0a118fda018a4a4933c6e7822a3e8c008c8bda/docs/peers-recall-replication-predictions.json) · [答案摘要](https://github.com/yespsam/engram-exo/blob/fb60da7c03e8c5b9b55e252198c0a5226f35655f/docs/peers-recall-replication-questions.json) | 72 | 69 |

账本的每一行是一道题，`id` 对应答案表中的键。`behavior` 和 `combined` 是两模型选择的候选词索引（按字母顺序，0 或 1）。`person` 用于按人配对。直接对下载的文件计算 SHA-256，并与旧提交中的 `ledger_sha256` 和 `key_sha256` 比较；重新排版 JSON 会改变文件哈希。从仓库根目录执行以下命令可以批量复核。

```sh
(cd docs/open-ledgers && shasum -a 256 -c SHA256SUMS)
```

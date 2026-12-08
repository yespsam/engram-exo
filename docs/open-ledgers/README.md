# 已开封的逐题预测与答案

下列文件是当时参与计分的原始字节，保留原有顺序和文件结尾。首次锁定的 Git 提交可用于独立检查本次发布。**46 题现列为已开封探索集**，此后基于这 46 题选特征、调参或更换模型所得成绩只作探索。116 题复验的口述答案也已公开，新的验证性结论需要另行留出数据。

| 题组 | 逐题文件 | 开封前的固定记录 | 行为答对 | 加入脑电答对 |
| --- | --- | --- | ---: | ---: |
| 23 人、46 题 | [预测账本](peers-46/ledger.json) · [答案表](peers-46/answers.json) | [预测摘要](https://github.com/yespsam/engram-exo/blob/3b59e7d49710009e9b366df9006f6765045ff958/docs/peers-recall-blind-predictions.json) · [答案摘要](https://github.com/yespsam/engram-exo/blob/6bcf2e1eca183c8a9ef597e51a11bbe36e3de6ad/docs/peers-recall-questions.json) | 23 | 24 |
| 58 人、116 题 | [预测账本](peers-116/ledger.json) · [答案表](peers-116/answers.json) | [预测摘要](https://github.com/yespsam/engram-exo/blob/db0a118fda018a4a4933c6e7822a3e8c008c8bda/docs/peers-recall-replication-predictions.json) · [答案摘要](https://github.com/yespsam/engram-exo/blob/fb60da7c03e8c5b9b55e252198c0a5226f35655f/docs/peers-recall-replication-questions.json) | 72 | 69 |

账本的每一行是一道题，`id` 对应答案表中的键。`behavior` 和 `combined` 是两模型选择的候选词索引（按字母顺序，0 或 1）。`person` 用于按人配对。直接对下载的文件计算 SHA-256，并与旧提交中的 `ledger_sha256` 和 `key_sha256` 比较；重新排版 JSON 会改变文件哈希。从仓库根目录执行以下命令可以批量复核。

```sh
(cd docs/open-ledgers && shasum -a 256 -c SHA256SUMS)
```


从项目的 NumPy / SciPy 环境可重新生成两份完整计分结果。计分入口先对文件原始字节核验，再核对题号、人数和数量。任何一份文件的哈希不符即以非零状态退出。

```sh
python -m tools.peers_recall_blind_score --cohort 46 docs/open-ledgers/peers-46/ledger.json docs/open-ledgers/peers-46/answers.json
python -m tools.peers_recall_blind_score --cohort 116 docs/open-ledgers/peers-116/ledger.json docs/open-ledgers/peers-116/answers.json
```

## 主动发送的客观题回放

1,631 次客观是非题尝试的两个读数和十次基线均已公开。用同一份 SHA256SUMS 可以核对这组文件。计分口径、开封前哈希和复现命令见实验报告。[逐题账本](active-send-objective/ledger.json) · [答案表](active-send-objective/answers.json) · [主动发送结果](../ACTIVE_SEND_AGREEMENT.md)

## 以后如何提交锁定记录

从现在起，每次锁定把相关文件的原始字节 SHA-256 **同时写入版本化清单和同一提交的正文**。方法锁定提交记录方案、代码与输入源的固定清单。揭晓前的预测提交记录方法锁定清单、实际输入或其固定清单、接收与计分代码、逐题账本及早先封存的答案摘要；有单独的证据文件时同时记录。新采集的答案由保管方先固定，预测方从该记录继承摘要即可。已发表的旧提交和模型输出按历史版本复现。一个完整示例如下，文件名由对应实验指定。

```sh
python -m tools.research_lock write --file protocol=protocol.md --file decoder=decoder.py --file scorer=scorer.py --file inputs=input-seal.json --file ledger=ledger.json --file evidence=evidence.json --from-lock 'answers=input-seal.json#key_sha256' > prediction-lock.json
python -m tools.research_lock message 'Seal predictions before scoring' prediction-lock.json > commit-message.txt
git add prediction-lock.json
git commit -F commit-message.txt
```

保管方在揭晓时用 `python -m tools.research_lock verify prediction-lock.json` 加上全部对应的 `--file ROLE=PATH`，包括 `--file answers=answers.json`。角色缺失、多出或任一哈希不符都会报错。

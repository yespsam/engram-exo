# 主动发送的两次读数一致时，值得直接交付吗？

在已开封的 17 人历史记录上，重放 1,631 道客观是非题。每道题的绿符号在两侧各出现五次。左右各取最先两次作一个读数，各取最后两次作另一个读数。两次解码一致时交付，否则请求重发。参照为原任务反馈后确认的本人意图。[先固定的方案](ACTIVE_SEND_AGREEMENT_PROTOCOL.md)

| 每种接收策略在同一批尝试上的结果 | 交付 | 传对本人意图 | 传错本人意图 | 需重发 | 交付中的正确率 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 原十次呈现解码器 | 1,631 | 1,220 | 411 | 0 | 74.8% |
| 两个四次读数一致才交付 | 933 | 732 | 201 | 698 | 78.5% |

一致规则每 100 次尝试正确交付 44.9 次，错误交付 12.3 次，标记重发 42.8 次。与原规则相比，少错交 210 题，也少正确交付 488 题。只看新规则愿意交付的**同一批 933 题**，原十次解码器答对 **739 题（79.2%）**，双读数答对 **732 题（78.5%）**。因而 78.5% 与全体 74.8% 的差异受筛选影响。重发请求之后的正确率和耗时需要实际重发试次才能测量。这是主动二进制通信旧数据上的探索性回放。[聚合计数](active-send-agreement-result.json)

## 开封与外部复算

方法锁定提交的正文含方案、输入索引、代码及答案的 SHA-256。预测锁定提交同时包含逐题账本，正文另列账本和方法清单的 SHA-256。新接收端未使用测试题的目标位。复核时，全部 1,631 个十次基线选择和目标位逐一匹配早先的主动发送账本。此次只发布客观题的二进制确认结果。[方法锁定提交](https://github.com/yespsam/engram-exo/commit/4ea6323b08afdde82064d983a1f265179f8e4356) · [评分前的预测锁定提交](https://github.com/yespsam/engram-exo/commit/0278d127503eca7aab38b2a4435c72614260d4f1) · [逐题账本](open-ledgers/active-send-objective/ledger.json) · [答案表](open-ledgers/active-send-objective/answers.json)

在本次发布版本的仓库根目录运行下列命令。计分入口逐项检查锁定的文件字节，直接核对公开账本与答案就可复算结果，第一条命令不需要下载原始 EEG。

```sh
python -m tools.active_send_agreement score . docs/open-ledgers/active-send-objective
```

若要从波形重建预测，先按原主动发送实验准备固定版本文件，再分别运行下列命令。

```sh
out=build/active-agreement
mkdir -p "$out"
python -m tools.active_send_agreement key data/active-send "$out" > "$out/targets.json"
cmp "$out/targets.json" docs/active-send-agreement-targets.json
python -m tools.active_send_agreement predict data/active-send "$out"
cmp "$out/ledger.json" docs/open-ledgers/active-send-objective/ledger.json
python -m tools.active_send_agreement score data/active-send "$out"
```

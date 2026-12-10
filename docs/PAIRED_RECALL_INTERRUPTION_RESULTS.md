# 回忆发送中断审计 · 待用户确认

两场均通过预先登记的软件检查。合成参与者完成 48 次校准，在头两道回忆题发送结束后分别确认左、右。第三题发送时，原 paired-send 页记录了两种浏览器中断。下表中的「已确认」指保存在评分键里的尝试。两场的原接收端都因清单状态拒收，完整交付均为零。[运行前协议](PAIRED_RECALL_INTERRUPTION_PROTOCOL.md) · [逐场评分与试次号](paired-recall-interruption/score.json)

| 中断输入 | 刷新前状态 | 已确认 | 正在发送 | 未开始 | 接收端退出码 | 标准输出 | 生成预测或包 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 键盘 Esc | interrupted | 2 | 1 | 9 | 1 | 0 字节 | 否 |
| 激活另一标签页 | interrupted | 2 | 1 | 9 | 1 | 0 字节 | 否 |

第三题首个单侧标记亮起后 128 模拟毫秒触发中断，对应 250 Hz 采集的 32 个采样间隔。此时发送按钮已消失，确认按钮尚未出现。Esc 场收到受信任的键盘事件。切后台场临时断开 Playwright 的焦点模拟，在同一个 Chromium 实例中激活另一标签页，观测到浏览器的受信任事件及原页的 hidden 状态，然后切回。两场的合成采集均截止于中断熄灯沿。[Esc 页面观测](paired-recall-interruption/escape/observation.json) · [切后台页面观测](paired-recall-interruption/background/observation.json)

两场的盲清单与私下评分键均导出为 interrupted。同一标签页刷新、重新导出后，这两类文件各自与刷新前逐字节一致。盲清单中的 60 项是显示计划；评分键的 12 个测试号里，只有前两题有发送结束和确认时间。第三题无结束与确认记录，后九题未开始。回执封存了两次导出、学习文件、页面观测的摘要和部分 NPZ 的各数组摘要。学习词和评分键留在本地。[两场回执](paired-recall-interruption/receipt.json) · [Esc 盲清单](paired-recall-interruption/escape/manifest.json) · [切后台盲清单](paired-recall-interruption/background/manifest.json)

封存后，原接收程序在各自的新空目录只取得本场盲清单和部分采集文件。两场均返回 `ValueError: Invalid or interrupted blind display log`，没有生成预测或包。中断题没有续写，也没有进入传输准确率分母。参与者、回忆和 EEG 均为 synthetic，结论限于流程和软件。[协议提交](https://github.com/yespsam/engram-exo/commit/5ff4991e416d784e0b6c230cae0f48802bb1fd1f) · [实现锁定](https://github.com/yespsam/engram-exo/commit/eb995252d2877ee130d27d9d3286f95c94b70a7b) · [开封前回执](https://github.com/yespsam/engram-exo/commit/755c6c2f06eb99ff8cf5e93f442fd07f90b5b34d)

## 重放

在已安装研究依赖、Playwright 和 Chromium 的环境下执行以下命令。可用 `CHROME_BIN` 指定 Chromium 可执行文件。命令重新生成两场中断，核对公开回执，然后核验并逐字节比较 score.json。

```sh
make PYTHON=python simulated-paired-recall-interruption
```

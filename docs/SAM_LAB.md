# sam 的虚拟实验室 · 30 天计划

小机器人叫 **sam**。这是屏幕上的软件角色。原始合成参与者编号、试次号、ASB0 和 EXO1 保持原样。这个名字不表示参与者身份。

| 计划阶段 | 要回答的问题 | 交付与边界 |
| --- | --- | --- |
| 第 1–5 天 · 可靠存储 | 写入时多次断电，sam 能否只看到已经提交的记录？ | [多断点、拔片、翻位和备份恢复协议](SAM_STORAGE_PROTOCOL.md)。只使用已有 synthetic 档案。 |
| 第 6–12 天 · 虚拟生活 | 离开房间再回来，sam 能否记住物品、位置、时间和出处？ | [虚拟房间](SAM_ROOM_RESULTS.md)按日核对亲见记录、偏好和合成感受。 |
| 第 13–20 天 · 更换实例 | 新实例能否利用旧记录解决没做过的任务？ | [跨日接力寻物](SAM_HANDOFF_RESULTS.md)核对自己档、换档、缺失档、空档和损坏档。[进入房间](https://yespsam.github.io/engram-exo/robot/room/relay/)。 |
| 第 21–30 天 · 长期连续性 | 多次重启会不会混淆日期、来源和偏好？ | [百日连续性](SAM_CENTURY_RESULTS.md)每批 100 个生活日、100 次冷启动、10 次载体更换。 |

运行 `make sam-handoff` 复核第三阶段的封存件，`make sam-handoff-replay` 从头重放。在装有 Playwright 和 Chromium 的环境中，运行 `python3 -m tools.check_robot_demo --handoff` 核对中英文房间的路线与停步。

## 从房间搬到潮汐镇

[播放完整四周](https://yespsam.github.io/engram-exo/robot/town/) · [第 5 天，只有转述时不送件](https://yespsam.github.io/engram-exo/robot/town/?batch=a&day=5) · [第 28 天，回到家](https://yespsam.github.io/engram-exo/robot/town/?batch=b&day=28&end=1)

日历可以选日子。点击当天的行程可直接跳到那次到访。切换生活 A、B 可比较两份档案。打开「搬家前」可查百日亲见和转述，打开「冷读档案」可查两片与盲答的摘要。末日结束后停止。网页只回放，不会追加委托或影响评分。

[房间协议](SAM_CENTURY_PROTOCOL.md) · [房间评分](SAM_CENTURY_RESULTS.md) · [小镇协议](SAM_TOWN_PROTOCOL.md) · [小镇评分](SAM_TOWN_RESULTS.md)。使用 Python 3、Node.js 和 shasum，运行 `make sam-century sam-town` 复核。用 `make sam-century-replay sam-town-replay` 重建两轮并分别比对封存件。小镇读取封存的百日结果。装有 Playwright 和 Chromium 时可运行 `python3 -m tools.check_robot_demo --town` 测试中英文回放、早期记录、损坏拒读、自动跨日和结局。

虚拟经历的可用性不能判定第一人称身份是否延续。果蝇实验独立进行。项目不开展真人采集或实体机电测试。

状态 · 待用户确认

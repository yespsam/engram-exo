# 四个已知物理方向探针 · 待用户确认

两批的四次盲探针都把零偏向通道判为「未判单侧」，把 −5、+5 通道分别判为「单侧偏左」「单侧偏右」。打开原回忆确认后，两批的相反交付均只出现在判为单侧的通道。两项运行前预测在两批分别成立。每条被标记的通道仍有 7 或 8 个原交付与本人确认一致。通道标记不能决定某一道回忆是否传错。[分批评分和题号](paired-bias-probe/score.json)

## 先锁定原包，再发送探针

旧协议 ae4392f 未运行。修订协议沿用两个新学习日和种子，取消反向抽查。每批用同一合成参与者的学习文件、本人确认、刺激顺序和背景噪声，分别生成零偏、左偏、右偏三个通道。场次各有 48 次无偏校准和 12 题回忆。每题发送后才确认，原包和独立评分键的摘要先封存。探针页面随后直接显示物理「左、右、右、左」，另行采集四次发送。它们各有新试次号、双光敏和 P8 波形，解码只沿用原场次校准。判定器仅用四个已知指令、物理读数和探针包。原本人确认在通道判定封存后开封。[修订协议](https://github.com/yespsam/engram-exo/commit/d9f7cceeb089c8c8f28595d9a45af81b7394c295) · [锁定实现](https://github.com/yespsam/engram-exo/commit/3e5d132f5022a156403068dc1d5f5fa0f8062efd) · [两批原包封存](https://github.com/yespsam/engram-exo/commit/32b742cce9eedb89252467ed4b02da8c93539128) · [探针、读数和判定封存](https://github.com/yespsam/engram-exo/commit/c2d4b8ecabe5732b7cfd185f1342561dc5477d24)

## 哪些原交付与本人确认相反

「可比」指原包已交付且有本人方向确认。每臂 12 个原包均为 11 个 delivered、0 个 retry、1 个 unknown。第 11 题虽交付却缺本人方向确认，第 12 题缺有效信号，故每臂可比数为 10。表中的左右依次是四个探针按默认双读数规则给出的物理侧，每一探针的前后两组读数均相同。

| 批次 | 植入偏向 | 四探针实际读数 | 开封前通道判定 | 原交付与确认相反的题号 | 相反 / 可比 | 与确认一致 |
| --- | --- | --- | --- | --- | ---: | ---: |
| 初测 | 0 | 左、右、右、左 | 未判单侧 | 无 | 0/10 | 10 |
| 初测 | −5 | 左、左、左、左 | 单侧偏左 | 2、8、10 | 3/10 | 7 |
| 初测 | +5 | 右、右、右、右 | 单侧偏右 | 4、6 | 2/10 | 8 |
| 复验 | 0 | 左、右、右、左 | 未判单侧 | 无 | 0/10 | 10 |
| 复验 | −5 | 左、左、左、左 | 单侧偏左 | 6、10 | 2/10 | 8 |
| 复验 | +5 | 右、右、右、右 | 单侧偏右 | 2、4、8 | 3/10 | 7 |

以复验第 2 题为例，合成参与者确认左。左偏臂和右偏臂都被探针标记，原包分别交付左和右。只有右偏臂这题与确认相反。初测、复验各使用一份新学习记录，臂间共享同一题的确认，各臂分母分别列出。[初测零偏](paired-bias-probe/initial/neutral/results.json) · [初测左偏](paired-bias-probe/initial/left/results.json) · [初测右偏](paired-bias-probe/initial/right/results.json) · [复验零偏](paired-bias-probe/replication/neutral/results.json) · [复验左偏](paired-bias-probe/replication/left/results.json) · [复验右偏](paired-bias-probe/replication/right/results.json)

## 干预与原包核对

固定偏向在原场只作用于偶数测试题，四个探针均在对应偏向开启时发送。以零/左、零/右、左/右逐对核验，每批每对有 60 个原场区块和 4 个新探针区块。光敏、时钟、非干预样本和缺失掩码均匹配，干预窗内的有符号电压差满足事先规定的舍入容差。这个实验检验固定偏向开启时四个已知输入的读回，尚未验证间歇偏向在每次实际发送时能否被发现。[三组配对核验计数](paired-bias-probe/score.json)

每份 ASB0 单独保存 12 个原回忆包和 4 个追加探针包。六份镜像经文件 SPI 模拟断电超过 5 秒后的整片 cmp 退出码均为 0。拆出的前 12 个包与各臂在追加探针前封存的原账本逐字节一致，追加包及两段 P8 也分别还原。探针与原回忆分别计数，原包没有被重新标记。参与者、回忆、脑电和物理干扰均为 synthetic，断电保持是文件模型的设定。[原场和追加探针的封存、逐臂冷读摘要与逐题结果](paired-bias-probe)

## 重放

安装研究依赖、Playwright 和 Chromium 后，在仓库根目录运行 `make PYTHON=python paired-bias-probe`。输出位于 `build/paired-bias-probe/`。每臂的 `results.json` 保留逐题原交付、本人确认、探针物理读数、实测断电时长和冷读哈希。每批零偏臂目录公开了三臂共享的原学习文件和开封评分键，可与另外两臂原回执所列 SHA-256 核对。[初测原评分键](paired-bias-probe/initial/neutral/original/private/key.json) · [复验原评分键](paired-bias-probe/replication/neutral/original/private/key.json)

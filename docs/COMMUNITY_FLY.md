# 公众果蝇实验台 · 待用户确认

访客在网页选择「换一份学习记录」「清空学习记录」或「只学一半」，设置训练次数和随机种子，点击「运行并公开保存」。这个选择模型在每个训练回合各呈现一次气味 A 和 B。原果蝇在 A 得到食物的机会较大，另一只果蝇在 B 的机会较大。对原果蝇，A 和 B 的食物出现概率分别是 75% 和 25%；交换组沿用同一组抽签，调换哪种气味更常有食物。每次训练按整数更新偏好，测试期间固定该偏好。两组在测验时共用 32 个随机数。选择、训练反馈和学到的权重都能下载。[中文实验台](https://yespsam.github.io/engram-exo/#community) · [English lab](https://yespsam.github.io/engram-exo/en.html#community)

每次主动提交有独立记录编号。同一浏览器保存一个随机参与编号，换设备或清除浏览器数据会产生新编号。这个编号不能验证独立人数。来源是合成选择模型，和三维舱原有的封存行走实验分别登记。

## 怎样核对

公开接口位于 `https://engram-exo-ledger.netlify.app/api/runs`。GET 按页返回参与记录；下一页用响应中的 `next` 作为 `before` 查询参数。GET 加 `id` 返回整份原始记录。记录含参与编号、服务器保存时间、条件、种子、两组的训练反馈和逐次选择、模型版本、代码及数据的 SHA-256。实验规则见 [fly-choice-v1.mjs](../site/community/fly-choice-v1.mjs)。

POST 时服务器用相同设置独立重算原始记录，将 UTF-8 编码的紧凑 JSON 摘要与浏览器提交的摘要比对。通过才以只创建一次的方式写入名为 `community-fly-v1` 的持久化 Netlify Blobs 存储。网络中断后用原编号重试。同编号提交不同内容或参与编号会被拒绝。打开永久链接时浏览器再次核对代码版本、原始数据和复算摘要。网页的「下载原始数据」包含完整回执。验收用 `space=check` 写入单独的键空间，公众列表只展示正式提交。

## 维护

在仓库根目录运行 `python3 -m tools.build_overview --check` 核对中英文静态页。在 `community-api/` 运行 `npm ci` 和 `node --test ledger.test.mjs` 核对服务端行为。后端部署在 Netlify 项目 `engram-exo-ledger`，在该目录链接到这个项目后运行 `netlify deploy --prod`。GitHub Pages 继续发布 `site/`。已发表的 v1 模型文件保持稳定；变更计算规则时须使用新版本，并为旧记录保留复算入口。

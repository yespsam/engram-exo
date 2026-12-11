# 隔日偏好复验的来源核对 · 待用户确认

**找到了相同气味、相隔 24 小时的单蝇资料，但两批个体是否独立仍待核实。** Churgin 等的图 1 补图 1E 报告 49 只。作者的四份首测文件合计有 51 个有效占时。按登记的容差，与旧研究 141 只果蝇第一天的占时逐一比较，原方向和左右颠倒后均为 0 个匹配。没有相同读数只能排除这两种方式直接照抄数值；同一原始记录经过不同处理也可能得到不同值。[核对协议](FLY_NEXT_DAY_COHORT_AUDIT.md) · [逐槽匹配与输入摘要](fly-cohort-audit/overlap.json) · [候选研究图注](https://elifesciences.org/reviewed-preprints/90511v3/figures)

| 候选首测目录 / 作者文件标号 | 占时有效槽位 | 同方向匹配 | 反方向匹配 |
| --- | ---: | ---: | ---: |
| 190123 / 01–10 | 10 | 0 | 0 |
| 190124 / 01–15 | 15 | 0 | 0 |
| 190125 / 01–15 | 15 | 0 | 0 |
| 190125 / 16–27 | 11 | 0 | 0 |

表中标号来自文件名，槽位按文件内向量从 1 编起。51 是首测分母，49 是论文报告的 24 小时配对分母。作者在 24 小时绘图时为后两份文件各补了一个缺失位置，且绘图使用的占时是否扣除气味前基线随场次而异。本次只核对首测，未下载候选的 3 小时或 24 小时测量。[作者的文件与脚本说明](https://lab.debivort.org/odor-loci-of-individuality/)

**还差哪份证据。** 旧研究 Zenodo 行为压缩包内的 `data/24h-persist.mat` 与上次评分用的文件 SHA-256 一致。MAT 文件头写的是 2019 年 2 月 26 日导出，文件只含 `daypersist` 两列。该包的说明和 `src/m-files/Fig_1E.m` 都使用已配对的表，没有给这 141 行附上采集日期、录像名或个体标识。候选目录标的是同年 1 月，早于旧表的导出时间，无法按先后顺序排除重叠。需要能把旧表连回原采集批次的记录，或来源方明确的批次说明。此次未产生独立复验分数；首次 141 只的主检验维持未通过。[旧数据发布](https://zenodo.org/records/3365688) · [首次评分](FLY_NEXT_DAY_RESULTS.md)

## 复算首测查重

在研究环境从作者固定版本下载四份首测文件和原 141 行表，运行下列命令。程序校验五个输入的 SHA-256，只比较首测占时。候选输入来自 Churgin、Lavrentovich 等，原表来自 Honegger 等。[候选代码和数据](https://github.com/dlavrent/OLOI_experiments/tree/5b659e8167472f4f875a2b8b05f92147326d9af7/fly_behavior/PAPERFIGURE_oct_vs_mch_persistence) · [原表](https://lab.debivort.org/odor-variability/)

```sh
set -eu
d=build/fly-cohort-audit
mkdir -p "$d"
curl -fsSL https://lab.debivort.org/odor-variability/24h-persist.mat -o "$d/24h-persist.mat"
base=https://raw.githubusercontent.com/dlavrent/OLOI_experiments/5b659e8167472f4f875a2b8b05f92147326d9af7
for spec in 190123:01_to_10 190124:01_to_15 190125:01_to_15 190125:16_to_27; do
  datecode=${spec%:*}
  slots=${spec#*:}
  path="fly_behavior/PAPERFIGURE_oct_vs_mch_persistence/${datecode}_isokh11_f_0_3_24_hour_pref"
  name="flies_${slots}_00_hour-processed.mat"
  mkdir -p "$d/$path"
  curl -fsSL "$base/$path/$name" -o "$d/$path/$name"
done
python -m tools.fly_cohort_audit "$d/24h-persist.mat" "$d" > "$d/replay.json"
cmp docs/fly-cohort-audit/overlap.json "$d/replay.json"
```

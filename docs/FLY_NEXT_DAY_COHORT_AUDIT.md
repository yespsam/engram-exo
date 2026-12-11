# 第二批隔日果蝇是否独立 · 核对办法 · 待用户确认

Churgin 等图 1 补图 1E 的条件接近首次分析：OCT 与 MCH 两种气味、同一只果蝇隔 24 小时重复测量。论文报告 49 只；Honegger 等公开表有 141 行。两个工作有作者重合。论文、文件名或样本量不同，都不能证明换了一批果蝇。[候选图注](https://elifesciences.org/reviewed-preprints/90511v3/figures) · [原 141 行数据说明](https://lab.debivort.org/odor-variability/)

**先核对来源，再决定是否评分。** 若能把两边每只个体或采集批次连到互不重叠的原始记录，才登记为独立复验。另一种可能是部分或全部原记录重用，或可见信息不足以判定。先查原数据包的采集日期和 ID，再核对候选四场。原表导出日期只用于溯源。出现相同个体或来源不清时暂停独立评分。此次只做来源审查。

候选固定使用作者仓库 `5b659e8167472f4f875a2b8b05f92147326d9af7` 下 `fly_behavior/PAPERFIGURE_oct_vs_mch_persistence` 的四份 0 小时 processed 文件，保留作者脚本的场次顺序和原槽位。只查文件结构、来源及首测值，不读 3 或 24 小时结果。用旧表第一列检测候选首测占时（`flyTracks.occupancy`）是否与某行相同，另查两侧方向颠倒的情形。相等容差固定为 1e-12；NaN 单列。同一占时可能偶合，相同或完全不同的数值都不能单独鉴定一只果蝇。

还须核对偏好定义与身份配对。作者绘图脚本对前两场用了气味期减去气味前的占时，后两场加入原始占时。旧协议指标是气味期的占时比例，未来只有在气味方向也可确认时才可比较。原脚本在第三场 24 小时记录开头和第四场末尾各补一个缺失位置，不能按删完缺失后的行号硬配。[候选的配对与绘图代码](https://github.com/dlavrent/OLOI_experiments/blob/5b659e8167472f4f875a2b8b05f92147326d9af7/fly_behavior/PAPERFIGURE_oct_vs_mch_persistence/oct_mch_persistence.m)

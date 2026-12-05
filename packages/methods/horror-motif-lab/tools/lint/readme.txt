# 1. 修一致性（半天）
python tools/lint/check_docs.py --root docs

# 2. 盲评脚本自测（新增；不通过不得用脚本结论）
python tools/lint/blind_rank.py --selftest

# 3. 收尾 M13（半天，需真实读者）
python tools/lint/blind_rank.py ranks.csv --expect base=1,cross_axis=5

说明：
- check_docs 现有 9 项（D01–D09）。D09 查「待回写/待同步」的跨文档挂账。
- blind_rank 的 0.6 是本项目预登记阈值（自定义），不是统计惯例；W 不携带方向，
  方向由 --expect 的平均名次判断。
- 建议把 lint 接进流程：FAIL 归零才允许更新 00 台账的 ✅。

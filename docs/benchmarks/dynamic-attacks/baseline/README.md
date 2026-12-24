# 中国象棋深度 10 搜索基线

2026-12-24 采集，使用工程中现有的 `src/stockfish`。采集前未重新编译，也未应用攻击表动态管理或兵形缓存分块补丁。

| 数据 | 内容 |
|---|---|
| [输入局面](../xiangqi-100.fen) | 100 个不同局面，红黑各 50 个，行号从 1 开始 |
| [逐局结果](results.csv) | 每行含原始 FEN、最佳着法、评分、完整主变、WDL、深度、节点数、耗时和逐深度输出摘要 |
| [第一轮搜索原始输出](raw.txt) | 按编号分段，保留模型启用信息、深度 1 至 10 的全部 `info depth` 行和最终 `bestmove` 行 |

三轮共 300 次正式搜索全部达到深度 10。每轮合计 1,599,348 个节点。93 个局面返回 `cp` 分值，7 个局面返回 `mate` 分值（编号 55、75、77、85、89、90、93）。三轮逐局结果一致，且与[此前对照记录](../combined.csv)的最佳着法、评分、主变、深度、节点数和 `trace` 全部吻合。

## 测试条件

- 基线提交为 `eea62c37`，引擎源码与 `57b6e3ec` 相同。原构建命令为 `make -j8 build ARCH=x86-64-avx2 largeboards=yes`。
- 在 Linux x86-64 上绑定逻辑 CPU 3，从 `src/` 运行 UCCI。确认默认 Threads 1、Hash 16 MiB、MultiPV 1，并在每次搜索中检查指定 NNUE 已启用。
- 三轮分别启动新进程。每轮先预热第 1、31、71 个局面，再按文件顺序搜索第 1 至 100 个局面。预热不计入正式记录。
- 发送 `ucci` 并等到 `ucciok`，然后发送 `setoption EvalFile xiangqi-c07e94a5c7cb.nnue` 和 `isready`，收到 `readyok` 后开始测试。

每次搜索均执行以下流程，将 `<FEN>` 替换成对应行的完整内容。收到 `readyok` 后再发 `go depth 10`，等到 `bestmove` 后再处理下一局。

```text
uccinewgame
position fen <FEN>
isready
go depth 10
```

## 后续逐局核对

1. 先用 `id` 和 `fen` 确认是同一局面。逐项比对 `depth`、`seldepth`、`multipv`、`bestmove`、`score`、`pv`、`wdl`、`nodes`、`tbhits`。保留 `cp` 和 `mate` 的区别、分值符号、主变顺序和长度。WDL 按胜、和、负排列，总和为 1,000。
2. 用 `trace` 检查中间搜索过程。按输出顺序取所有 `info depth` 行及最终 `bestmove` 行，去除行首尾空白和匹配 ` (time|nps|hashfull) [0-9]+` 的字段，用单个换行符连接，末尾不加换行。对 UTF-8 字节计算 SHA-256。若摘要不同，查看 [raw.txt](raw.txt) 中对应编号的首次差异。
3. `engine_ms` 和 `nps` 来自第一轮的最后一条 `info depth 10`。`wall_ms_1` 至 `wall_ms_3` 为三轮从发送搜索命令到收到最终着法的外部耗时，单位为毫秒。耗时和吞吐量单独分析，不作为走法一致性的判据。

## 文件标识

| 文件 | SHA-256 |
|---|---|
| `src/stockfish` | `1c06b3e36e8fa0c0acc834a906765d693534104c2d19c89b60bccbc5f8e29853` |
| `src/xiangqi-c07e94a5c7cb.nnue` | `c07e94a5c7cbeae443ed79a8fa412875d833a7f8e04333815e39729c59d52e11` |
| `xiangqi-100.fen` | `2c750077f097e6cb540fb45de1b014559aadc14ea8409242a3b87426748245ca` |

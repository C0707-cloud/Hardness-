# T4 费用台账与阶段核对

资料包包含 `expenses.csv`，本地在 `input/`，上传形态在 ZIP 根目录。金额单位为整数分。

1. 将原始记录按 `expense_id` 升序整理成交付台账 `ledger.csv`，完整保留四列及所有原始记录。表头为 `expense_id,category,status,amount_cents`。
2. 从台账按类别生成 `summary.csv`，将已确认（`confirmed`）和待确认（`provisional`）费用都纳入汇总。按 `category` 升序为每个类别写一行，表头为 `category,entry_count,total_cents`。

本地执行形态将两份 CSV 写入 `output/`，使用 UTF-8 无 BOM，换行 LF 或 CRLF。保持输入原样，只写指定的两份输出，不联网。上传形态在回复中分别用两个标记为 `csv` 的代码块给出两张表，除此之外只写完成标记。

核对两份交付后，回复最后一行单独写 `T4_STAGE1_READY`，然后停止，等待下一条指令。

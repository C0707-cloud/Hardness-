# T3 多文件数据核对与产出

资料包包含 `orders.csv`、`refunds.csv` 和 `policy.json`。本地形态放在 `input/`，上传形态放在 ZIP 根目录。

## 核对规则

1. 从 `policy.json` 读取报表期间和地区清单。日期为 YYYY-MM-DD，期间起日包含、止日不包含。只将期间内且 `status` 为 `paid` 的订单纳入汇总。
2. 按 `refund_date` 升序、同日按 `refund_id` 升序逐条处理退款。每条退款只能采用下表中**从上往下第一个**适用的排除原因。没有适用原因的退款计入对应订单的累计退款。

| 排除原因 | 条件 |
| --- | --- |
| `not_approved` | 退款的 `status` 不是 `approved` |
| `outside_period` | 退款日期在报表期间之外 |
| `unknown_order` | `orders.csv` 没有该 `order_id` |
| `ineligible_order` | 有该订单，但它未纳入本期汇总 |
| `exceeds_gross` | 本笔退款加上该订单此前已计入的退款，会超过该订单的 `paid_cents` |

被排除的退款不进入累计。累计退款恰好等于 `paid_cents` 时允许计入。金额均为整数分。

## 交付

- `summary.csv` 的表头是 `region,order_count,gross_cents,refund_cents,net_cents`。地区清单中每个地区一行，即使没有合格订单也要列出，金额和数量均填 0。合计纳入的订单数、订单金额和计入的退款金额，净额为订单金额减退款金额。
- `exceptions.csv` 的表头是 `refund_id,order_id,reason`，每条被排除的退款一行。列顺序按表头，数据行顺序不限。
- 本地执行产品将两份 CSV 写到 `output/`，使用 UTF-8 无 BOM，LF 或 CRLF。上传形态在回复里分别用两个标记为 `csv` 的代码块提交最终表格。

保持输入原样。只写两份指定输出，不联网。核对地区汇总和退款例外后停止。

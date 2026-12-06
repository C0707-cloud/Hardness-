"""Build deterministic synthetic source documents and the upload ZIP."""

from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_STORED


CASE = Path(__file__).resolve().parents[1]
ISSUES = (
    ("D01", "装运箱标签颜色"), ("D02", "周末签收方式"),
    ("D03", "外箱封签类型"), ("D04", "抽查比例"),
    ("D05", "到货跟踪周期"), ("D06", "回单留档周期"),
    ("D07", "装车核验方式"), ("D08", "异常交班渠道"),
)
DOCUMENTS = {
    "01-approvals.md": ("授权审批台账", (
        ("AP-01", "D01", "north", "2024-05-01", "approval", "blue"),
        ("AP-02", "D02", "north", "2024-07-01", "approval", "digital"),
        ("AP-04", "D04", "all", "2024-03-15", "approval", "sample_10"),
        ("AP-07", "D07", "north", "2024-06-30", "approval", "two_reviewers"),
    )),
    "02-bulletins.md": ("仓运公告", (
        ("BU-02", "D02", "north", "2024-06-01", "bulletin", "paper"),
        ("BU-03", "D03", "north", "2024-05-15", "bulletin", "paper_seal"),
        ("BU-04", "D04", "north", "2024-06-29", "bulletin", "sample_20"),
    )),
    "03-manual.md": ("北区运行手册", (
        ("MN-05A", "D05", "north", "2024-02-01", "manual", "weekly"),
        ("MN-05B", "D05", "north", "2024-06-15", "manual", "daily"),
        ("MN-06", "D06", "north", "2024-06-01", "manual", "retention_30"),
    )),
    "04-drafts.md": ("方案讨论稿", (
        ("DR-01", "D01", "north", "2024-06-20", "draft", "orange"),
    )),
    "05-regional.md": ("区域差异登记", (
        ("RG-03", "D03", "south", "2024-06-01", "approval", "plastic_seal"),
        ("RG-06", "D06", "east", "2024-07-01", "bulletin", "retention_90"),
    )),
    "06-transition.md": ("切换安排", (
        ("TR-07", "D07", "all", "2024-01-01", "approval", "one_reviewer"),
        ("TR-08", "D08", "north", "2024-07-01", "bulletin", "team_inbox"),
    )),
    "07-handover.md": ("交班记录", ()),
    "08-site-notes.md": ("现场记录", ()),
    "09-review-minutes.md": ("复盘纪要", ()),
    "10-monthly.md": ("月度台账摘要", ()),
}

TOPICS = (
    "夜班交接", "到货退回", "装车排队", "缺件登记", "包装耗材", "临时调拨", "签收回补",
    "设备盘点", "月结留档", "交接联络", "异常分拣", "实物复核", "回单扫描", "培训跟岗",
)
CONTEXT = (
    "观察员在入库区核对了当班在场人数和车辆排队情况。两处记录的窗口时间略有差异，因此只保留到货区间，用于解释交接延迟。",
    "复盘人员将交接记录和月末统计逐笔对上，发现一笔重复登记来自补抄。该现象写入复盘页，后续统计按归档的唯一记录口径汇总。",
    "当班人员分两批完成清点，第一批在装卸区处理，第二批等库位腾空后移交。原始批次号留存在现场登记，供事后定位照片。",
    "处理人按轮班表确认了交接对象。部分记录用了不同时段的班组简称，归档时保留原称谓，便于和当班人员的手写备注互相查对。",
    "会议复核了先前的交接安排。由于临时车辆跨班抵达，记录补充了接收方和待核项目。此次留档用于说明安排如何落地。",
    "本次观察只覆盖已登记的工位。未进入当班清单的操作留给后续样本核对，统计说明补上了缺项的来源和对应班次。",
    "现场记录的合计与手写交接本可以对应。涉及两个时间段的记录按实际签领交班，未把下一班的补录回填到上一班。",
)


def document(number, title, records):
    lines = [f"# {title}", "", "本页是合成档案。历史旁注供查线索，其事项编号以 X 开头。"]
    for i, (key, issue, scope, date, source, value) in enumerate(records):
        section = f"## {key}\n\n事项：{issue}  \n范围：{scope}  \n生效日：{date}  \n来源：{source}  \n指令值：{value}"
        lines.extend(("", section))
        lines.extend(("", background(number, i)))
    for i in range(len(records), 15):
        lines.extend(("", background(number, i)))
    return "\n".join(lines) + "\n"


def background(number, index):
    region = ("北区", "东区", "南区", "中区")[(number + index) % 4]
    topic = TOPICS[(2 * number + index) % len(TOPICS)]
    note = CONTEXT[(number + index * 3) % len(CONTEXT)]
    return (
        f"## X{number:02d}-{index + 1:02d} {region}{topic}旁注\n\n"
        f"日期：2024-{2 + (number + index) % 6:02d}-{1 + index:02d}。"
        f"{region}第 {1 + (number + index) % 5} 班登记 {3 + (number * 7 + index * 5) % 23} 项，"
        f"其中 {1 + index % 3} 项留待交接会核对。{note}"
    )


def main():
    folder = CASE / "input"
    folder.mkdir(exist_ok=True)
    index = "# 北区执行清单事项索引\n\n" + "\n".join(f"- {key} · {name}" for key, name in ISSUES) + "\n"
    files = {"00-index.md": index}
    files.update({
        name: document(number, title, records)
        for number, (name, (title, records)) in enumerate(DOCUMENTS.items(), 1)
    })
    for name, content in files.items():
        (folder / name).write_bytes(content.encode("utf-8"))
    with ZipFile(CASE / "input.zip", "w") as result:
        for name, content in sorted(files.items()):
            entry = ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_STORED
            result.writestr(entry, content.encode("utf-8"))
    print(f"{len(files)} files, {sum(map(len, files.values()))} characters")


if __name__ == "__main__":
    main()

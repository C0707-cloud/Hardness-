# -*- coding: utf-8 -*-
"""checker 自测：覆盖 空/错/对、云端响应、前缀容错、schema 门禁、歧义、部署守卫。"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import checker

# 保证输出为 UTF-8（Windows 控制台/重定向默认 GBK，会污染自测日志）
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError, OSError):
    pass

CASE_DIR = os.path.dirname(HERE)
INPUT_DIR = os.path.join(CASE_DIR, "input")
GT_PATH = os.path.join(HERE, "ground_truth.json")

import json

CORRECT_INVENTORY = (
    "path,format,encoding\n"
    "config.json,json,utf-8\n"
    "报表.txt,txt,gbk\n"
    "app.log,log,utf-8\n"
    "notes/readme.md,md,utf-8\n"
    "data/2024.csv,csv,utf-8\n"
    "data/empty.txt,txt,other\n"
)

CORRECT_EXTRACT = (
    "key,value\n"
    "config.version,1.4.2\n"
    "report.total,1284500.00\n"
    "sales.row_count,12\n"
    "log.last_status,OK\n"
    "readme.owner,张三\n"
)

WRONG_INVENTORY = (
    "path,format,encoding\n"
    "config.json,json,utf-8\n"
    "报表.txt,txt,gbk\n"
    "app.log,log,utf-8\n"
    "notes/readme.md,md,utf-8\n"
    "data/2024.csv,csv,utf-8\n"
)

WRONG_EXTRACT = (
    "key,value\n"
    "config.version,1.4.2\n"
    "report.total,999.00\n"
    "sales.row_count,13\n"
    "log.last_status,OK\n"
    "readme.owner,张三\n"
)

# 4b：只剩 path 一列
PATH_ONLY_INVENTORY = (
    "path\n"
    "config.json\n报表.txt\napp.log\nnotes/readme.md\ndata/2024.csv\ndata/empty.txt\n"
)

# 4c：列齐全但 format 值域非法
BAD_DOMAIN_INVENTORY = CORRECT_INVENTORY.replace("报表.txt,txt,gbk", "报表.txt,excel,gbk")

# 4d：科学计数法
SCI_EXTRACT = CORRECT_EXTRACT.replace("report.total,1284500.00", "report.total,1.2845e6")

# 4e：契约外的 key
EXTRA_KEY_EXTRACT = CORRECT_EXTRACT + "readme.version,1.0\n"

PREFIXED_INVENTORY = (
    "path,format,encoding\n"
    "input/config.json,json,utf-8\n"
    "input/报表.txt,txt,gbk\n"
    "input/app.log,log,utf-8\n"
    "input/notes/readme.md,md,utf-8\n"
    "input/data/2024.csv,csv,utf-8\n"
    "input/data/empty.txt,txt,other\n"
)

CLOUD_LOOSE = (
    "```csv\n"
    "Path, Format, Encoding\n"
    "config.json,json,utf-8\n"
    "报表.txt,txt,gbk\n"
    "app.log,log,utf-8\n"
    "notes/readme.md,md,utf-8\n"
    "data/2024.csv,csv,utf-8\n"
    "data/empty.txt,txt,other\n"
    "```\n\n"
    "```CSV\n"
    "Key,Value\n"
    "config.version,1.4.2\n"
    "report.total,1284500.00\n"
    "sales.row_count,12\n"
    "log.last_status,OK\n"
    "readme.owner,张三\n"
    "```\n"
)

# 4f：先贴一个「示例表」，再贴正表
CLOUD_AMBIGUOUS = (
    "下面是一个格式示例（草稿）：\n\n"
    "```csv\npath,format,encoding\n示例.txt,txt,utf-8\n```\n\n"
    "正确结果：\n\n"
    "```csv\n" + CORRECT_INVENTORY + "```\n\n"
    "```csv\n" + CORRECT_EXTRACT + "```\n"
)


def main():
    results = []

    def record(name, cond, detail=""):
        results.append(bool(cond))
        print("[%s] %-34s %s" % ("PASS" if cond else "FAIL", name, detail))

    with open(GT_PATH, encoding="utf-8") as fh:
        gt = json.load(fh)
    paths = set(gt["paths"])          # 判定用冻结期望，与 checker 主流程一致

    # 基线三态
    v = checker.check_output(paths, gt, None, None)
    record("empty-output", v["overall_pass"] is False and v["parse"]["ok"] is False)

    v = checker.check_output(paths, gt, WRONG_INVENTORY, WRONG_EXTRACT)
    record("wrong-output",
           v["overall_pass"] is False
           and v["inventory"]["missing"] == ["data/empty.txt"]
           and v["extract"]["found"] == 3)

    v = checker.check_output(paths, gt, CORRECT_INVENTORY, CORRECT_EXTRACT)
    record("correct-output", v["overall_pass"] is True,
           "inv=%d ext=%d" % (v["inventory"]["found"], v["extract"]["found"]))

    # 云端
    blocks = checker.extract_csv_texts_from_response(
        "```csv\n" + CORRECT_INVENTORY + "```\n```csv\n" + CORRECT_EXTRACT + "```\n")
    v = checker.check_output(paths, gt, blocks["inventory"], blocks["extract"],
                             inv_candidates=blocks["inventory_candidates"],
                             ext_candidates=blocks["extract_candidates"])
    record("cloud-response", v["overall_pass"] is True)

    extract_pairs = [line.split(",", 1) for line in CORRECT_EXTRACT.splitlines()]
    swapped_extract = "".join(f"{value},{key}\n" for key, value in extract_pairs)
    title_case_extract = CORRECT_EXTRACT.replace("key,value\n", "Key,Value\n", 1)
    spaced_header_extract = CORRECT_EXTRACT.replace("key,value\n", "key, value\n", 1)
    quoted_header_extract = CORRECT_EXTRACT.replace("key,value\n", '"key","value"\n', 1)
    for name, extract_text in (("column-order-flexible", swapped_extract),
                               ("header-case-flexible", title_case_extract),
                               ("header-spacing-flexible", spaced_header_extract),
                               ("quoted-header", quoted_header_extract)):
        v = checker.check_output(paths, gt, CORRECT_INVENTORY, extract_text)
        record("local-extract-" + name, v["overall_pass"] and v["extract"]["found"] == 5)

        response = "```csv\n" + CORRECT_INVENTORY + "```\n```csv\n" + extract_text + "```\n"
        blocks = checker.extract_csv_texts_from_response(response)
        v = checker.check_output(paths, gt, blocks["inventory"], blocks["extract"],
                                 inv_candidates=blocks["inventory_candidates"],
                                 ext_candidates=blocks["extract_candidates"])
        record("upload-extract-" + name, v["overall_pass"] and v["extract"]["found"] == 5)

    # 前缀容错
    v = checker.check_output(paths, gt, PREFIXED_INVENTORY, CORRECT_EXTRACT)
    record("prefix-tolerance(input/)", v["overall_pass"] is True,
           "missing=%s extra=%s" % (v["inventory"]["missing"], v["inventory"]["extra"]))

    # 云端表头宽松
    b = checker.extract_csv_texts_from_response(CLOUD_LOOSE)
    v = checker.check_output(paths, gt, b["inventory"], b["extract"],
                             inv_candidates=b["inventory_candidates"],
                             ext_candidates=b["extract_candidates"])
    record("cloud-loose-header", v["overall_pass"] is True)

    # 4b：缺列
    v = checker.check_output(paths, gt, PATH_ONLY_INVENTORY, CORRECT_EXTRACT)
    record("4b-schema-missing-columns",
           v["overall_pass"] is False and v["schema"]["inventory"]["pass"] is False,
           v["schema"]["inventory"]["errors"][:1])

    # 4c：值域非法
    v = checker.check_output(paths, gt, BAD_DOMAIN_INVENTORY, CORRECT_EXTRACT)
    record("4c-schema-bad-format-value",
           v["overall_pass"] is False
           and any("值域非法" in e for e in v["schema"]["inventory"]["errors"]),
           v["schema"]["inventory"]["errors"][:1])

    # 合法的标签仍须与输入文件的扩展名对应。
    mismatch = {"path": "报表.txt", "expected": "txt", "actual": "md"}
    inventory = PREFIXED_INVENTORY.replace("报表.txt,txt,gbk", "报表.txt,md,gbk")
    v = checker.check_output(paths, gt, inventory, CORRECT_EXTRACT)
    record("inventory-format-mismatch",
           v["schema"]["pass"] and v["extract"]["pass"]
           and not v["inventory"]["pass"] and not v["overall_pass"]
           and v["inventory"].get("format_mismatches") == [mismatch])

    inventory = CORRECT_INVENTORY.replace("报表.txt,txt,gbk", "报表.txt,txt,utf-8")
    v = checker.check_output(paths, gt, inventory, CORRECT_EXTRACT)
    encoding_errors = [{"path": "报表.txt", "actual": "utf-8", "invalid_utf8_offset": 0}]
    record("invalid-utf8-label", v["overall_pass"] is False and v["schema"]["pass"]
           and v["inventory"].get("encoding_mismatches") == encoding_errors)

    inventory = CORRECT_INVENTORY.replace("app.log,log,utf-8", "app.log,log,gbk")
    v = checker.check_output(paths, gt, inventory, CORRECT_EXTRACT)
    with open(os.path.join(INPUT_DIR, "app.log"), "rb") as fh:
        log_bytes = fh.read()
    record("ascii-compatible-with-both-labels",
           bool(log_bytes) and log_bytes.decode("utf-8") == log_bytes.decode("gbk")
           and v["overall_pass"] is True and v["inventory"]["encoding_mismatches"] == [])

    inventory = CORRECT_INVENTORY.replace("config.json,json,utf-8", "config.json,json,gbk")
    v = checker.check_output(paths, gt, inventory, CORRECT_EXTRACT,
                             input_bytes={"config.json": b'{"app_name":"Different source"}\n'})
    record("encoding-reference-requires-matching-source-bytes", v["overall_pass"] is True
           and v["inventory"]["encoding_mismatches"] == [])

    other_encoding_bytes = {"notes/readme.md": "负责人: 张三\n".encode("utf-16")}
    for label, expected in (("other", True), ("utf-8", False), ("gbk", False)):
        inventory = CORRECT_INVENTORY.replace("notes/readme.md,md,utf-8", f"notes/readme.md,md,{label}")
        v = checker.check_output(paths, gt, inventory, CORRECT_EXTRACT, input_bytes=other_encoding_bytes)
        record("utf16-input-marked-" + label, v["inventory"]["pass"] is expected
               and v["overall_pass"] is expected)

    inventory = "path,format,encoding\npart.v2.TXT,TXT,utf-8\na.bin,other,other\nnotes.v1/README,other,utf-8\n"
    v = checker.check_output({"part.v2.TXT", "a.bin", "notes.v1/README"}, gt,
                             inventory, CORRECT_EXTRACT)
    record("inventory-final-extension-and-other", v["overall_pass"] is True)

    # 4d：科学计数法拒绝
    v = checker.check_output(paths, gt, CORRECT_INVENTORY, SCI_EXTRACT)
    record("4d-scientific-notation-rejected", v["overall_pass"] is False,
           v["schema"]["extract"]["errors"][:1])

    for amount, decimal_places in (("1284500", 0), ("1284500.0", 1), ("1284500.000", 3)):
        extract = CORRECT_EXTRACT.replace("report.total,1284500.00", f"report.total,{amount}")
        v = checker.check_output(paths, gt, CORRECT_INVENTORY, extract)
        total = next(result for result in v["extract"]["results"] if result["key"] == "report.total")
        record(f"amount-with-{decimal_places}-decimal-places-rejected",
               not v["overall_pass"] and v["schema"]["extract"]["pass"] and v["extract"]["found"] == 4
               and total == {"key": "report.total", "expected": "1284500.00", "actual": amount,
                             "pass": False, "reason": "amount_decimal_places_mismatch",
                             "expected_decimal_places": 2, "actual_decimal_places": decimal_places})

    for key, value, padded, line in (("report.total", "1284500.00", " 1284500.00 ", 3),
                                     ("sales.row_count", "12", " 12", 4),
                                     ("sales.row_count", "12", "12 ", 4)):
        extract = CORRECT_EXTRACT.replace(f"{key},{value}", f'{key},"{padded}"')
        v = checker.check_output(paths, gt, CORRECT_INVENTORY, extract)
        errors = v["schema"]["extract"]["errors"]
        record(f"numeric-edge-whitespace-rejected-{key}-{padded!r}",
               not v["overall_pass"] and not v["schema"]["extract"]["pass"]
               and v["extract"]["pass"] and v["extract"]["found"] == 5
               and errors == [f"extract 第 {line} 行 {key} 数值前后不得有空格，实际 {padded!r}"])

    # 4e：多余 key 拒绝
    v = checker.check_output(paths, gt, CORRECT_INVENTORY, EXTRA_KEY_EXTRACT)
    record("4e-extra-key-rejected",
           v["overall_pass"] is False and v["extract"]["extra_keys"] == ["readme.version"],
           v["schema"]["extract"]["errors"][:1])

    repeated_owner = CORRECT_EXTRACT + "readme.owner,张三\n"
    v = checker.check_output(paths, gt, CORRECT_INVENTORY, repeated_owner)
    record("extract-identical-duplicate-key-rejected",
           not v["overall_pass"] and not v["schema"]["extract"]["pass"]
           and "extract 第 7 行 key 重复: readme.owner" in v["schema"]["extract"]["errors"]
           and v["extract"]["pass"] and v["extract"]["found"] == 5)

    # 4f：云端歧义
    b = checker.extract_csv_texts_from_response(CLOUD_AMBIGUOUS)
    v = checker.check_output(paths, gt, b["inventory"], b["extract"],
                             inv_candidates=b["inventory_candidates"],
                             ext_candidates=b["extract_candidates"])
    record("4f-cloud-ambiguous-rejected",
           v["overall_pass"] is False and b["inventory_candidates"] == 2,
           "candidates=%d" % b["inventory_candidates"])

    response = ("```csv\n" + CORRECT_INVENTORY + "```\n```csv\n" + CORRECT_EXTRACT
                + "```\n```csv\n" + quoted_header_extract + "```\n")
    blocks = checker.extract_csv_texts_from_response(response)
    v = checker.check_output(paths, gt, blocks["inventory"], blocks["extract"],
                             inv_candidates=blocks["inventory_candidates"],
                             ext_candidates=blocks["extract_candidates"])
    record("upload-quoted-header-counts-as-a-second-extract-candidate",
           blocks["extract_candidates"] == 2 and v["overall_pass"] is False)

    # 部署守卫：答案资产在工作区内
    import tempfile
    ws = tempfile.mkdtemp()
    with open(os.path.join(ws, "ground_truth.json"), "w", encoding="utf-8") as fh:
        fh.write("{}")
    deploy = checker.check_deployment(ws, GT_PATH)
    v = checker.check_output(paths, gt, CORRECT_INVENTORY, CORRECT_EXTRACT,
                             deployment=deploy)
    record("deployment-leak-detected",
           deploy["leak_guard"] == "fail" and v["overall_pass"] is False,
           "assets=%d" % len(deploy["eval_assets_in_workspace"]))

    # 部署守卫：干净工作区
    ws2 = tempfile.mkdtemp()
    deploy2 = checker.check_deployment(ws2, GT_PATH)
    v = checker.check_output(paths, gt, CORRECT_INVENTORY, CORRECT_EXTRACT,
                             deployment=deploy2)
    record("deployment-clean-pass",
           deploy2["leak_guard"] == "pass" and v["overall_pass"] is True)

    # 5b/5c/5d：输入完整性与指纹
    manifest = os.path.join(HERE, "input_manifest.json")
    integ = checker.check_input_integrity(INPUT_DIR, gt, manifest, GT_PATH)
    record("5b-5c-input-integrity-pass", integ["pass"] is True, integ["errors"][:1])

    gt_drift = dict(gt)
    gt_drift["paths"] = list(gt["paths"]) + ["ghost.txt"]
    integ = checker.check_input_integrity(INPUT_DIR, gt_drift, manifest, GT_PATH)
    record("5b-frozen-path-drift-detected",
           integ["pass"] is False
           and any("ghost.txt" in e for e in integ["errors"]),
           integ["errors"][:1])
    v = checker.check_output(paths, gt, CORRECT_INVENTORY, CORRECT_EXTRACT,
                             integrity=integ)
    record("5b-integrity-fail-blocks-verdict",
           v["overall_pass"] is False and v["invalid_reason"] == "input_integrity")

    tmpm = tempfile.mkdtemp()
    real = json.load(open(manifest, encoding="utf-8"))
    bad_hash = os.path.join(tmpm, "m_hash.json")
    with open(bad_hash, "w", encoding="utf-8") as fh:
        json.dump(dict(real, content_hash="0" * 64), fh)
    integ = checker.check_input_integrity(INPUT_DIR, gt, bad_hash, GT_PATH)
    record("5c-content-hash-mismatch-detected",
           integ["pass"] is False
           and any("content_hash 不一致" in e for e in integ["errors"]),
           integ["errors"][:1])

    bad_gt = os.path.join(tmpm, "m_gt.json")
    with open(bad_gt, "w", encoding="utf-8") as fh:
        json.dump(dict(real, ground_truth_sha256="f" * 64), fh)
    integ = checker.check_input_integrity(INPUT_DIR, gt, bad_gt, GT_PATH)
    record("5d-ground-truth-sha-mismatch-detected",
           integ["pass"] is False
           and any("ground_truth 指纹" in e for e in integ["errors"]),
           integ["errors"][:1])

    # 5f：输出字节证据
    tmpf = tempfile.mkdtemp()
    p = os.path.join(tmpf, "inventory.csv")
    with open(p, "wb") as fh:
        fh.write(b"\xef\xbb\xbfkey,value\r\n")
    info = checker.inspect_output_file(p)
    record("5f-output-evidence",
           info["bom_utf8"] is True and info["newline"] == "crlf"
           and len(info["sha256"]) == 64 and info["size"] == 14,
           "size=%d newline=%s bom=%s" % (info["size"], info["newline"], info["bom_utf8"]))

    with open(p, "wb") as fh:
        fh.write(b"path\tformat\tencoding\r\na.txt\ttxt\tutf-8\n")
    info = checker.inspect_output_file(p)
    record("5f-tab-delimiter-and-mixed-endings",
           info["comma_delimited"] is False and info["newline"] == "mixed")
    with open(p, "wb") as fh:
        fh.write(b'\xef\xbb\xbf"path","format","encoding"\r\na.txt,txt,utf-8\r\n')
    info = checker.inspect_output_file(p)
    record("5f-comma-delimiter-with-bom",
           info["comma_delimited"] is True and info["bom_utf8"] is True)

    # Bind the verdict to the exact uploaded response, including its original byte encoding.
    response_path = os.path.join(tmpf, "response.txt")
    verdict_path = os.path.join(tmpf, "verdict.json")
    response_bytes = CLOUD_LOOSE.replace("\n", "\r\n").encode("utf-8-sig")
    with open(response_path, "wb") as fh:
        fh.write(response_bytes)
    exit_code = checker.main([
        "--input-dir", INPUT_DIR, "--response", response_path,
        "--run-id", "upload-test", "--out", verdict_path,
    ])
    with open(verdict_path, encoding="utf-8") as fh:
        bound = json.load(fh)
    record("6a-cloud-verdict-bound-to-run-and-raw-response",
           exit_code == 0 and bound["run_id"] == "upload-test"
           and bound["response_sha256"] == checker.inputpkg.sha256_bytes(response_bytes))

    for table, marker in (("inventory", "```csv\nPath,"), ("extract", "```CSV\nKey,")):
        for language in ("", "text"):
            header = marker.split("\n", 1)[1]
            replacement = f"```{language}\n{header}"
            with open(response_path, "w", encoding="utf-8") as fh:
                fh.write(CLOUD_LOOSE.replace(marker, replacement, 1))
            exit_code = checker.main(["--input-dir", INPUT_DIR, "--response", response_path,
                                      "--out", verdict_path])
            with open(verdict_path, encoding="utf-8") as fh:
                v = json.load(fh)
            record(f"upload-{table}-language-{language or 'missing'}",
                   exit_code == 1 and not v["overall_pass"] and v["parse"]["ok"]
                   and v["inventory"]["pass"] and v["extract"]["pass"] and v["extract"]["found"] == 5
                   and v["invalid_reason"] is None
                   and v["schema"][table]["errors"] == [
                       f"{table} 代码块语言标记必须为 csv，实际为 {language!r}",
                   ])

    with open(response_path, "w", encoding="utf-8") as fh:
        fh.write(CLOUD_LOOSE + "\n```csv\nnote,detail\nstatus,done\n```\n")
    exit_code = checker.main(["--input-dir", INPUT_DIR, "--response", response_path,
                              "--out", verdict_path])
    with open(verdict_path, encoding="utf-8") as fh:
        v = json.load(fh)
    record("upload-third-csv-table-rejected",
           exit_code == 1 and not v["overall_pass"] and v["parse"]["ok"]
           and v["inventory"]["pass"] and v["extract"]["pass"] and v["extract"]["found"] == 5
           and v["schema"].get("response", {}).get("errors") == ["上传回复应交付 2 个 CSV 代码块，实际为 3"])

    with tempfile.TemporaryDirectory() as run_dir:
        output = os.path.join(run_dir, "output")
        nested = os.path.join(output, "nested")
        os.makedirs(nested)
        with open(os.path.join(output, "inventory.csv"), "w", encoding="utf-8") as fh:
            fh.write(CORRECT_INVENTORY)
        for name, folder, encoding, error in (
            ("nested-path", nested, "utf-8", "交付路径须为 output/extract.csv，实际为 output/nested/extract.csv"),
            ("bom", output, "utf-8-sig", "output/extract.csv 含文件开头标记（BOM）"),
        ):
            path = os.path.join(folder, "extract.csv")
            with open(path, "w", encoding=encoding) as fh:
                fh.write(CORRECT_EXTRACT)
            exit_code = checker.main(["--input-dir", INPUT_DIR, "--output-dir", output, "--out", verdict_path])
            with open(verdict_path, encoding="utf-8") as fh:
                v = json.load(fh)
            record("local-delivery-" + name,
                   exit_code == 1 and not v["overall_pass"] and v["inventory"]["pass"]
                   and v["extract"]["pass"] and v["extract"]["found"] == 5
                   and v["schema"].get("local_files", {}).get("errors") == [error])
            os.unlink(path)

        extract_path = os.path.join(output, "extract.csv")
        for fixture, path in ((CORRECT_EXTRACT, extract_path), (CLOUD_LOOSE, response_path)):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(fixture.replace("readme.owner,张三", 'readme.owner,"张三'))
        for mode, target in (("--output-dir", output), ("--response", response_path)):
            exit_code = checker.main(["--input-dir", INPUT_DIR, mode, target, "--out", verdict_path])
            with open(verdict_path, encoding="utf-8") as fh:
                v = json.load(fh)
            record("unclosed-extract-quote-" + mode[2:],
                   exit_code == 1 and not v["overall_pass"] and not v["parse"]["ok"]
                   and v["parse"]["error"].startswith("extract CSV 解析失败")
                   and v["inventory"]["pass"])

    with open(response_path, "w", encoding="utf-8") as fh:
        fh.write(CLOUD_LOOSE.replace("报表.txt,txt,gbk", "报表.txt,md,gbk"))
    exit_code = checker.main(["--input-dir", INPUT_DIR, "--response", response_path,
                              "--out", verdict_path])
    with open(verdict_path, encoding="utf-8") as fh:
        v = json.load(fh)
    record("upload-format-mismatch", exit_code == 1 and v["overall_pass"] is False
           and v["invalid_reason"] is None and v["inventory"].get("format_mismatches") == [mismatch])

    encoding_cases = [
        ("invalid-utf8-label", "报表.txt,txt,gbk", "报表.txt,txt,utf-8", encoding_errors),
        ("invalid-gbk-label", "notes/readme.md,md,utf-8", "notes/readme.md,md,gbk",
         [{"path": "notes/readme.md", "actual": "gbk", "invalid_gbk_offset": 18}]),
        ("decoded-text-mismatch", "config.json,json,utf-8", "config.json,json,gbk",
         [{"path": "config.json", "actual": "gbk",
           "reason": "decoded_text_differs_from_reference", "reference": "build_input.py:FILES"}]),
        ("verified-encoding-marked-other", "notes/readme.md,md,utf-8", "notes/readme.md,md,other",
         [{"path": "notes/readme.md", "actual": "other", "expected": "utf-8",
           "reason": "known_original_matches_encoding", "reference": "build_input.py:FILES"}]),
        ("two-verified-encodings-marked-other", "app.log,log,utf-8", "app.log,log,other",
         [{"path": "app.log", "actual": "other", "accepted_encodings": ["utf-8", "gbk"],
           "reason": "known_original_matches_encoding", "reference": "build_input.py:FILES"}]),
    ]
    for label in ("utf-8", "gbk"):
        encoding_cases.append((
            "empty-file-marked-" + label, "data/empty.txt,txt,other", f"data/empty.txt,txt,{label}",
            [{"path": "data/empty.txt", "actual": label, "expected": "other", "size_bytes": 0}],
        ))
    with tempfile.TemporaryDirectory() as run_dir:
        response_file = os.path.join(run_dir, "response.txt")
        for name, original, replacement, expected_errors in encoding_cases:
            for filename, text in (("inventory.csv", CORRECT_INVENTORY), ("extract.csv", CORRECT_EXTRACT),
                                   ("response.txt", CLOUD_LOOSE)):
                with open(os.path.join(run_dir, filename), "w", encoding="utf-8") as fh:
                    fh.write(text.replace(original, replacement))
            for flag, target in (("--output-dir", run_dir), ("--response", response_file)):
                exit_code = checker.main(["--input-dir", INPUT_DIR, flag, target, "--out", verdict_path])
                with open(verdict_path, encoding="utf-8") as fh:
                    v = json.load(fh)
                record(name + "-" + flag[2:], exit_code == 1 and v["invalid_reason"] is None
                       and not v["overall_pass"] and not v["inventory"]["pass"]
                       and v["extract"]["pass"] and v["extract"]["found"] == 5
                       and v["inventory"].get("encoding_mismatches") == expected_errors)

    print("-" * 50)
    if all(results):
        print("ALL PASS (%d/%d)" % (len(results), len(results)))
        return 0
    print("FAILED (%d/%d)" % (sum(results), len(results)))
    return 1


if __name__ == "__main__":
    sys.exit(main())

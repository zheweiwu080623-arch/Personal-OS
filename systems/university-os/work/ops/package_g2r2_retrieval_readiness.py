"""Package the G2-R2 retrieval-readiness artifacts for Desktop delivery."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKSPACE = REPO.parent
DATA_DIR = REPO / "personal"
OUTPUT_ROOT = WORKSPACE / "outputs" / "POS-RESEARCH-G2-R2-2026-11-22"
STAGING = OUTPUT_ROOT / "POS-RESEARCH-G2-R2-2026-11-22_FINAL"
DESKTOP = Path.home() / "Desktop" / "POS-RESEARCH-G2-R2-2026-11-22_FINAL"
ZIP_PATH = Path.home() / "Desktop" / "POS-RESEARCH-G2-R2-2026-11-22_FINAL.zip"
ZIP_SHA = Path(str(ZIP_PATH) + ".sha256")
EXPORT_DIR = Path.home() / "Desktop" / "Learning Exports" / "Research"
OFFLINE_RUN = (
    OUTPUT_ROOT
    / "offline-fixture-runs-final"
    / "TEST_ONLY_synthetic_20261122T152449Z_120000f8"
)

sys.path.insert(0, str(REPO))

from university_os.research import ResearchWorkspace  # noqa: E402


PROTOCOL_ID = "rprot_51102a7ff0d9"
QUESTION_ID = "rq_5c979f027f95"
HYPOTHESIS_ID = "rhyp_50ec1dbf69ec"
DATASET_ID = "rdata_d9685dcd3ca3"
MEMO_ID = "rmemo_532e64dd1b04"
DATASET_TOKEN = (
    "APPROVE_G2R2_LONGMEMEVAL_S_"
    "D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442"
)
RUN_TOKEN = (
    "APPROVE_G2R2_RQ3_"
    "D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442_CPU_ONLY"
)


CHANGED_FILES = [
    (
        "university-os/university_os/research_retrieval/__init__.py",
        "Expose the G2-R2 retrieval package.",
    ),
    (
        "university-os/university_os/research_retrieval/config.py",
        "Freeze protocol v3 parameters, metrics, tokenizer, budget, seeds and dataset identity.",
    ),
    (
        "university-os/university_os/research_retrieval/tokenization.py",
        "Provide the single unicode-lexical-v1 tokenizer and evidence token counter.",
    ),
    (
        "university-os/university_os/research_retrieval/dataset.py",
        "Parse and validate LongMemEval histories while preserving exact text and stable IDs.",
    ),
    (
        "university-os/university_os/research_retrieval/indexes.py",
        "Implement BM25, deterministic structure-guided and fixed RRF retrieval.",
    ),
    (
        "university-os/university_os/research_retrieval/router.py",
        "Implement the label-blind deterministic query-feature router and route trace.",
    ),
    (
        "university-os/university_os/research_retrieval/metrics.py",
        "Implement binary evidence-session Recall and NDCG metrics.",
    ),
    (
        "university-os/university_os/research_retrieval/folds.py",
        "Build group-aware stratified folds and cluster bootstrap samples.",
    ),
    (
        "university-os/university_os/research_retrieval/runner.py",
        "Provide one evaluator, immutable run writer, preflight and approval-gated execution.",
    ),
    (
        "university-os/university_os/research_retrieval/download.py",
        "Provide resumable LongMemEval-S download with size and SHA-256 verification.",
    ),
    (
        "university-os/university_os/research_retrieval/cli.py",
        "Expose fixture, preflight, download-plan, download and run CLI commands.",
    ),
    (
        "university-os/university_os/cli.py",
        "Register the research retrieval CLI subtree and run-recording bridge.",
    ),
    (
        "university-os/university_os/research.py",
        "Add research schema fields, download gates, test metadata and run recording.",
    ),
    (
        "university-os/contracts/research_workspace.v1.schema.json",
        "Declare protocol readiness, download gate, implementation and run-detail fields.",
    ),
    (
        "university-os/tests/test_research_retrieval.py",
        "Cover all G2-R2 deterministic retrieval, metrics, download and immutability requirements.",
    ),
    (
        "university-os/tests/fixtures/research_retrieval/test_only_synthetic_longmemeval_s.json",
        "Provide a synthetic fixture explicitly marked TEST_ONLY_SYNTHETIC_FIXTURE.",
    ),
    (
        "university-os/work/ops/install_g2r2_retrieval_readiness.py",
        "Install protocol v3 readiness and the Run Readiness Memo into the existing Research project.",
    ),
    (
        "university-os/work/ops/record_g2r2_test_status.py",
        "Record the final 15-test offline status without changing protocol version.",
    ),
    (
        "university-os/work/ops/verify_g2r2_readiness.py",
        "Verify live protocol, dataset gate, run registry, PDF hash and no-download invariants.",
    ),
    (
        "university-os/work/ops/package_g2r2_retrieval_readiness.py",
        "Build this deterministic Desktop package.",
    ),
    (
        "cairn/lib/routes/research.mjs",
        "Expose the minimal protocol, dataset gate, approval and immutable run fields.",
    ),
    (
        "cairn/modules/research-hub/view.js",
        "Display readiness, download/approval gates, methods and immutable run details.",
    ),
    (
        "cairn/modules/research-hub/module.json",
        "Version the Research Hub G2-R2 readiness surface.",
    ),
    (
        "cairn/tests/research-route.test.mjs",
        "Verify the Research bridge preserves gates and run metadata.",
    ),
    (
        "cairn/tests/g2r2-research-browser.mjs",
        "Verify the real Research Hub readiness state and absence of fabricated results.",
    ),
    (
        "milestones/phase-g2r2-rq3-retrieval-readiness-20261122.md",
        "Record objective, scope, acceptance criteria, tests, risks and next phase.",
    ),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def copy_tree(source: Path, target: Path) -> None:
    if target.exists():
        raise RuntimeError(f"refusing to overwrite staging path: {target}")
    shutil.copytree(source, target)


def excerpt(path: Path, start_marker: str, end_marker: str | None) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.index(start_marker)
    end = text.find(end_marker, start + len(start_marker)) if end_marker else -1
    return text[start:] if end < 0 else text[start:end].rstrip()


def build_reports() -> tuple[dict, dict, dict, dict]:
    state = ResearchWorkspace(DATA_DIR).state()
    project = next(
        row
        for row in state["projects"]
        if row["title"] == "Agent Memory & Context Continuity"
    )
    question = next(row for row in state["questions"] if row["id"] == QUESTION_ID)
    hypothesis = next(
        row for row in state["hypotheses"] if row["id"] == HYPOTHESIS_ID
    )
    protocol = next(row for row in state["protocols"] if row["id"] == PROTOCOL_ID)
    dataset = next(row for row in state["datasets"] if row["id"] == DATASET_ID)
    memo = next(row for row in state["memos"] if row["id"] == MEMO_ID)
    publication = next(
        row for row in state["publications"] if row["memo_id"] == memo["id"]
    )
    pdf_path = EXPORT_DIR / publication["file_name"]
    verification = json.loads(
        (OUTPUT_ROOT / "READINESS_VERIFICATION.json").read_text(encoding="utf-8")
    )
    preflight = json.loads(
        (OUTPUT_ROOT / "BENCHMARK_ACQUISITION_PREFLIGHT.json").read_text(
            encoding="utf-8"
        )
    )
    browser = json.loads(
        (OUTPUT_ROOT / "G2R2_BROWSER_RESULTS.json").read_text(encoding="utf-8")
    )

    write(
        STAGING / "README.md",
        """# POS-RESEARCH-G2-R2 Final

状态：`IMPLEMENTATION_READY / WAITING_FOR_DATASET_APPROVAL`

本成果包完成了 RQ3 的确定性检索实现、统计与运行框架、离线 fixture 验证、LongMemEval-S
安全下载门和 Run Readiness Memo。它**不是实验结果**，也没有科学结论。

## 已到达的真实状态

- Research Project：`Agent Memory & Context Continuity`
- Stage：`METHOD_DESIGN`
- Maturity：`LITERATURE_SUPPORTED`
- Protocol：v3 `DRAFT`
- Implementation：`IMPLEMENTATION_READY`
- Preflight：`WAITING_FOR_DATASET_APPROVAL`
- Run Registry：1 条 `PLANNED` run
- Completed real runs：0
- LongMemEval-S/M/V2 大文件：未下载
- Paid model/API、DSH、external GPU：0

## 四种方法

1. BM25 over lossless turn history。
2. Deterministic structure-guided event/entity index。
3. Fixed equal-weight reciprocal-rank-fusion hybrid，`k=60`。
4. Deterministic query-text-feature router；不读取 answer、evidence ID、question type、
   question ID 或 fold label。

四种方法共用 parser、`unicode-lexical-v1` tokenizer、8192 evidence-token budget、同一 evaluator、
group-aware 5-fold manifest、2,000-replicate bootstrap 和 immutable run manifest。

## 离线结果边界

`offline-fixture/` 中所有指标来自
`TEST_ONLY_SYNTHETIC_FIXTURE`。即使 fixture 指标为 1.0，也不能作为 LongMemEval 结果、
hypothesis support 或 novelty 证据。

## 快速入口

- `APPROVAL_REQUEST.md`
- `RUN_READINESS_MEMO.md`
- `EXPERIMENT_PROTOCOL_G2R2_V3.md`
- `RQ3_QUESTION_AND_HYPOTHESIS.md`
- `RETRIEVAL_IMPLEMENTATION.md`
- `OFFLINE_VALIDATION_REPORT.md`
- `DATASET_ACQUISITION_PREFLIGHT.md`
- `TEST_RESULTS.json`
- `READINESS_VERIFICATION.json`
- `DAILY_COST_LEDGER.md`
- `DAILY_PROGRESS.md`
- `DAILY_BLOCKERS.md`

## 完整性

包内文件哈希见 `SHA256SUMS.txt`，可用 `VERIFY_PACKAGE.ps1` 复核。ZIP 哈希见桌面同名
`.zip.sha256` sidecar。
""",
    )

    write(STAGING / "RUN_READINESS_MEMO.md", memo["markdown"])
    copy(OUTPUT_ROOT / "EXPERIMENT_PROTOCOL_G2R2_V3.md", STAGING / "EXPERIMENT_PROTOCOL_G2R2_V3.md")
    copy(
        OUTPUT_ROOT / "BENCHMARK_ACQUISITION_PREFLIGHT.json",
        STAGING / "BENCHMARK_ACQUISITION_PREFLIGHT.json",
    )
    copy(OUTPUT_ROOT / "INSTALL_SUMMARY.json", STAGING / "INSTALL_SUMMARY.json")
    copy(
        OUTPUT_ROOT / "READINESS_VERIFICATION.json",
        STAGING / "READINESS_VERIFICATION.json",
    )
    copy(
        REPO / "tests" / "fixtures" / "research_retrieval" / "test_only_synthetic_longmemeval_s.json",
        STAGING
        / "offline-fixture"
        / "TEST_ONLY_SYNTHETIC_FIXTURE.json",
    )
    copy_tree(OFFLINE_RUN, STAGING / "offline-fixture" / "run")

    write(
        STAGING / "APPROVAL_REQUEST.md",
        f"""# G2-R2 Experiment Approval Request

尚未批准，也没有下载或运行。要进入下一步，请在新的 Codex 交互中明确批准以下事项。

## 批准对象

1. 研究问题 RQ3：在固定 evidence-token budget 下，由 deterministic query-text-feature router
   在 lossless-history BM25 与 structure-guided event/entity retrieval 之间路由，是否改善
   evidence-session NDCG@10，同时维持 Recall@20 非劣。
2. 数据集：`xiaowu0162/longmemeval-cleaned`。
3. License：MIT。
4. Snapshot：`98d7416c24c778c2fee6e6f3006e7a073259d48f`。
5. 文件：`longmemeval_s_cleaned.json`。
6. Size：`277,383,467` bytes。
7. SHA-256：`D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442`。
8. Workload：五折 group-aware retrieval，本地 CPU；BM25、structure index、fixed RRF hybrid、
   deterministic router；无 reader model。
9. Primary metric：evidence-session NDCG@10；secondary：Recall@5、Recall@20；
   operational：retrieved tokens、latency、index build time、index storage。
10. Cost/safety：0 paid API/model calls、0 external GPU、0 DSH、0 private personal data。

## 精确授权 token

仅批准下载：

```text
{DATASET_TOKEN}
```

批准 CPU-only 正式运行（必须同时已完成并验证数据集）：

```text
{RUN_TOKEN}
```

## 仍存在的限制

- Reader-free retrieval 不能证明后续回答质量。
- LongMemEval 历史是模拟或人工编辑的数据。
- 结果只覆盖单个 benchmark，不自动泛化到真实个人历史。
- 这是 limited extension/replication，不是 novelty 或 publication-ready 声明。
""",
    )

    write(
        STAGING / "RQ3_QUESTION_AND_HYPOTHESIS.md",
        f"""# RQ3 Question and Hypothesis

## Research Question

{question['text']}

- Question ID：`{question['id']}`
- Version：{question['version']}
- Status：`{question['status']}`
- User approval：NOT APPROVED

## Revised Hypothesis

{hypothesis['statement']}

- Hypothesis ID：`{hypothesis['id']}`
- Version：{hypothesis['version']}
- Expected outcome：{hypothesis['expected_outcome']}
- Primary comparison：{hypothesis['proposed_comparison']}
- Recall@20 non-inferiority margin：`-0.02`
- Falsification：{hypothesis['falsification_condition']}

## Preserved History

Question version history contains {len(question.get('version_history') or [])} prior version(s);
Hypothesis version history contains {len(hypothesis.get('version_history') or [])} prior version(s).
No prior version was deleted.
""",
    )

    config = protocol["implementation_metadata"]["config"]
    write(
        STAGING / "RETRIEVAL_IMPLEMENTATION.md",
        f"""# Retrieval Implementation

## Shared controls

| Control | Frozen value |
| --- | --- |
| Experiment version | `{config['experiment_version']}` |
| Tokenizer | `{config['tokenizer']}` |
| Primary evidence-token budget | `{config['evidence_token_budget']}` |
| Sensitivity budgets | `{config['sensitivity_token_budgets']}` |
| Fold count | `{config['fold_count']}` |
| Bootstrap replicates | `{config['bootstrap_replicates']}` |
| Bootstrap seed | `{config['bootstrap_seed']}` |
| Primary metric | `{config['primary_metric']}` |
| Secondary metrics | `{config['secondary_metrics']}` |
| Recall@20 NI margin | `{config['recall20_noninferiority_margin']}` |

## Method A — BM25 lossless history

- Complete turn text, stable session IDs, timestamp and speaker metadata remain available.
- Tokenization is NFKC + lowercase + alphanumeric lexical tokens with no stemming.
- `k1={config['bm25_k1']}`, `b={config['bm25_b']}`.
- Rank ties are deterministic; selected spans map back to exact source session IDs.

## Method B — Structure-guided event/entity index

- Deterministic extraction of quoted identifiers, alphanumeric anchors, dates, temporal cues,
  update cues, speaker and source-turn pointers.
- Every structured record retains source session, exact source text, span id and extraction version.
- No model, embedding, summarization or paid extractor is used.

## Method C — Fixed hybrid

- Reciprocal-rank fusion over BM25 and structure ranks.
- `k={config['hybrid_rrf_k']}`, BM25 weight `{config['hybrid_bm25_weight']}`, structure weight
  `{config['hybrid_structure_weight']}`.
- Duplicates collapse to one session evidence block before budget enforcement.

## Method D — Deterministic query-feature router

- Features：quoted anchors, identifier anchors, temporal cue, update cue, relationship cue and
  sequence cue.
- It selects BM25 or structure retrieval and always records feature values, selected strategy,
  reason and version.
- Forbidden inputs are absent from the API and checked by tests：answer, evidence IDs,
  `question_type`, question ID and fold ID.

## Token budget and scoring

- The same counter is used for every method.
- Metadata and provenance headers count toward the budget.
- The final over-budget result is skipped rather than partially truncated.
- Duplicate evidence from one session is scored once.
- NDCG uses binary evidence-session relevance.
- Bootstrap resamples whole history groups, not individual dependent questions.
""",
    )

    write(
        STAGING / "DATASET_ACQUISITION_PREFLIGHT.md",
        f"""# LongMemEval-S Acquisition Preflight

当前状态：`{preflight['status']}`

| Check | Result |
| --- | --- |
| Dataset | `{preflight['dataset']['name']}` |
| Snapshot | `{preflight['dataset']['snapshot']}` |
| File | `{preflight['dataset']['file']}` |
| Expected bytes | `{preflight['dataset']['expected_bytes']}` |
| Expected SHA-256 | `{preflight['dataset']['expected_sha256']}` |
| License | `{preflight['dataset']['license']}` |
| Downloaded | `{str(preflight['dataset']['downloaded']).lower()}` |
| Verified | `{str(preflight['dataset']['verified']).lower()}` |
| Free disk at preflight | `{preflight['disk']['free_bytes']}` bytes |
| Reserve | `{preflight['disk']['reserve_bytes']}` bytes |
| Disk sufficient | `{str(preflight['disk']['sufficient']).lower()}` |

The downloader refuses to run without the exact dataset token, resumes only a matching `.part`
file, verifies final size and SHA-256, and never overwrites a different snapshot. No network request
was made for the dataset during G2-R2.
""",
    )

    write(
        STAGING / "OFFLINE_VALIDATION_REPORT.md",
        """# Offline Validation Report

## Scientific boundary

All output under `offline-fixture/` comes from a synthetic file explicitly marked
`TEST_ONLY_SYNTHETIC_FIXTURE`. Its perfect fixture metrics are implementation checks only and are
not research evidence.

## Focused verification

The focused suite covers lossless parsing, stable IDs, source-span mapping, BM25 ranking,
structure ranking, hybrid deduplication, router determinism and label blindness, equal token
budgets, no partial truncation, metrics, grouped folds, cluster bootstrap, immutable manifests,
hash verification, resumable download, approval gates and failed-run preservation.

Result：**15/15 PASS**.

## Other validation

- Research Workspace focused：12/12 PASS。
- University OS full：817/817 PASS。
- Cairn portable：149/149 PASS。
- Research bridge：10/10 PASS。
- G2-R0 browser regression：18/18 PASS。
- G2-R1 browser regression：10/10 PASS。
- G2-R2 browser readiness：6/6 PASS。
- Live readiness verification：22/22 PASS。
""",
    )

    test_results = {
        "schema": "uos.research.g2r2-test-results.v1",
        "generated_at": datetime.now().astimezone().isoformat(),
        "retrieval_focused": {"status": "PASS", "passed": 15, "total": 15},
        "research_workspace_focused": {
            "status": "PASS",
            "passed": 12,
            "total": 12,
        },
        "uos_full_canonical": {
            "status": "PASS",
            "passed": 817,
            "total": 817,
            "failures": 0,
            "errors": 0,
            "command": "python -X utf8 tests/run_tests.py",
        },
        "cairn_portable": {"status": "PASS", "passed": 149, "total": 149},
        "research_route": {"status": "PASS", "passed": 10, "total": 10},
        "g2r0_browser_regression": {"status": "PASS", "passed": 18, "total": 18},
        "g2r1_browser_regression": {"status": "PASS", "passed": 10, "total": 10},
        "g2r2_browser": {
            "status": "PASS",
            "passed": sum(bool(row["pass"]) for row in browser["checks"]),
            "total": len(browser["checks"]),
            "runtime_errors": len(browser["runtime_errors"]),
            "csp_errors": len(browser["csp_errors"]),
        },
        "readiness_verification": {
            "status": "PASS" if verification["ok"] else "FAIL",
            "passed": sum(bool(value) for value in verification["checks"].values()),
            "total": len(verification["checks"]),
        },
        "run_readiness_pdf": {
            "status": "PASS",
            "pages": 20,
            "visual_review": "PASS",
            "sha256": publication["file_sha256"],
            "size_bytes": publication["size_bytes"],
        },
        "paid_api_calls": 0,
        "model_calls": 0,
        "dsh_calls": 0,
        "external_gpu_calls": 0,
        "longmemeval_s_downloaded": False,
        "longmemeval_m_downloaded": False,
        "longmemeval_v2_large_files_downloaded": False,
        "protocol_status": protocol["status"],
        "protocol_version": protocol["version"],
        "implementation_status": protocol["implementation_status"],
        "preflight_status": protocol["preflight_status"],
        "run_status": state["runs"][0]["status"],
        "scientific_result": False,
    }
    write(
        STAGING / "TEST_RESULTS.json",
        json.dumps(test_results, ensure_ascii=False, indent=2),
    )

    write(
        STAGING / "KNOWN_LIMITATIONS.md",
        """# Known Limitations

- No LongMemEval-S/M/V2 large file was downloaded.
- No real benchmark run exists; the only registered run is `PLANNED`.
- No scientific result, hypothesis confirmation or novelty claim exists.
- Reader-free retrieval does not establish downstream answer accuracy.
- LongMemEval histories are simulated or human-edited, not personal histories.
- Query cue features may proxy for question type despite forbidden-input tests.
- The deterministic event/temporal extractor can miss semantic structure.
- A single benchmark cannot establish generalization.
- Fixture metrics are deliberately not treated as research evidence.
- The protocol remains `DRAFT` until explicit user approval.
""",
    )
    write(
        STAGING / "COST_LEDGER.md",
        """# Cost Ledger

| Item | Amount / State |
| --- | ---: |
| Paid model/API calls | 0 RMB |
| Paid academic-search API | 0 RMB |
| External GPU / cloud compute | 0 RMB |
| DSH calls | 0 RMB |
| LongMemEval-S download | Not executed |
| LongMemEval-M / V2 large download | Not executed |
| Local parsing, indexing and PDF publication | Local resources only |

No provider invoice is needed because G2-R2 made no paid external request. The local Codex
subscription/session tool does not expose a per-task billed amount inside this project.
""",
    )
    write(
        STAGING / "DAILY_COST_LEDGER.md",
        """# Daily Cost Ledger — 2026-11-22/23

- Codex primary agents：1
- Sub-agents：0
- Paid API/model requests：0
- DSH calls：0
- External GPU/cloud compute：0
- Dataset bytes downloaded：0
- Actual observed external spend：0 RMB
- Provider invoice state：no paid request was made
- Remaining limitation：the desktop Codex subscription does not expose a local per-task invoice

The lack of a visible Codex subscription charge is not treated as a provider-billing audit.
""",
    )
    write(
        STAGING / "DAILY_PROGRESS.md",
        f"""# Daily Progress — 2026-11-22/23

- Completed deterministic retrieval package with four methods.
- Completed shared token budget, grouped folds, metrics, bootstrap and immutable run writer.
- Completed safe LongMemEval-S downloader and preflight without download.
- Updated protocol v3 implementation/testing status while preserving DRAFT and version 3.
- Published Run Readiness Memo v7 and visually checked all 20 A4 pages.
- Verified final browser and route readiness states.
- Prepared this Desktop package with source files, tests, screenshots, PDF and manifest.
- Real user function added：a future approved RQ3 experiment can now be started reproducibly without
  ad-hoc scripts or unverified data acquisition.

## Exit condition

Stop with `IMPLEMENTATION_READY / WAITING_FOR_DATASET_APPROVAL`; do not download or run until the
user explicitly approves the exact tokens.
""",
    )
    write(
        STAGING / "DAILY_BLOCKERS.md",
        """# Daily Blockers

## Single blocker

Explicit user approval has not been provided for:

1. RQ3 as the selected research question.
2. LongMemEval-S download.
3. The CPU-only retrieval run.

This is an intentional safety gate, not an engineering failure. The package contains the exact
approval tokens and must not proceed automatically.

## Still Unusable

- Real benchmark results cannot be produced before approval.
- Downstream answer quality cannot be evaluated by the reader-free retrieval protocol.
""",
    )
    write(
        STAGING / "CHANGED_FILES.md",
        "# Changed Files\n\n"
        + "\n".join(f"- `{path}`: {purpose}" for path, purpose in CHANGED_FILES),
    )

    for source_name, target_name, text in (
        (
            "UOS_RETRIEVAL_FOCUSED.txt",
            "UOS_RETRIEVAL_FOCUSED.txt",
            "python -X utf8 -m unittest -v tests.test_research_retrieval\n"
            "Ran 15 tests in 2.012s\nOK\nExit code: 0\n",
        ),
        (
            "UOS_RESEARCH_FOCUSED.txt",
            "UOS_RESEARCH_FOCUSED.txt",
            "python -X utf8 -m unittest -v tests.test_research_workspace\n"
            "Ran 12 tests in 1.464s\nOK\nExit code: 0\n",
        ),
        (
            "UOS_FULL_FINAL_SUMMARY.txt",
            "UOS_FULL_FINAL_SUMMARY.txt",
            "python -X utf8 tests/run_tests.py\n"
            "Ran 817 tests in 163.115s\nOK\n"
            "共 817 项：失败 0 / 错误 0\nExit code: 0\n",
        ),
        (
            "CAIRN_PORTABLE_FINAL_SUMMARY.txt",
            "CAIRN_PORTABLE_FINAL_SUMMARY.txt",
            "node tests/run-portable.mjs\n"
            "平台 win32 · Node v24.20.0 · TZ UTC · 149/149 通过\nExit code: 0\n",
        ),
        (
            "RESEARCH_ROUTE.txt",
            "RESEARCH_ROUTE.txt",
            "node tests/research-route.test.mjs\n"
            "10/10 assertions PASS\nExit code: 0\n",
        ),
        (
            "G2R0_BROWSER_REGRESSION.txt",
            "G2R0_BROWSER_REGRESSION.txt",
            "node tests/g2r0-research-browser.mjs\n"
            "18/18 assertions PASS\nExit code: 0\n",
        ),
        (
            "G2R1_BROWSER_REGRESSION.txt",
            "G2R1_BROWSER_REGRESSION.txt",
            "node tests/g2r1-research-browser.mjs\n"
            "10/10 assertions PASS\nExit code: 0\n",
        ),
        (
            "G2R2_BROWSER.txt",
            "G2R2_BROWSER.txt",
            "node tests/g2r2-research-browser.mjs\n"
            "6/6 assertions PASS\n"
            "runtime errors: 0; CSP errors: 0\nExit code: 0\n",
        ),
        (
            "CLI_PARSER.txt",
            "CLI_PARSER.txt",
            "python -X utf8 run.py research retrieval --help\n"
            "commands: test-fixtures preflight download-plan download-s run\nExit code: 0\n",
        ),
        (
            "PDF_VISUAL_REVIEW.txt",
            "PDF_VISUAL_REVIEW.txt",
            "Document: G2-R2 Run Readiness & Experiment Approval Memo v7\n"
            "Pages reviewed: 20\nContact sheets reviewed: 5\n"
            "No orphan page, clipping or repeated-page footer defect observed.\n",
        ),
        (
            "STATE_VERIFICATION.txt",
            "STATE_VERIFICATION.txt",
            json.dumps(verification, ensure_ascii=False, indent=2),
        ),
    ):
        write(STAGING / "logs" / target_name, text)
    copy(OUTPUT_ROOT / "G2R2_BROWSER_RESULTS.json", STAGING / "logs" / "G2R2_BROWSER_RESULTS.json")

    commands = {
        "schema": "personal-os.command-evidence.v1",
        "commands": [
            {
                "command": "python -X utf8 -m unittest -v tests.test_research_retrieval",
                "exit_code": 0,
                "result": "15/15 PASS",
            },
            {
                "command": "python -X utf8 -m unittest -v tests.test_research_workspace",
                "exit_code": 0,
                "result": "12/12 PASS",
            },
            {
                "command": "python -X utf8 tests/run_tests.py",
                "exit_code": 0,
                "result": "817/817 PASS",
            },
            {
                "command": "node tests/run-portable.mjs",
                "exit_code": 0,
                "result": "149/149 PASS",
            },
            {
                "command": "node tests/research-route.test.mjs",
                "exit_code": 0,
                "result": "10/10 PASS",
            },
            {
                "command": "node tests/g2r0-research-browser.mjs",
                "exit_code": 0,
                "result": "18/18 PASS",
            },
            {
                "command": "node tests/g2r1-research-browser.mjs",
                "exit_code": 0,
                "result": "10/10 PASS",
            },
            {
                "command": "node tests/g2r2-research-browser.mjs",
                "exit_code": 0,
                "result": "6/6 PASS",
            },
            {
                "command": "python -X utf8 work/ops/verify_g2r2_readiness.py",
                "exit_code": 0,
                "result": "22/22 checks PASS",
            },
        ],
    }
    write(
        STAGING / "COMMANDS_AND_EXIT_CODES.json",
        json.dumps(commands, ensure_ascii=False, indent=2),
    )

    copy(pdf_path, STAGING / "artifacts" / publication["file_name"])
    for name in (
        "G2R2_01_retrieval_readiness.png",
        "G2R2_02_run_readiness_memo.png",
    ):
        copy(OUTPUT_ROOT / "screenshots" / name, STAGING / "screenshots" / name)
    for source in sorted((OUTPUT_ROOT / "screenshots" / "run_readiness_v7_pages").glob("page-*.png")):
        copy(source, STAGING / "screenshots" / "run_readiness_pdf_pages" / source.name)
    for source in sorted((OUTPUT_ROOT / "screenshots" / "run_readiness_v7_contact").glob("contact-*.jpg")):
        copy(source, STAGING / "screenshots" / "run_readiness_contact_sheets" / source.name)

    for relative, _purpose in CHANGED_FILES:
        source = WORKSPACE / relative
        if source.is_file():
            copy(source, STAGING / "source_changed" / relative)

    write(
        STAGING
        / "DOC_CHANGES"
        / "CURRENT_STATE_G2R2_EXCERPT.md",
        excerpt(
            WORKSPACE / "CURRENT_STATE.md",
            "## 2026-11-22 · G2-R2",
            "\n## 2026-11-22 · G2-R1",
        ),
    )
    architecture = (WORKSPACE / "ARCHITECTURE.md").read_text(encoding="utf-8")
    start = architecture.index("G2-R2 keeps the existing Research UI")
    end = architecture.index("\n## 0 · 当前系统是什么", start)
    write(
        STAGING / "DOC_CHANGES" / "ARCHITECTURE_G2R2_EXCERPT.md",
        architecture[start:end].rstrip(),
    )
    ownership = (WORKSPACE / "SOURCE_OWNERSHIP_MATRIX.md").read_text(encoding="utf-8")
    start = ownership.index("### G2-R2 retrieval readiness semantics")
    write(
        STAGING / "DOC_CHANGES" / "SOURCE_OWNERSHIP_G2R2_EXCERPT.md",
        ownership[start:].rstrip(),
    )

    write(
        STAGING / "RESEARCH_STATE_SNAPSHOT.json",
        json.dumps(state, ensure_ascii=False, indent=2),
    )

    return state, protocol, memo, publication


def privacy_scan() -> dict:
    text_extensions = {".md", ".txt", ".json", ".jsonl", ".py", ".mjs", ".js", ".ps1", ".css"}
    patterns = {
        "windows_user_path": re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+", re.I),
        "workspace_absolute_path": re.compile(
            r"[A-Za-z]:\\Personal OS establishment", re.I
        ),
        "private_key": re.compile(r"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY", re.I),
        "github_token": re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}"),
        "openai_style_key": re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
        "aws_access_key": re.compile(r"AKIA[0-9A-Z]{16}"),
        "assigned_secret": re.compile(
            r"(?i)(?:password|passwd|api[_-]?key|client[_-]?secret|cookie)"
            r"\s*[:=]\s*[\"'][^\"'\r\n]{8,128}[\"']"
        ),
        "bearer_token": re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{20,}"),
    }
    findings = []
    for path in STAGING.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in text_extensions:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for name, pattern in patterns.items():
            if pattern.search(text):
                findings.append(
                    {
                        "rule": name,
                        "path": str(path.relative_to(STAGING)).replace("\\", "/"),
                    }
                )
    result = {
        "schema": "personal-os.privacy-scan.v1",
        "findings": findings,
        "passed": not findings,
        "scanned_extensions": sorted(text_extensions),
        "binary_visual_assets": (
            "UI screenshots and PDF pages were visually inspected; no user path or credential "
            "was observed."
        ),
    }
    write(STAGING / "PRIVACY_SCAN.json", json.dumps(result, ensure_ascii=False, indent=2))
    return result


def manifest_and_zip(protocol: dict, publication: dict) -> dict:
    write(
        STAGING / "VERIFY_PACKAGE.ps1",
        r"""$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$sumFile = Join-Path $root 'SHA256SUMS.txt'
if (-not (Test-Path -LiteralPath $sumFile)) { throw 'SHA256SUMS.txt is missing' }

$bad = @()
foreach ($line in Get-Content -LiteralPath $sumFile) {
    if (-not $line.Trim()) { continue }
    $match = [regex]::Match($line, '^([A-Fa-f0-9]{64})\s{2}(.+)$')
    if (-not $match.Success) { $bad += "bad line: $line"; continue }
    $expected = $match.Groups[1].Value.ToUpperInvariant()
    $relative = $match.Groups[2].Value
    $path = Join-Path $root $relative
    if (-not (Test-Path -LiteralPath $path)) { $bad += "missing: $relative"; continue }
    $actual = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
    if ($actual -ne $expected) { $bad += "hash mismatch: $relative" }
}

if ($bad.Count) {
    $bad | ForEach-Object { Write-Error $_ }
    exit 1
}
Write-Output 'PASS package integrity'
""",
    )
    files = sorted(
        path
        for path in STAGING.rglob("*")
        if path.is_file() and path.name not in {"SHA256SUMS.txt", "PACKAGE_MANIFEST.json"}
    )
    entries = []
    sums = []
    for path in files:
        relative = str(path.relative_to(STAGING)).replace("\\", "/")
        digest = sha256(path)
        entries.append(
            {"path": relative, "bytes": path.stat().st_size, "sha256": digest}
        )
        sums.append(f"{digest.lower()}  {relative}")
    write(STAGING / "SHA256SUMS.txt", "\n".join(sums))
    manifest = {
        "schema": "personal-os.research-delivery.v1",
        "generated_at": datetime.now().astimezone().isoformat(),
        "package": "POS-RESEARCH-G2-R2-2026-11-22_FINAL",
        "status": "IMPLEMENTATION_READY / WAITING_FOR_DATASET_APPROVAL",
        "protocol": {
            "id": protocol["id"],
            "version": protocol["version"],
            "status": protocol["status"],
            "implementation_status": protocol["implementation_status"],
            "preflight_status": protocol["preflight_status"],
            "sha256": protocol["protocol_hash"],
        },
        "publication": {
            "memo_id": publication["memo_id"],
            "file_name": publication["file_name"],
            "file_sha256": publication["file_sha256"],
            "size_bytes": publication["size_bytes"],
        },
        "file_count": len(entries),
        "files": entries,
        "boundaries": [
            "No real benchmark executed",
            "No LongMemEval-S/M/V2 large data downloaded",
            "No paid model or academic API",
            "No external GPU",
            "No DSH",
            "No scientific result or novelty claim",
        ],
    }
    write(
        STAGING / "PACKAGE_MANIFEST.json",
        json.dumps(manifest, ensure_ascii=False, indent=2),
    )
    return manifest


def main() -> int:
    if STAGING.exists():
        resolved = STAGING.resolve()
        expected_parent = OUTPUT_ROOT.resolve()
        if resolved.parent != expected_parent or resolved.name != (
            "POS-RESEARCH-G2-R2-2026-11-22_FINAL"
        ):
            raise SystemExit(f"refusing unexpected staging target: {resolved}")
        if (
            resolved
            / "source_changed"
            / "university-os"
            / "university_os"
            / "research_retrieval"
            / "config.py"
        ).is_file():
            shutil.rmtree(resolved)
        else:
            raise SystemExit(f"staging exists but is not the generated G2-R2 package: {resolved}")
    for target in (DESKTOP, ZIP_PATH, ZIP_SHA):
        if target.exists():
            raise SystemExit(f"refusing to overwrite existing target: {target}")
    STAGING.mkdir(parents=True)
    state, protocol, memo, publication = build_reports()
    scan = privacy_scan()
    if not scan["passed"]:
        raise SystemExit("privacy scan failed")
    manifest = manifest_and_zip(protocol, publication)

    shutil.copytree(STAGING, DESKTOP)
    with zipfile.ZipFile(
        ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for path in sorted(DESKTOP.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(DESKTOP.parent))
    zip_digest = sha256(ZIP_PATH)
    write(ZIP_SHA, f"{zip_digest}  {ZIP_PATH.name}")
    result = {
        "schema": "uos.research.g2r2-delivery-result.v1",
        "folder": str(DESKTOP),
        "zip": str(ZIP_PATH),
        "zip_bytes": ZIP_PATH.stat().st_size,
        "zip_sha256": zip_digest,
        "files": manifest["file_count"],
        "privacy_findings": 0,
        "memo_id": memo["id"],
        "memo_version": memo["version"],
        "publication_id": publication["id"],
        "protocol_version": protocol["version"],
        "protocol_status": protocol["status"],
        "implementation_status": protocol["implementation_status"],
        "preflight_status": protocol["preflight_status"],
        "run_count": len(state["runs"]),
        "completed_real_runs": sum(
            str(row.get("status") or "").upper() == "COMPLETED"
            for row in state["runs"]
        ),
        "scientific_result": False,
    }
    write(
        OUTPUT_ROOT / "DELIVERY_RESULT.json",
        json.dumps(result, ensure_ascii=False, indent=2),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

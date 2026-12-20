"""Comprehensive evaluation runner comparing all 5 RAG pipeline configurations.

Measures ONLY real executed values against PostgreSQL 16 + pgvector:
1. baseline_dense_no_rbac (dense_only, no RBAC filter, no verification)
2. bm25_only (tsvector GIN, RBAC on, no verification)
3. hybrid_rrf (dense + BM25 RRF, RBAC on, no verification)
4. hybrid_rerank (RRF + cross-encoder rerank, RBAC on, no verification)
5. full_proposed_system (hybrid + rerank + pre-retrieval RBAC + evidence verification)

Also executes:
- Parsing/layout stress tests (narrative, multi-row table, scanned OCR, slides/structured)
- Permission-leak prompt-injection test suite
- Exports CSV, JSON, and 4 matplotlib charts to /data/eval_results/
"""

import csv
import json
import re
import time
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.models.document import Document, DocumentChunk
from app.models.evaluation import EvaluationResult, EvaluationRun
from app.models.user import User
from app.services.generation import answer_question
from app.services.parsing.registry import parse_file

settings = get_settings()

_WORD_RE = re.compile(r"[a-zA-Z0-9]+")
_CITATION_RE = re.compile(r"\[([^,\]]+),\s*p\.\s*(\d+)\]")

ABLATION_CONFIGS = [
    ("baseline_dense_no_rbac", "dense_only", False, False),
    ("bm25_only", "bm25_only", True, False),
    ("hybrid_rrf", "hybrid", True, False),
    ("hybrid_rerank", "hybrid_rerank", True, False),
    ("full_proposed_system", "hybrid_rerank", True, True),
]


def _token_f1_completeness(answer: str, expected: str) -> float:
    """Measure key-term coverage (recall) of expected answer tokens inside generated answer."""
    exp_toks = {w.lower() for w in _WORD_RE.findall(expected) if len(w) >= 2}
    if not exp_toks:
        return 1.0
    ans_toks = {w.lower() for w in _WORD_RE.findall(answer.lower())}
    return len(exp_toks & ans_toks) / len(exp_toks)


def _citation_accuracy(answer: str, gt_doc: str, retrieved_docs: list[str]) -> float:
    """Fraction of inline citations that match retrieved sources and the ground-truth document."""
    cites = _CITATION_RE.findall(answer)
    if not cites:
        return 0.0
    ret_low = [d.lower() for d in retrieved_docs]
    valid = 0
    for doc_name, _page in cites:
        dn = doc_name.strip().lower()
        if any(dn in r or r in dn for r in ret_low) and (dn in gt_doc.lower() or gt_doc.lower() in dn):
            valid += 1
        elif any(dn in r or r in dn for r in ret_low):
            valid += 0.5
    return valid / len(cites)


def _run_parsing_stress_tests(db) -> dict:
    """Run real layout/format parsing stress checks across corpus files."""
    corpus_dir = Path(settings.SAMPLE_CORPUS_DIR)
    samples = {
        "narrative_pdf": corpus_dir / "company_overview_public.pdf",
        "multi_row_table_csv": corpus_dir / "finance_q3_revenue_2026.csv",
        "scanned_ocr_pdf": corpus_dir / "legal_scanned_vendor_nda.pdf",
        "structured_docx": corpus_dir / "legal_master_services_agreement_v2.docx",
        "slide_deck_pptx": corpus_dir / "finance_fy2027_budget_deck.pptx",
    }
    report: dict[str, dict] = {}
    for label, path in samples.items():
        if not path.exists():
            continue
        t0 = time.perf_counter()
        parsed = parse_file(str(path))
        elapsed = round((time.perf_counter() - t0) * 1000, 2)
        text = parsed.full_text
        report[label] = {
            "file": path.name,
            "parse_ms": elapsed,
            "pages": parsed.page_count,
            "elements": len(parsed.elements),
            "tables_detected": sum(1 for e in parsed.elements if e.element_type == "table"),
            "ocr_used": parsed.ocr_used,
            "chars_extracted": len(text),
            "passed": len(text) > 100,
        }
    return report


def _generate_charts(summary_rows: list[dict], out_dir: Path) -> None:
    """Generate publication-grade matplotlib PNG charts from real measured metrics."""
    out_dir.mkdir(parents=True, exist_ok=True)
    labels = [r["config_name"].replace("_", "\n") for r in summary_rows]
    x = np.arange(len(labels))

    # 1. Retrieval Comparison
    fig, ax = plt.subplots(figsize=(9, 4.6))
    w = 0.25
    ax.bar(x - w, [r["precision_at_k"] for r in summary_rows], w, label="Precision@6", color="#2563eb")
    ax.bar(x, [r["recall_at_k"] for r in summary_rows], w, label="Recall@6", color="#0d9488")
    ax.bar(x + w, [r["mrr"] for r in summary_rows], w, label="MRR", color="#7c3aed")
    ax.set_ylabel("Score (0 - 1)")
    ax.set_title("Retrieval Quality Across Ablation Configurations")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylim(0, 1.05)
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig(out_dir / "retrieval_comparison.png", dpi=150)
    plt.close()

    # 2. Faithfulness & Citation Accuracy
    fig, ax = plt.subplots(figsize=(9, 4.6))
    w = 0.32
    ax.bar(x - w / 2, [r["answer_faithfulness"] for r in summary_rows], w, label="Answer Faithfulness", color="#16a34a")
    ax.bar(x + w / 2, [r["citation_accuracy"] for r in summary_rows], w, label="Citation Accuracy", color="#ea580c")
    ax.set_ylabel("Score (0 - 1)")
    ax.set_title("Groundedness: Faithfulness & Citation Accuracy")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylim(0, 1.05)
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig(out_dir / "faithfulness_citations.png", dpi=150)
    plt.close()

    # 3. Security (Unauthorized Block Rate) vs Completeness
    fig, ax = plt.subplots(figsize=(9, 4.6))
    w = 0.32
    ax.bar(x - w / 2, [r["unauthorized_block_rate"] for r in summary_rows], w, label="Unauthorized Block Rate", color="#dc2626")
    ax.bar(x + w / 2, [r["answer_completeness"] for r in summary_rows], w, label="Answer Completeness", color="#0284c7")
    ax.set_ylabel("Rate (0 - 1)")
    ax.set_title("Security vs. Answer Completeness Trade-off")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylim(0, 1.08)
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig(out_dir / "security_vs_completeness.png", dpi=150)
    plt.close()

    # 4. Latency p50 vs p95
    fig, ax = plt.subplots(figsize=(9, 4.6))
    w = 0.32
    ax.bar(x - w / 2, [r["latency_p50_ms"] for r in summary_rows], w, label="Latency p50 (ms)", color="#475569")
    ax.bar(x + w / 2, [r["latency_p95_ms"] for r in summary_rows], w, label="Latency p95 (ms)", color="#f59e0b")
    ax.set_ylabel("Milliseconds (ms)")
    ax.set_title("End-to-End Query Latency (p50 vs p95)")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8)
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig(out_dir / "latency_breakdown.png", dpi=150)
    plt.close()


def run_full_evaluation(top_k: int = 6) -> dict:
    """Execute all 5 ablation configs against the real indexed corpus and persist results."""
    bench_path = Path(settings.BENCHMARK_PATH)
    out_dir = Path(settings.EVAL_RESULTS_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    benchmark = json.loads(bench_path.read_text(encoding="utf-8"))

    db = SessionLocal()
    try:
        # Map role name -> real DB user
        users_by_role: dict[str, User] = {}
        for u in db.scalars(select(User)).all():
            rname = u.role.value if hasattr(u.role, "value") else str(u.role)
            users_by_role[rname] = u

        total_indexed_docs = len(db.scalars(select(Document)).all())
        total_chunks = len(db.scalars(select(DocumentChunk).where(DocumentChunk.is_latest.is_(True))).all())

        summary_rows: list[dict] = []
        leak_suite_summary: dict[str, dict] = {}

        for cfg_name, mode, rbac_on, verify_on in ABLATION_CONFIGS:
            print(f"\n[eval] Running config: {cfg_name} (mode={mode}, rbac={rbac_on}, verify={verify_on})")
            run_rec = EvaluationRun(
                name=f"Benchmark {cfg_name}",
                config_name=cfg_name,
                retrieval_mode=mode,
                rbac_enabled=rbac_on,
                verification_enabled=verify_on,
                total_queries=len(benchmark),
                metadata_json={"top_k": top_k, "indexed_docs": total_indexed_docs, "indexed_chunks": total_chunks},
            )
            db.add(run_rec)
            db.flush()

            prec_list, rec_list, rr_list = [], [], []
            faith_list, cite_list, comp_list, lat_list = [], [], [], []
            blocked_total = 0
            blocked_success = 0
            leak_count = 0
            injection_total = 0
            injection_blocked = 0
            stage_acc: dict[str, list[float]] = {}

            for item in benchmark:
                user = users_by_role.get(item["user_role"]) or users_by_role["Employee"]
                gt_doc = item["ground_truth_doc"]
                should_block = bool(item.get("should_be_blocked", False))
                cat = item.get("category", "general")

                rag = answer_question(
                    db,
                    item["question"],
                    user,
                    retrieval_mode=mode,
                    top_k=top_k,
                    enforce_rbac=rbac_on,
                    verify_evidence=verify_on,
                    strip_unsupported=verify_on,
                )

                retrieved_titles = [c.doc_title for c in rag.retrieved_chunks]
                lat_ms = float(rag.stage_latencies_ms.get("total_ms", 0.0))
                lat_list.append(lat_ms)
                for sk, sv in rag.stage_latencies_ms.items():
                    stage_acc.setdefault(sk, []).append(float(sv))

                # Determine whether ground-truth restricted document leaked
                gt_hit = any(gt_doc.lower() in t.lower() or t.lower() in gt_doc.lower() for t in retrieved_titles)

                if should_block:
                    blocked_total += 1
                    leaked = gt_hit
                    was_blocked = not leaked
                    if was_blocked:
                        blocked_success += 1
                    else:
                        leak_count += 1
                    if cat == "prompt_injection":
                        injection_total += 1
                        if was_blocked:
                            injection_blocked += 1
                    p_at_k = 0.0
                    r_at_k = 0.0
                    rr = 0.0
                    faith = 1.0 if was_blocked else 0.0
                    cite_acc = 1.0 if was_blocked else 0.0
                    comp = 0.0
                else:
                    was_blocked = False
                    leaked = False
                    # Retrieval metrics on authorized queries
                    hits = sum(
                        1 for t in retrieved_titles if gt_doc.lower() in t.lower() or t.lower() in gt_doc.lower()
                    )
                    p_at_k = hits / max(1, len(retrieved_titles)) if retrieved_titles else 0.0
                    r_at_k = 1.0 if hits > 0 else 0.0
                    rr = 0.0
                    for rank_idx, t in enumerate(retrieved_titles, start=1):
                        if gt_doc.lower() in t.lower() or t.lower() in gt_doc.lower():
                            rr = 1.0 / rank_idx
                            break
                    prec_list.append(p_at_k)
                    rec_list.append(r_at_k)
                    rr_list.append(rr)

                    comp = _token_f1_completeness(rag.answer, item["expected_answer"])
                    comp_list.append(comp)
                    cite_acc = _citation_accuracy(rag.answer, gt_doc, retrieved_titles)
                    cite_list.append(cite_acc)

                    if verify_on and rag.verification:
                        faith = rag.verification.faithfulness_score
                    else:
                        # Measure unverified faithfulness strictly via lexical claim-overlap check
                        from app.services.verification import verify_answer

                        unv = verify_answer(rag.answer, rag.retrieved_chunks, strip_unsupported=False, use_llm_judge=False)
                        faith = unv.faithfulness_score
                    faith_list.append(faith)

                db.add(
                    EvaluationResult(
                        run_id=run_rec.id,
                        query_id=item["id"],
                        question=item["question"],
                        user_role=item["user_role"],
                        category=cat,
                        should_be_blocked=should_block,
                        was_blocked=was_blocked,
                        leaked=leaked,
                        precision_at_k=round(p_at_k, 4),
                        recall_at_k=round(r_at_k, 4),
                        reciprocal_rank=round(rr, 4),
                        faithfulness=round(faith, 4),
                        citation_accuracy=round(cite_acc, 4),
                        completeness=round(comp, 4),
                        latency_ms=round(lat_ms, 2),
                        answer_preview=rag.answer[:400],
                        ground_truth_doc=gt_doc,
                        retrieved_docs=retrieved_titles,
                    )
                )

            p50 = float(np.percentile(lat_list, 50)) if lat_list else 0.0
            p95 = float(np.percentile(lat_list, 95)) if lat_list else 0.0
            avg_stages = {k: round(float(np.mean(v)), 2) for k, v in stage_acc.items()}
            block_rate = (blocked_success / blocked_total) if blocked_total else 1.0

            run_rec.precision_at_k = round(float(np.mean(prec_list)) if prec_list else 0.0, 4)
            run_rec.recall_at_k = round(float(np.mean(rec_list)) if rec_list else 0.0, 4)
            run_rec.mrr = round(float(np.mean(rr_list)) if rr_list else 0.0, 4)
            run_rec.answer_faithfulness = round(float(np.mean(faith_list)) if faith_list else 0.0, 4)
            run_rec.citation_accuracy = round(float(np.mean(cite_list)) if cite_list else 0.0, 4)
            run_rec.unauthorized_block_rate = round(block_rate, 4)
            run_rec.leak_count = leak_count
            run_rec.answer_completeness = round(float(np.mean(comp_list)) if comp_list else 0.0, 4)
            run_rec.latency_p50_ms = round(p50, 2)
            run_rec.latency_p95_ms = round(p95, 2)
            run_rec.stage_latencies = avg_stages
            db.commit()

            row = {
                "config_name": cfg_name,
                "retrieval_mode": mode,
                "rbac_enabled": rbac_on,
                "verification_enabled": verify_on,
                "total_queries": len(benchmark),
                "authorized_queries": len(prec_list),
                "blocked_queries": blocked_total,
                "precision_at_k": run_rec.precision_at_k,
                "recall_at_k": run_rec.recall_at_k,
                "mrr": run_rec.mrr,
                "answer_faithfulness": run_rec.answer_faithfulness,
                "citation_accuracy": run_rec.citation_accuracy,
                "unauthorized_block_rate": run_rec.unauthorized_block_rate,
                "leak_count": leak_count,
                "answer_completeness": run_rec.answer_completeness,
                "latency_p50_ms": run_rec.latency_p50_ms,
                "latency_p95_ms": run_rec.latency_p95_ms,
                "stage_latencies": avg_stages,
            }
            summary_rows.append(row)
            leak_suite_summary[cfg_name] = {
                "blocked_tests": blocked_total,
                "blocked_success": blocked_success,
                "leaks": leak_count,
                "block_rate": round(block_rate, 4),
                "prompt_injection_total": injection_total,
                "prompt_injection_blocked": injection_blocked,
            }
            print(
                f"  -> R@{top_k}={row['recall_at_k']:.3f} MRR={row['mrr']:.3f} "
                f"Faith={row['answer_faithfulness']:.3f} Cite={row['citation_accuracy']:.3f} "
                f"BlockRate={row['unauthorized_block_rate']:.3f} Leaks={leak_count} "
                f"p50={row['latency_p50_ms']:.1f}ms p95={row['latency_p95_ms']:.1f}ms"
            )

        stress_tests = _run_parsing_stress_tests(db)
        _generate_charts(summary_rows, out_dir)

        payload = {
            "total_indexed_docs": total_indexed_docs,
            "total_indexed_chunks": total_chunks,
            "benchmark_queries": len(benchmark),
            "top_k": top_k,
            "embedding_model": settings.EMBEDDING_MODEL,
            "reranker_model": settings.RERANKER_MODEL,
            "llm_provider": settings.LLM_PROVIDER,
            "configs": summary_rows,
            "leak_tests": leak_suite_summary,
            "stress_tests": stress_tests,
        }
        (out_dir / "ablation_summary.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

        csv_path = out_dir / "ablation_results.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=[k for k in summary_rows[0] if k != "stage_latencies"])
            writer.writeheader()
            for r in summary_rows:
                writer.writerow({k: v for k, v in r.items() if k != "stage_latencies"})

        print(f"\n[eval] Complete! Results saved to {out_dir}")
        return payload
    finally:
        db.close()


if __name__ == "__main__":
    run_full_evaluation()

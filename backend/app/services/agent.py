"""Tool-calling AI agent orchestrator with human-in-the-loop approval gates."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rbac import can_user_access_document, can_user_approve
from app.models.document import Document
from app.models.user import User
from app.models.workflow import (
    AgentWorkflow,
    ApprovalRequest,
    StepStatusEnum,
    WorkflowStatusEnum,
    WorkflowStep,
)
from app.services.audit import record_audit_event
from app.services.automation import compare_versions, extract_structured_data, summarize_document
from app.services.retrieval import retrieve

HIGH_IMPACT_TOOLS = {"draft_report", "export_report", "send_email"}


def _build_plan(goal: str, document_ids: list[str] | None, json_schema: dict | None) -> list[dict]:
    """Generate a transparent multi-step agent plan from the user's goal."""
    g_low = goal.lower()
    steps: list[dict] = [
        {
            "step_order": 1,
            "tool_name": "search_docs",
            "description": f"Retrieve RBAC-authorized passages matching: '{goal[:120]}'",
            "requires_approval": False,
            "input_json": {"query": goal, "document_ids": document_ids or []},
        }
    ]
    order = 2
    if any(k in g_low for k in ("compare", "diff", "v1", "v2", "change", "version")):
        steps.append(
            {
                "step_order": order,
                "tool_name": "compare",
                "description": "Compare document versions to detect added, removed, and modified clauses.",
                "requires_approval": False,
                "input_json": {"document_ids": document_ids or []},
            }
        )
        order += 1
    if any(k in g_low for k in ("extract", "json", "schema", "table", "amount", "date", "parties")) or json_schema:
        steps.append(
            {
                "step_order": order,
                "tool_name": "extract",
                "description": "Extract structured JSON fields with inline document citations.",
                "requires_approval": False,
                "input_json": {
                    "schema": json_schema
                    or {
                        "type": "object",
                        "properties": {
                            "effective_date": {"type": "string"},
                            "amount": {"type": "string"},
                            "owner": {"type": "string"},
                            "key_terms": {"type": "array"},
                        },
                    }
                },
            }
        )
        order += 1
    steps.append(
        {
            "step_order": order,
            "tool_name": "summarize",
            "description": "Synthesize executive summary from authorized evidence with citations.",
            "requires_approval": False,
            "input_json": {"mode": "executive"},
        }
    )
    order += 1
    steps.append(
        {
            "step_order": order,
            "tool_name": "draft_report",
            "description": "High-impact action: finalize & publish shareable executive report (requires human approval).",
            "requires_approval": True,
            "input_json": {"format": "markdown_report", "goal": goal},
        }
    )
    return steps


def _execute_tool_step(db: Session, user: User, step: WorkflowStep, context: dict) -> dict:
    """Execute one non-blocked tool step safely under the user's RBAC identity."""
    tool = step.tool_name
    if tool == "search_docs":
        doc_uuids = [uuid.UUID(d) for d in step.input_json.get("document_ids", []) if d]
        res = retrieve(
            db,
            step.input_json.get("query", ""),
            user,
            mode="hybrid_rerank",
            top_k=6,
            enforce_rbac=True,
            doc_ids=doc_uuids or None,
        )
        context["retrieved_doc_ids"] = list(dict.fromkeys(str(c.document_id) for c in res.chunks))
        context["hits"] = [
            {
                "doc_title": c.doc_title,
                "page": c.page_number,
                "document_id": str(c.document_id),
                "snippet": c.content[:260],
                "score": round(c.final_score, 4),
            }
            for c in res.chunks
        ]
        return {
            "hit_count": len(res.chunks),
            "blocked_count": res.blocked_count,
            "hits": context["hits"],
        }

    if tool == "compare":
        doc_ids = step.input_json.get("document_ids") or context.get("retrieved_doc_ids", [])
        if len(doc_ids) >= 2:
            doc_a = db.get(Document, uuid.UUID(doc_ids[0]))
            doc_b = db.get(Document, uuid.UUID(doc_ids[1]))
            if doc_a and doc_b and can_user_access_document(user, doc_a) and can_user_access_document(user, doc_b):
                diff = compare_versions(db, doc_a, doc_a.current_version, doc_b, doc_b.current_version)
                context["compare"] = diff
                return {"summary": diff["summary"], "counts": diff["counts"]}
        elif len(doc_ids) == 1:
            doc_a = db.get(Document, uuid.UUID(doc_ids[0]))
            if doc_a and can_user_access_document(user, doc_a) and doc_a.current_version >= 2:
                diff = compare_versions(db, doc_a, doc_a.current_version - 1, doc_a, doc_a.current_version)
                context["compare"] = diff
                return {"summary": diff["summary"], "counts": diff["counts"]}
        return {"summary": "No multi-version document pair found in accessible scope; skipped diff.", "counts": {}}

    if tool == "extract":
        doc_ids = context.get("retrieved_doc_ids", [])
        if not doc_ids:
            return {"extracted_data": {}, "note": "No accessible documents found for extraction."}
        doc = db.get(Document, uuid.UUID(doc_ids[0]))
        if not doc or not can_user_access_document(user, doc):
            return {"extracted_data": {}, "note": "Access denied or document missing."}
        out = extract_structured_data(db, doc, step.input_json.get("schema", {}))
        context["extracted"] = out
        return {"document": doc.title, "extracted_data": out["extracted_data"], "citations": out["citations"]}

    if tool == "summarize":
        doc_ids = context.get("retrieved_doc_ids", [])
        if not doc_ids:
            return {"summary": "I could not find authorized documents to summarize."}
        doc = db.get(Document, uuid.UUID(doc_ids[0]))
        if not doc or not can_user_access_document(user, doc):
            return {"summary": "Access denied."}
        out = summarize_document(db, doc, mode=step.input_json.get("mode", "executive"))
        context["summary"] = out["summary"]
        return out

    if tool == "draft_report":
        hits = context.get("hits", [])
        report_lines = [
            "# Executive Workflow Report",
            f"**Goal:** {step.input_json.get('goal', '')}",
            "",
            "## Summary",
            context.get("summary") or "Evidence synthesized from authorized enterprise sources.",
        ]
        if context.get("compare"):
            report_lines.extend(["", "## Version Comparison", context["compare"].get("summary", "")])
        if context.get("extracted"):
            report_lines.extend(
                [
                    "",
                    "## Extracted Structured Fields",
                    *[f"- **{k}**: {v}" for k, v in context["extracted"].get("extracted_data", {}).items()],
                ]
            )
        if hits:
            report_lines.extend(
                [
                    "",
                    "## Sources Cited",
                    *[f"- [{h['doc_title']}, p. {h['page']}]" for h in hits[:6]],
                ]
            )
        return {"report_markdown": "\n".join(report_lines), "published": True}

    return {"note": f"Unknown tool '{tool}' skipped."}


def start_workflow(
    db: Session,
    user: User,
    *,
    title: str,
    goal: str,
    document_ids: list[str] | None = None,
    json_schema: dict | None = None,
) -> AgentWorkflow:
    """Create and advance an agent workflow until it completes or hits a human approval gate."""
    plan = _build_plan(goal, document_ids, json_schema)
    wf = AgentWorkflow(
        user_id=user.id,
        title=title.strip() or goal[:80],
        goal=goal,
        status=WorkflowStatusEnum.RUNNING,
        plan_json=plan,
    )
    db.add(wf)
    db.flush()

    steps: list[WorkflowStep] = []
    for p in plan:
        s = WorkflowStep(
            workflow_id=wf.id,
            step_order=p["step_order"],
            tool_name=p["tool_name"],
            description=p["description"],
            requires_approval=p["requires_approval"],
            input_json=p["input_json"],
            status=StepStatusEnum.PENDING,
        )
        db.add(s)
        steps.append(s)
    db.flush()

    context: dict = {}
    for step in steps:
        if step.requires_approval or step.tool_name in HIGH_IMPACT_TOOLS:
            step.status = StepStatusEnum.PENDING_APPROVAL
            wf.status = WorkflowStatusEnum.PENDING_APPROVAL
            approval = ApprovalRequest(
                workflow_id=wf.id,
                step_id=step.id,
                requested_by=user.id,
                action_summary=step.description,
                payload_preview={
                    "tool_name": step.tool_name,
                    "input": step.input_json,
                    "prior_summary": str(context.get("summary", ""))[:500],
                    "source_count": len(context.get("hits", [])),
                },
                status="Pending",
            )
            db.add(approval)
            wf.final_output = {"context": context, "paused_at_step": step.step_order}
            db.commit()
            db.refresh(wf)
            record_audit_event(
                db,
                action="workflow_pending_approval",
                user=user,
                resource_type="workflow",
                resource_id=str(wf.id),
                details={"step_order": step.step_order, "tool": step.tool_name},
            )
            return wf

        step.status = StepStatusEnum.RUNNING
        try:
            output = _execute_tool_step(db, user, step, context)
            step.output_json = output
            step.status = StepStatusEnum.COMPLETED
            step.completed_at = datetime.now(timezone.utc)
        except Exception as exc:
            step.status = StepStatusEnum.FAILED
            step.error_message = str(exc)
            wf.status = WorkflowStatusEnum.FAILED
            db.commit()
            db.refresh(wf)
            return wf

    wf.status = WorkflowStatusEnum.COMPLETED
    wf.final_output = context
    db.commit()
    db.refresh(wf)
    return wf


def decide_approval(
    db: Session,
    approver: User,
    approval_id: uuid.UUID,
    *,
    decision: str,  # Approved | Rejected
    comment: str | None = None,
) -> ApprovalRequest:
    """Approve or reject a paused workflow step (Admin/Manager only)."""
    if not can_user_approve(approver):
        raise PermissionError("Only Managers or Admins can decide approval requests.")

    approval = db.get(ApprovalRequest, approval_id)
    if not approval:
        raise ValueError("Approval request not found.")
    if approval.status != "Pending":
        raise ValueError(f"Approval request already decided ({approval.status}).")

    wf = db.get(AgentWorkflow, approval.workflow_id)
    step = db.get(WorkflowStep, approval.step_id)
    if not wf or not step:
        raise ValueError("Associated workflow or step not found.")

    approval.decided_by = approver.id
    approval.decision_comment = comment
    approval.decided_at = datetime.now(timezone.utc)

    if decision.lower() == "reject" or decision.lower() == "rejected":
        approval.status = "Rejected"
        step.status = StepStatusEnum.REJECTED
        step.completed_at = datetime.now(timezone.utc)
        wf.status = WorkflowStatusEnum.REJECTED
        db.commit()
        db.refresh(approval)
        record_audit_event(
            db,
            action="workflow_rejected",
            user=approver,
            resource_type="approval",
            resource_id=str(approval.id),
            details={"workflow_id": str(wf.id), "comment": comment or ""},
        )
        return approval

    # Approved -> execute paused step and any remaining steps
    approval.status = "Approved"
    step.status = StepStatusEnum.APPROVED
    owner = db.get(User, wf.user_id) or approver
    context = dict((wf.final_output or {}).get("context", {}))

    try:
        output = _execute_tool_step(db, owner, step, context)
        step.output_json = output
        step.status = StepStatusEnum.COMPLETED
        step.completed_at = datetime.now(timezone.utc)
        wf.final_output = {"report": output, "context": context}

        remaining = db.scalars(
            select(WorkflowStep)
            .where(WorkflowStep.workflow_id == wf.id, WorkflowStep.step_order > step.step_order)
            .order_by(WorkflowStep.step_order.asc())
        ).all()
        for rem in remaining:
            if rem.status == StepStatusEnum.PENDING:
                rem.output_json = _execute_tool_step(db, owner, rem, context)
                rem.status = StepStatusEnum.COMPLETED
                rem.completed_at = datetime.now(timezone.utc)

        wf.status = WorkflowStatusEnum.COMPLETED
    except Exception as exc:
        step.status = StepStatusEnum.FAILED
        step.error_message = str(exc)
        wf.status = WorkflowStatusEnum.FAILED

    db.commit()
    db.refresh(approval)
    record_audit_event(
        db,
        action="workflow_approved",
        user=approver,
        resource_type="approval",
        resource_id=str(approval.id),
        details={"workflow_id": str(wf.id), "comment": comment or ""},
    )
    return approval

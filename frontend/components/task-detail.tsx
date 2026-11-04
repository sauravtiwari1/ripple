"use client";
import { useState } from "react";
import { FileCheck2, LockKeyhole, UploadCloud } from "lucide-react";
import type { EventView, Task } from "./types";
export default function TaskDetail({
  task,
  event,
  busy,
  readOnly,
  onTransition,
  onUpload,
  onAnswer,
}: {
  task: Task;
  event: EventView;
  busy: boolean;
  readOnly: boolean;
  onTransition: (
    id: number,
    status: string,
    evidenceId?: number,
  ) => Promise<void>;
  onUpload: (file: File) => Promise<void>;
  onAnswer: () => void;
}) {
  const [evidenceId, setEvidenceId] = useState("");
  const closed = task.status === "COMPLETED" || task.status === "REJECTED";
  const documents = event.documents.filter(
    (d) => d.category === "evidence" && !d.restricted,
  );
  return (
    <>
      <span className="eyebrow">PERSISTENT WORKFLOW</span>
      <h2>{task.title}</h2>
      <span className={`task-status ${task.status.toLowerCase()}`}>
        {task.status.replaceAll("_", " ")}
      </span>
      <p className="modal-lead">{task.required_evidence}</p>
      <div className="source-card">
        <b>
          {task.office ? `${task.office} · ` : ""}prepared by{" "}
          {task.assigned_user_id || task.owner_role}
        </b>
        <p>
          {task.due_date
            ? `Due ${task.due_date}`
            : "No published lead time. Ask the office how much notice they need."}
        </p>
        <small>
          {task.task_type === "official"
            ? "The office decides. Attach their written approval to record it; RIPPLE never grants approval."
            : task.task_type === "question"
              ? "This closes when the office's written answer is recorded in Knowledge and verified by your advisor."
              : task.task_type === "internal_review"
                ? "Advisor acknowledgment records internal review only. It is not university authorization."
                : "Completing this records your work and its supporting file."}
        </small>
      </div>
      <h3>Prerequisites</h3>
      <div className="task-prerequisites">
        {task.dependencies.length ? (
          task.dependencies.map((id) => {
            const dependency = event.tasks.find((t) => t.id === id);
            return (
              <p key={id}>
                <FileCheck2 size={14} />
                {dependency?.title}
                <span>{dependency?.status.replaceAll("_", " ")}</span>
              </p>
            );
          })
        ) : (
          <p>No prerequisites. Confirm these facts in the intake pane.</p>
        )}
      </div>
      {(task.task_type === "preparation" || task.task_type === "official") &&
        !closed && (
          <>
            <h3>
              {task.task_type === "official"
                ? "The office's written approval"
                : "Supporting evidence"}
            </h3>
            <label className="evidence-upload">
              <UploadCloud size={19} />
              <span>
                Upload a private evidence PDF
                <small>8 MB maximum · synthetic documents only</small>
              </span>
              <input
                aria-label="Upload task evidence"
                type="file"
                accept="application/pdf"
                disabled={busy || readOnly}
                onChange={async (ev) => {
                  if (ev.target.files?.[0]) await onUpload(ev.target.files[0]);
                  ev.target.value = "";
                }}
              />
            </label>
            <label className="field">
              <span>Select an uploaded supporting file</span>
              <select
                aria-label="Task evidence document"
                value={evidenceId}
                disabled={busy || readOnly}
                onChange={(ev) => setEvidenceId(ev.target.value)}
              >
                <option value="">Choose evidence</option>
                {documents.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.filename}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
      {task.key !== "facts" && !closed && (
        <div className="task-detail-actions">
          <button
            className="button quiet"
            disabled={busy || readOnly || task.status === "IN_PROGRESS"}
            onClick={() => onTransition(task.id, "IN_PROGRESS")}
          >
            Start
          </button>
          {task.task_type === "official" || task.task_type === "question" ? (
            <>
              <button
                className="button quiet"
                disabled={
                  busy || readOnly || task.status === "AWAITING_EXTERNAL_REVIEW"
                }
                onClick={() =>
                  onTransition(task.id, "AWAITING_EXTERNAL_REVIEW")
                }
              >
                {task.task_type === "question"
                  ? "Mark question sent"
                  : "Mark request sent"}
              </button>
              {task.task_type === "question" ? (
                <button
                  className="button primary"
                  disabled={busy || readOnly}
                  onClick={onAnswer}
                >
                  Record the answer
                </button>
              ) : (
                <button
                  className="button primary"
                  disabled={busy || readOnly || !evidenceId}
                  onClick={() =>
                    onTransition(task.id, "COMPLETED", Number(evidenceId))
                  }
                >
                  <LockKeyhole size={12} />
                  Record office approval
                </button>
              )}
            </>
          ) : (
            <button
              className="button primary"
              disabled={
                busy ||
                readOnly ||
                (task.task_type === "preparation" && !evidenceId)
              }
              onClick={() =>
                onTransition(
                  task.id,
                  "COMPLETED",
                  evidenceId ? Number(evidenceId) : undefined,
                )
              }
            >
              {task.task_type === "internal_review"
                ? "Record internal review"
                : "Complete preparation"}
            </button>
          )}
        </div>
      )}
      <p className="tiny-note">
        The server checks role, organization, prerequisites, evidence access,
        and permitted state transitions on every action.
      </p>
    </>
  );
}

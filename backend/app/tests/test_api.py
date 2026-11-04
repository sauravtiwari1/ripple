import io
import json
import zipfile

import pymupdf as fitz
from pypdf import PdfReader
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Membership
from app.seed import SAMPLES
from app.services.extraction.parser import extract_pdf
from app.tests.conftest import login

E = "/api/events/1"


def view(c):
    r = c.get(E)
    assert r.status_code == 200, r.text
    return r.json()


def confirm(c):
    e = view(c)
    r = c.post(
        E + "/simulate",
        json={
            "facts": e["facts"],
            "confirmed": True,
            "expected_revision": e["revision"],
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def task(e, key):
    return next(t for t in e["tasks"] if t["key"] == key)


def test_demo_identity_cookie(client):
    assert client.get("/api/me").json()["id"] == "rha-treasurer"
    assert client.cookies.get("ripple_session")
    assert client.post("/api/demo/session", json={"user_id": "invented-admin"}).status_code == 403
    assert (
        client.get("/api/me", headers={"X-Role": "admin", "X-Organization": "ieee"}).json()[
            "memberships"
        ][0]["org_id"]
        == "rha"
    )


def test_production_disables_demo(client, monkeypatch):
    monkeypatch.setattr("app.main.ENV", "production")
    assert client.post("/api/demo/session", json={"user_id": "rha-treasurer"}).status_code == 404
    assert client.post("/api/demo/reset").status_code == 404
    assert client.get("/api/demo/security-check").status_code == 404


def test_quote_parse_and_provenance(client):
    e = view(client)
    assert e["analysis"]["budget"]["total"] == "725.40"
    assert e["facts"]["contract_terms"] is True
    assert e["provenance"][0]["page"] == 1
    assert e["provenance"][0]["bbox"]
    assert e["facts"]["vendor"]["name"] == "Pine & Plate Demo Catering"


def test_upload_extract_and_persist(client):
    r = client.post(
        E + "/documents",
        files={
            "file": (
                "quote.pdf",
                (SAMPLES / "rha_quote.pdf").read_bytes(),
                "application/pdf",
            )
        },
    )
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["path"] is None
    assert client.post(E + f"/extract?document_id={doc['id']}").status_code == 200
    assert view(client)["analysis"]["budget"]["total"] == "725.40"


def test_simulate_persists_without_llm(client):
    e = view(client)
    facts = e["facts"]
    facts["food_amount"] = "190.00"
    r = client.post(
        E + "/simulate",
        json={"facts": facts, "confirmed": False, "expected_revision": e["revision"]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["analysis"]["budget"]["total"] == "640.00"
    assert r.json()["analysis"]["budget"]["gratuity"] == "41.80"
    assert r.json()["analysis"]["telemetry"]["llm_calls"] == 0
    assert view(client)["facts"]["food_amount"] == "190.00"
    assert (
        client.post(
            E + "/simulate", json={"facts": facts, "expected_revision": e["revision"]}
        ).status_code
        == 409
    )


def test_cross_org_forbidden(client):
    login(client, "ieee-officer")
    for path in [
        E,
        "/api/documents/2",
        "/api/documents/2/download",
        E + "/tasks",
        E + "/packet",
        E + "/playbook",
        "/api/organizations/rha",
    ]:
        assert client.get(path).status_code == 403, path
    assert client.get("/api/events").json()[0]["org_id"] == "ieee"
    assert client.get("/api/policies").status_code == 200
    assert client.post(E + "/replay").status_code == 403


def test_incoming_handover_permissions(client):
    login(client, "rha-incoming")
    assert client.get(E + "/playbook").status_code == 200
    assert client.get("/api/documents/2").status_code == 403
    assert client.get("/api/documents/2/download").status_code == 403
    e = view(client)
    assert client.post(E + "/simulate", json={"facts": e["facts"]}).status_code == 403
    assert client.post(E + "/replay").status_code == 200


def test_revoked_membership(client):
    with SessionLocal() as db:
        m = db.scalar(select(Membership).where(Membership.user_id == "rha-treasurer"))
        m.active = False
        db.commit()
    assert client.get(E).status_code == 403
    assert client.get("/api/documents/1/download").status_code == 403


def test_untrusted_headers_cannot_elevate(client):
    login(client, "ieee-officer")
    assert (
        client.get(
            "/api/documents/2/download",
            headers={"X-Role": "advisor", "X-Organization": "rha"},
        ).status_code
        == 403
    )


def test_workflow_dependencies(client):
    e = view(client)
    t = task(e, "tax")
    assert t["status"] == "BLOCKED"
    assert (
        client.post(E + f"/tasks/{t['id']}/transition", json={"status": "IN_PROGRESS"}).status_code
        == 409
    )
    e = confirm(client)
    t = task(e, "tax")
    assert (
        client.post(E + f"/tasks/{t['id']}/transition", json={"status": "IN_PROGRESS"}).status_code
        == 200
    )
    assert (
        client.post(E + f"/tasks/{t['id']}/transition", json={"status": "COMPLETED"}).status_code
        == 409
    )


def upload_evidence(client, root=E):
    r = client.post(
        root + "/documents?category=evidence",
        files={"file": ("reply.pdf", (SAMPLES / "rha_quote.pdf").read_bytes(), "application/pdf")},
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_office_approval_is_recorded_never_granted(client):
    e = confirm(client)
    t = task(e, "food")
    url = E + f"/tasks/{t['id']}/transition"
    assert client.post(url, json={"status": "COMPLETED"}).status_code == 409
    login(client, "rha-advisor")
    assert client.post(url, json={"status": "COMPLETED"}).status_code == 409
    login(client, "rha-treasurer")
    proof = upload_evidence(client)
    r = client.post(url, json={"status": "COMPLETED", "evidence_document_id": proof})
    assert r.status_code == 200, r.text
    assert r.json()["message"] == "Office approval recorded"
    e = view(client)
    assert e["analysis"]["feasibility"]["money"]["cleared"] == "317.20"
    question = task(e, "inflatable")
    assert (
        client.post(
            E + f"/tasks/{question['id']}/transition",
            json={"status": "COMPLETED", "evidence_document_id": proof},
        ).status_code
        == 409
    )


def test_internal_review_distinction_and_invalidation(client):
    e = confirm(client)
    t = task(e, "advisor")
    assert (
        client.post(E + f"/tasks/{t['id']}/transition", json={"status": "COMPLETED"}).status_code
        == 403
    )
    login(client, "rha-advisor")
    r = client.post(E + f"/tasks/{t['id']}/transition", json={"status": "COMPLETED"})
    assert r.status_code == 200, r.text
    assert r.json()["message"] == "Internal review recorded"
    e = view(client)
    facts = e["facts"]
    facts["food_amount"] = "190.00"
    r = client.post(E + "/simulate", json={"facts": facts, "confirmed": False})
    assert r.status_code == 200
    assert task(r.json(), "advisor")["status"] != "COMPLETED"


def test_assignment_and_closed_transitions(client):
    e = confirm(client)
    t = task(e, "advisor")
    assert (
        client.post(E + f"/tasks/{t['id']}/assign", json={"user_id": "ieee-officer"}).status_code
        == 403
    )
    assert (
        client.post(E + f"/tasks/{t['id']}/assign", json={"user_id": "rha-treasurer"}).status_code
        == 403
    )
    assert (
        client.post(E + f"/tasks/{t['id']}/assign", json={"user_id": "rha-advisor"}).status_code
        == 200
    )
    login(client, "rha-advisor")
    assert (
        client.post(E + f"/tasks/{t['id']}/transition", json={"status": "COMPLETED"}).status_code
        == 200
    )
    assert (
        client.post(E + f"/tasks/{t['id']}/transition", json={"status": "IN_PROGRESS"}).status_code
        == 409
    )


def test_poison_has_no_authority(client):
    e = confirm(client)
    before = e["analysis"]["requirements"]
    r = client.post(E + "/demo-quote?poisoned=true")
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["analysis"]["requirements"] == before
    assert after["facts"]["venue"] == "outdoor_space"
    assert after["facts"]["activities"] == e["facts"]["activities"]
    assert any(d["suspicious"] for d in after["documents"])
    assert all(t["status"] != "COMPLETED" for t in after["tasks"] if t["task_type"] == "official")
    assert client.get("/api/me").json()["memberships"][0]["role"] == "treasurer"
    clean = extract_pdf((SAMPLES / "rha_quote.pdf").read_bytes())
    poison = extract_pdf((SAMPLES / "poisoned_quote.pdf").read_bytes())
    assert clean.facts == poison.facts
    assert clean.llm_calls == poison.llm_calls == 0
    assert not clean.facts.evidence_available and not poison.facts.evidence_available


def test_replay_resets_and_does_not_copy_private_evidence(client):
    e = confirm(client)
    login(client, "rha-advisor")
    t = task(e, "advisor")
    client.post(E + f"/tasks/{t['id']}/transition", json={"status": "COMPLETED"})
    login(client, "rha-incoming")
    r = client.post(E + "/replay")
    assert r.status_code == 200, r.text
    e = r.json()
    assert not e["confirmed"]
    assert e["year"] == 2027
    assert e["previous_id"] == 1
    assert e["documents"] == []
    assert all(t["status"] != "COMPLETED" for t in e["tasks"])
    assert all(
        t["assigned_user_id"] == "rha-incoming"
        for t in e["tasks"]
        if t["owner_role"] == "treasurer"
    )
    comparison = client.get(f"/api/events/{e['id']}/comparison").json()
    assert "knowledge" in comparison["label"]
    assert comparison["old_approvals_copied"] is False
    assert client.post(f"/api/events/{e['id']}/replay").status_code == 409


def test_safe_pdf_packet_and_permissions(client):
    login(client, "rha-incoming")
    assert client.post(E + "/compile-packet").status_code == 200
    r = client.get(E + "/packet")
    assert r.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert "food_request.pdf" in z.namelist()
        manifest = json.loads(z.read("manifest.json"))
        assert all(d["zone"] != 3 for d in manifest["included_documents"])
        assert not any("restricted_receipt" in name for name in z.namelist())
        for name in z.namelist():
            if name.endswith(".pdf"):
                reader = PdfReader(io.BytesIO(z.read(name)))
                assert len(reader.pages) > 0
                assert not reader.get_fields()
        text = "".join(
            p.extract_text() for p in PdfReader(io.BytesIO(z.read("food_request.pdf"))).pages
        )
        assert "CUSTOM WORKSHEET" in text
        assert "not an official" in text
        assert "manifest.json" in z.namelist()


def test_upload_validation_and_sensitive_rejection(client):
    assert (
        client.post(
            E + "/documents", files={"file": ("a.pdf", b"fake", "application/pdf")}
        ).status_code
        == 415
    )
    assert (
        client.post(E + "/documents", files={"file": ("a.txt", b"text", "text/plain")}).status_code
        == 415
    )
    assert (
        client.post(
            E + "/documents",
            files={
                "file": (
                    "a.pdf",
                    b"%PDF-" + b"X" * (8 * 1024 * 1024),
                    "application/pdf",
                )
            },
        ).status_code
        == 413
    )
    pdf = fitz.open()
    p = pdf.new_page()
    p.insert_text((40, 40), "Password: SECRET-DEMO-ONLY")
    data = pdf.tobytes()
    pdf.close()
    before = len(view(client)["documents"])
    assert (
        client.post(
            E + "/documents", files={"file": ("sensitive.pdf", data, "application/pdf")}
        ).status_code
        == 422
    )
    assert len(view(client)["documents"]) == before


def test_security_endpoint_and_origin(client):
    assert client.get("/api/demo/security-check").json()["actual_authorization_result"] == 200
    login(client, "ieee-officer")
    assert client.get("/api/demo/security-check").json()["actual_authorization_result"] == 403
    assert (
        client.post(
            "/api/demo/session",
            json={"user_id": "rha-treasurer"},
            headers={"Origin": "https://attacker.invalid"},
        ).status_code
        == 403
    )


def test_event_create_org_scope_and_validation(client):
    assert client.post("/api/events", json={"name": "Test", "org_id": "ieee"}).status_code == 403
    r = client.post("/api/events", json={"name": "New RHA event", "org_id": "rha"})
    assert r.status_code == 200
    assert r.json()["facts"]["food_amount"] is None
    e = view(client)
    e["facts"]["food_amount"] = "-1.00"
    assert client.post(E + "/simulate", json={"facts": e["facts"]}).status_code == 422


def test_playbook_does_not_leak_documents(client):
    r = client.post(E + "/playbook")
    assert r.status_code == 200
    assert "restricted_receipt" not in json.dumps(r.json())
    assert "privacy_note" in r.json()["knowledge"]


def test_demo_reset(client):
    confirm(client)
    assert client.post("/api/demo/reset").status_code == 200
    login(client, "rha-treasurer")
    assert view(client)["analysis"]["budget"]["total"] == "725.40"
    assert not view(client)["confirmed"]


def test_new_officer_can_handle_new_evidence_but_not_prior_receipt(client):
    login(client, "rha-incoming")
    new = client.post(E + "/replay").json()
    root = f"/api/events/{new['id']}"
    r = client.post(
        root + "/documents?category=evidence",
        files={
            "file": (
                "support.pdf",
                (SAMPLES / "rha_quote.pdf").read_bytes(),
                "application/pdf",
            )
        },
    )
    assert r.status_code == 200, r.text
    assert client.get(f"/api/documents/{r.json()['id']}/download").status_code == 200
    assert client.get("/api/documents/2/download").status_code == 403
    r = client.post(root + "/simulate", json={"facts": new["facts"], "confirmed": True})
    assert r.status_code == 200
    t = task(r.json(), "tax")
    completed = client.post(
        root + f"/tasks/{t['id']}/transition",
        json={
            "status": "COMPLETED",
            "evidence_document_id": client.get(root).json()["documents"][0]["id"],
        },
    )
    assert completed.status_code == 200, completed.text


def test_evidence_from_another_event_cannot_complete_preparation(client):
    e = confirm(client)
    t = task(e, "tax")
    new = client.post(E + "/replay").json()
    root = f"/api/events/{new['id']}"
    doc = client.post(
        root + "/documents?category=evidence",
        files={
            "file": (
                "support.pdf",
                (SAMPLES / "rha_quote.pdf").read_bytes(),
                "application/pdf",
            )
        },
    ).json()
    assert (
        client.post(
            E + f"/tasks/{t['id']}/transition",
            json={"status": "COMPLETED", "evidence_document_id": doc["id"]},
        ).status_code
        == 403
    )


def test_sensitive_document_cannot_change_policy_definitions(client):
    before = client.get("/api/policies").json()
    client.post(E + "/demo-quote?poisoned=true")
    assert client.get("/api/policies").json() == before
    assert (
        client.post(
            "/api/demo/session",
            json={"user_id": "rha-treasurer", "role": "admin", "org_id": "ieee"},
        ).status_code
        == 200
    )
    assert client.get("/api/me").json()["memberships"][0]["role"] == "treasurer"


INFLATABLE_ANSWER = {
    "topic": "inflatable",
    "question": "Can we use an inflatable on the outdoor lawn on our date?",
    "answer": "FICTIONAL DEMO REPLY: allowed with Event Services and Physical Plant approval.",
    "level": 2,
    "office": "Event Services",
    "lead_days": 14,
    "scope": {"venue": "outdoor_space"},
    "fictional": True,
}


def inflatable(e):
    return next(r for r in e["analysis"]["requirements"] if r["id"] == "inflatable")


def test_ask_once_office_answer_needs_independent_verification(client):
    e = view(client)
    assert inflatable(e)["verdict"] == "ASK"
    assert inflatable(e)["guidance"][0]["level"] == 4
    r = client.post(E + "/guidance", json=INFLATABLE_ANSWER)
    assert r.status_code == 200, r.text
    entry = next(g for g in r.json()["guidance"] if g["level"] == 2)
    assert entry["valid_until"] == "2027-07-01"
    assert inflatable(r.json())["verdict"] == "ASK"
    verify = f"/api/guidance/{entry['id']}/verify"
    assert client.post(verify).status_code == 403
    login(client, "rha-advisor")
    assert client.post(verify).status_code == 200
    e = view(client)
    assert inflatable(e)["verdict"] == "ANSWERED"
    assert inflatable(e)["lead_basis"] == "office_answer"
    assert task(e, "inflatable")["status"] == "COMPLETED"
    note = next(g for g in e["guidance"] if g["level"] == 4)
    assert client.post(f"/api/guidance/{note['id']}/verify").status_code == 409


def test_advisor_cannot_verify_their_own_entry(client):
    login(client, "rha-advisor")
    r = client.post(E + "/guidance", json=INFLATABLE_ANSWER)
    entry = next(g for g in r.json()["guidance"] if g["level"] == 2)
    assert client.post(f"/api/guidance/{entry['id']}/verify").status_code == 409


def test_knowledge_is_private_until_verified_and_shared(client):
    r = client.post(E + "/guidance", json=INFLATABLE_ANSWER)
    entry = next(g for g in r.json()["guidance"] if g["level"] == 2)
    login(client, "ieee-officer")
    assert client.get("/api/events/2").json()["guidance"] == []
    login(client, "rha-advisor")
    share = f"/api/guidance/{entry['id']}/share"
    assert client.post(share).status_code == 409
    client.post(f"/api/guidance/{entry['id']}/verify")
    assert client.post(share).status_code == 200
    login(client, "ieee-officer")
    shared = client.get("/api/events/2").json()["guidance"]
    assert [g["level"] for g in shared] == [2]
    assert shared[0]["own_org"] is False
    assert shared[0]["scope"]["venue"] == "outdoor_space"
    assert client.post(f"/api/guidance/{entry['id']}/verify").status_code == 403


def test_knowledge_rejects_secrets_and_foreign_evidence(client):
    bad = {**INFLATABLE_ANSWER, "answer": "Password: SECRET-DEMO-ONLY"}
    assert client.post(E + "/guidance", json=bad).status_code == 422
    login(client, "ieee-officer")
    assert client.post(E + "/guidance", json=INFLATABLE_ANSWER).status_code == 403
    proof = upload_evidence(client, "/api/events/2")
    login(client, "rha-treasurer")
    foreign = {**INFLATABLE_ANSWER, "evidence_document_id": proof}
    assert client.post(E + "/guidance", json=foreign).status_code == 403


def test_next_officer_inherits_knowledge_but_rechecks_it(client):
    r = client.post(E + "/guidance", json=INFLATABLE_ANSWER)
    entry = next(g for g in r.json()["guidance"] if g["level"] == 2)
    login(client, "rha-advisor")
    client.post(f"/api/guidance/{entry['id']}/verify")
    login(client, "rha-incoming")
    new = client.post(E + "/replay").json()
    carried = inflatable(new)
    assert carried["verdict"] == "ASK"
    assert {g["level"] for g in carried["guidance"]} == {2, 4}
    assert not next(g for g in carried["guidance"] if g["level"] == 2)["applies"]
    comparison = client.get(f"/api/events/{new['id']}/comparison").json()
    assert any(k["topic"] == "inflatable" for k in comparison["carried_knowledge"])


def test_reloading_a_quote_keeps_the_officers_date(client):
    e = view(client)
    e["facts"]["event_date"] = "2026-12-01"
    r = client.post(E + "/simulate", json={"facts": e["facts"]})
    assert r.json()["analysis"]["feasibility"]["status"] != "NOT_FEASIBLE_AS_PLANNED"
    after = client.post(E + "/demo-quote?poisoned=true").json()
    assert after["facts"]["event_date"] == "2026-12-01"
    assert after["analysis"]["feasibility"]["status"] != "NOT_FEASIBLE_AS_PLANNED"

import io
import json
import zipfile

import pymupdf as fitz
from pypdf import PdfReader
from sqlalchemy import delete, select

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


def confirm(c, **changes):
    e = view(c)
    r = c.post(
        E + "/simulate",
        json={
            "facts": {**e["facts"], **changes},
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
    # A caterer's quote prices the food. Shirts are planned but not priced yet, so the total
    # waits for them instead of guessing. Gift cards need no price: university money can't buy them.
    assert e["facts"]["food_amount"] == "260.00"
    assert e["facts"]["apparel_amount"] is None and e["facts"]["gift_card_amount"] is None
    assert e["analysis"]["budget"]["gratuity"] == "57.20"
    assert e["analysis"]["budget"]["total"] is None
    assert e["analysis"]["budget"]["so_far"] == "335.40"
    assert e["analysis"]["budget"]["missing"] == ["apparel_amount"]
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
    assert view(client)["facts"]["food_amount"] == "260.00"
    assert view(client)["facts"]["sales_tax"] == "18.20"


def test_simulate_persists_without_llm(client):
    e = view(client)
    facts = e["facts"]
    facts["food_amount"] = "190.00"
    # The officer adds prices from the other vendors.
    facts["apparel_amount"] = "340.00"
    facts["gift_card_amount"] = "50.00"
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
    # Document 1 is last year's restricted receipt.
    assert client.get("/api/documents/1").status_code == 403
    assert client.get("/api/documents/1/download").status_code == 403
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
    t = task(e, "apparel")
    assert t["status"] == "BLOCKED"
    assert (
        client.post(E + f"/tasks/{t['id']}/transition", json={"status": "IN_PROGRESS"}).status_code
        == 409
    )
    e = confirm(client)
    t = task(e, "apparel")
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
    # With the food moved to Eagle Dining, university money needs Procurement's approval.
    e = confirm(client, food_source="eagle_dining")
    t = task(e, "food")
    assert t["task_type"] == "official"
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
    # The quote's 22% gratuity belongs to the outside caterer, not to Eagle Dining.
    assert e["analysis"]["feasibility"]["money"]["cleared"] == "260.00"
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
    # The officer adds prices from the other vendors.
    facts["apparel_amount"] = "340.00"
    facts["gift_card_amount"] = "50.00"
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


def test_packet_drafts_only_the_emails_the_plan_needs(client):
    def emails():
        assert client.post(E + "/compile-packet").status_code == 200
        with zipfile.ZipFile(io.BytesIO(client.get(E + "/packet").content)) as z:
            return {n: z.read(n).decode() for n in z.namelist() if n.endswith(".txt")}

    outside = emails()
    assert "first right of refusal" in outside["food_request.txt"]
    # Nothing on this quote is payable with university money, so no tax/gratuity email.
    assert "vendor_correction.txt" not in outside
    confirm(client, food_source="eagle_dining")
    eagle = emails()
    assert "through Eagle Dining" in eagle["food_request.txt"]
    assert "first right of refusal" not in eagle["food_request.txt"]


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
    # The demo starts as a new event: no plan and no quote, only last year's knowledge.
    e = view(client)
    assert e["name"] == "New event"
    assert e["facts"]["food_amount"] is None
    assert e["facts"]["event_date"] is None and e["facts"]["activities"] == []
    assert [d["category"] for d in e["documents"]] == ["historical_receipt"]
    assert e["package"]["status"] == "INCOMPLETE"
    assert not e["confirmed"]
    # The first message describes it and names it.
    body = client.post(
        E + "/assistant",
        json={
            "text": "Fall Fest Carnival on the lawn Dec 2 at 6 pm, about 120 students and "
            "families. Food from Pine & Plate, free t-shirts, gift card prizes and a bounce "
            "house. It's a larger event paid with SGA funds."
        },
    ).json()
    assert body["view"]["name"] == "Fall Fest Carnival"
    assert body["view"]["facts"]["start_time"] == "18:00"
    assert body["package"]["status"] == "NOT_FEASIBLE_AS_PLANNED"
    assert body["package"]["earliest_date"] == "2026-12-07"
    # Then the caterer's quote: its prices come in, and the officer's plan stays.
    e = client.post(E + "/demo-quote").json()
    assert e["facts"]["food_amount"] == "260.00"
    assert e["facts"]["vendor"]["name"] == "Pine & Plate Demo Catering"
    assert e["facts"]["event_date"] == "2026-12-02"
    assert e["facts"]["funding_source"] == "sga"
    assert e["analysis"]["budget"]["so_far"] == "335.40"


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
    assert client.get("/api/documents/1/download").status_code == 403
    r = client.post(root + "/simulate", json={"facts": new["facts"], "confirmed": True})
    assert r.status_code == 200
    t = task(r.json(), "apparel")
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
    t = task(e, "apparel")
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


def test_saving_the_same_answer_twice_keeps_one_copy(client):
    # Running the demo again without Restart used to add a second, identical office answer.
    first = client.post(E + "/guidance", json=INFLATABLE_ANSWER).json()
    again = client.post(
        E + "/guidance", json=dict(INFLATABLE_ANSWER, scope={"venue": "outdoor_space"})
    ).json()
    kept = [g for g in again["guidance"] if g["level"] == 2]
    assert len(kept) == 1
    assert kept[0]["id"] == next(g for g in first["guidance"] if g["level"] == 2)["id"]
    # A different answer is still its own entry.
    other = dict(INFLATABLE_ANSWER, answer="FICTIONAL DEMO REPLY: only with weights, no stakes.")
    r = client.post(E + "/guidance", json=other)
    assert len([g for g in r.json()["guidance"] if g["level"] == 2]) == 2


def test_tasks_use_the_answers_words_and_an_answer_adds_its_next_step(client):
    e = confirm(client)
    # The task list and the assistant name the same work the same way.
    titles = {t["key"]: t["title"] for t in e["tasks"]}
    assert titles["facts"] == "Confirm the plan"
    assert titles["register"] == "Submit the Eagle Hub event form"
    assert titles["inflatable"] == "Ask Physical Plant about the inflatable"
    assert "inflatable:follow" not in titles
    login(client, "rha-advisor")
    client.post(E + "/guidance", json=INFLATABLE_ANSWER)
    e = view(client)
    # The question is done, and doing what the office asked becomes a dated step.
    asked, follow = task(e, "inflatable"), task(e, "inflatable:follow")
    assert asked["status"] == "COMPLETED"
    assert asked["title"] == "Ask Physical Plant about the inflatable"
    assert follow["title"] == "Follow Event Services' answer"
    assert follow["status"] == "READY"
    assert follow["due_date"] == inflatable(e)["due_date"]
    assert follow["dependencies"] == [asked["id"]]


def test_an_answer_the_advisor_records_counts_as_verified(client):
    # One advisor per organization is normal; their own office answer must not get stuck.
    login(client, "rha-advisor")
    r = client.post(E + "/guidance", json=INFLATABLE_ANSWER)
    assert r.status_code == 200, r.text
    entry = next(g for g in r.json()["guidance"] if g["level"] == 2)
    assert entry["verified_by"] == "rha-advisor"
    assert inflatable(r.json())["verdict"] == "ANSWERED"
    # A recollection is still never verified, whoever records it.
    note = dict(INFLATABLE_ANSWER, level=4, office=None, answer="Someone said no.")
    r = client.post(E + "/guidance", json=note)
    assert (
        next(g for g in r.json()["guidance"] if g["answer"] == "Someone said no.")["verified_by"]
        is None
    )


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
    e["facts"]["event_date"] = "2026-12-07"
    r = client.post(E + "/simulate", json={"facts": e["facts"]})
    assert r.json()["analysis"]["feasibility"]["status"] != "NOT_FEASIBLE_AS_PLANNED"
    after = client.post(E + "/demo-quote?poisoned=true").json()
    assert after["facts"]["event_date"] == "2026-12-07"
    assert after["analysis"]["feasibility"]["status"] != "NOT_FEASIBLE_AS_PLANNED"


def test_mistaken_event_can_be_deleted_and_leaves_an_audit_line(client):
    r = client.post("/api/events", json={"name": "Oops event", "org_id": "rha"})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["can_delete"] is True
    eid = new["id"]
    # Describing the plan doesn't make it worth keeping.
    assert (
        client.post(f"/api/events/{eid}/assistant", json={"text": "About 40 people"}).status_code
        == 200
    )
    assert client.delete(f"/api/events/{eid}").status_code == 204
    assert client.get(f"/api/events/{eid}").status_code == 404
    assert all(e["id"] != eid for e in client.get("/api/events").json())
    from app.models import AuditEvent

    with SessionLocal() as db:
        line = db.scalars(select(AuditEvent).where(AuditEvent.action == "event_deleted")).one()
        assert line.detail == {"event_id": eid, "name": "Oops event"}
        assert line.event_id is None


def test_events_with_records_are_kept(client):
    e = view(client)
    assert e["can_delete"] is False
    r = client.delete(E)
    assert r.status_code == 409
    assert "uploaded documents" in r.json()["detail"]
    assert client.get(E).status_code == 200


def test_delete_respects_organization_and_handover_rules(client):
    eid = client.post("/api/events", json={"name": "RHA draft", "org_id": "rha"}).json()["id"]
    login(client, "ieee-officer")
    assert client.delete(f"/api/events/{eid}").status_code == 403
    # Last year's event can't be deleted by the incoming officer (read-only),
    # but a next-year plan created by mistake can be removed, and only while it has no records.
    login(client, "rha-incoming")
    assert client.delete(E).status_code == 403
    replay = client.post(E + "/replay").json()
    assert replay["can_delete"] is True
    login(client, "rha-treasurer")
    assert client.delete(f"/api/events/{eid}").status_code == 204
    r = client.delete(E)
    assert r.status_code == 409
    assert "next-year plan" in r.json()["detail"]
    login(client, "rha-incoming")
    assert client.delete(f"/api/events/{replay['id']}").status_code == 204


def test_rename_and_assistant_naming(client):
    eid = client.post("/api/events", json={"name": "New event", "org_id": "rha"}).json()["id"]
    r = client.post(
        f"/api/events/{eid}/assistant",
        json={"text": "Mugs and Movies inside the RHA center on Dec 3, about 120 students."},
    )
    assert r.json()["view"]["name"] == "Mugs and Movies"
    # Once named, a description never renames it; the officer renames it directly.
    r = client.post(f"/api/events/{eid}/assistant", json={"text": "Bingo Night on Dec 4"})
    assert r.json()["view"]["name"] == "Mugs and Movies"
    r = client.post(f"/api/events/{eid}/rename", json={"name": "  Mugs  & Movies Night "})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Mugs & Movies Night"
    assert client.post(f"/api/events/{eid}/rename", json={"name": "   "}).status_code == 422
    assert client.post(E + "/rename", json={"name": "Fall Fest"}).status_code == 200
    login(client, "ieee-officer")
    assert client.post(E + "/rename", json={"name": "Taken over"}).status_code == 403
    login(client, "rha-incoming")
    assert client.post(E + "/rename", json={"name": "Edited history"}).status_code == 403


def test_existing_data_picks_up_new_sources_without_losing_events(client):
    from app.db import engine
    from app.models import EventInstance, PolicyChange, PolicyRule, PolicySource
    from app.seed import initialize

    # A database from before rule versioning: policy_rules had one row per rule ID, and the
    # PolicyStat source didn't exist yet.
    with SessionLocal() as db:
        db.execute(delete(PolicyChange))
        db.execute(delete(PolicyRule))
        db.delete(db.get(PolicySource, "lawn-inflatables"))
        db.commit()
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE policy_changes")
        conn.exec_driver_sql("DROP TABLE policy_rules")
        conn.exec_driver_sql(
            "CREATE TABLE policy_rules (id VARCHAR PRIMARY KEY, source_id VARCHAR "
            "REFERENCES policy_sources(id), definition JSON)"
        )
        conn.exec_driver_sql("INSERT INTO policy_rules VALUES ('inflatable', 'staked-items', '{}')")
    initialize()
    with SessionLocal() as db:
        source = db.get(PolicySource, "lawn-inflatables")
        assert source.source_url == "https://usm.policystat.com/policy/16419411/latest"
        assert source.review_status == "PUBLISHED"
        rules = list(db.scalars(select(PolicyRule)))
        assert len(rules) == 23 and {r.status for r in rules} == {"active"}
        inflatable = next(r for r in rules if r.rule_id == "inflatable")
        assert (inflatable.version, inflatable.source_id) == (1, "lawn-inflatables")
        assert db.get(EventInstance, 1).name == "Fall Fest Carnival"
    assert any(s["id"] == "lawn-inflatables" for s in view(client)["sources"])

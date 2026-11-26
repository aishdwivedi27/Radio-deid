"""Records list, detail with the consistency badge, preview and downloads over the API (SPEC §3.2, §5.1,
§5.2, §5.4). TR-REV-01, TR-QA-02, TR-WDR-03, TR-REL-NF-01; criteria 2, 4; T10 (list side).

The list shows the latest finalised version of each record (pending ones never), 50 per page, withdrawn
hidden unless asked for; the badge re-runs C1-C8 on ``output/records/<rid>`` at request time, so a file
changed after finalisation turns it red; downloads are the output files byte for byte up to the last
acknowledged append, and the JSON downloads parse to the JSONL rows.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.records import browse
from app.services.records.withdraw import add_flags
from tests.deid.helpers import write_study
from tests.deid.test_phi_leak_core import PLANTED, _leaks
from tests.review.conftest import Site, approve, pending_ids, start_job
from tests.services.conftest import add_image

FILES = [f"{k}.{x}" for k in ("records", "images", "withdrawals") for x in ("csv", "jsonl")]


def _study(site: Site, name: str, n: int = 1, **kw: object) -> Path:
    folder = site.inbox / name / "s"
    write_study(folder, n=n, patient_id=f"DEMO-L-{name}", accession=f"ACC-L-{name}", name="Rao^Kiran", **kw)
    return folder


def _finalise_all(site: Site) -> list[str]:
    ids = pending_ids(site)
    for rid in ids:
        r = approve(site.clients["reviewer"], rid)
        assert r.status_code == 200, r.text
    return ids


def _three(site: Site) -> dict[str, str]:
    """Three finalised records; ``a`` is then re-sent with a new image (v2 finalised) and ``c`` with one
    more image that stays pending (v2 awaiting review)."""
    folders = {n: _study(site, n) for n in "abc"}
    by_name = {}
    for n in "abc":
        start_job(site, folders[n].parent)
        [by_name[n]] = _finalise_all(site)
    for n in "ac":
        new = site.inbox / f"{n}2" / "s"
        new.mkdir(parents=True)
        add_image(folders[n], 5, prefix="NEW")
        (folders[n] / "NEW0005").rename(new / "NEW0005")
        start_job(site, new.parent)
        if n == "a":
            _finalise_all(site)
    return by_name


def test_list_shows_latest_finalised_versions(site: Site) -> None:
    ids = _three(site)
    view = site.clients["auditor"]  # read-only roles see the list too
    body = view.get("/api/records").json()
    assert body["total"] == 3 and body["per_page"] == 50 and body["page"] == 1 and body["pages"] == 1
    got = {i["record_id"]: i for i in body["items"]}
    assert set(got) == set(ids.values())
    assert got[ids["a"]]["version"] == 2 and got[ids["a"]]["n_images"] == 2
    assert got[ids["c"]]["version"] == 1 and got[ids["c"]]["n_images"] == 1  # v2 still pending: not listed
    assert got[ids["b"]]["version"] == 1
    cols = {"preview", "record_id", "patient_code", "modalities", "body_part", "n_images", "report_present"}
    assert cols <= set(got[ids["b"]])  # SPEC §5.4 columns
    stamps = [i["finalised_at"] for i in body["items"]]
    assert stamps == sorted(stamps, reverse=True)  # newest finalisation first
    one = view.get("/api/records", params={"q": ids["b"][:9].lower()}).json()
    assert [i["record_id"] for i in one["items"]] == [ids["b"]]
    pc = got[ids["c"]]["patient_code"]
    assert [i["record_id"] for i in view.get("/api/records", params={"q": pc}).json()["items"]] == [ids["c"]]
    assert view.get("/api/records", params={"modality": "MR"}).json()["total"] == 0
    assert view.get("/api/records", params={"has_report": True}).json()["total"] == 0
    assert view.get("/api/records", params={"page": 2}).json()["items"] == []
    assert view.get("/api/records", params={"page": 0}).status_code == 422
    d = view.get(f"/api/records/{ids['a']}").json()
    assert [v["version"] for v in d["versions"]] == [1, 2] and len(d["images"]) == 2
    assert d["badge"]["status"] == "green", d["badge"]
    assert view.get(f"/api/records/{ids['a']}/preview.png").content[:8] == b"\x89PNG\r\n\x1a\n"
    assert view.get("/api/records/S000000000000").status_code == 404


def test_paging(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    for n in "abc":
        start_job(site, _study(site, n).parent)
    _finalise_all(site)
    assert browse.PAGE_SIZE == 50
    monkeypatch.setattr(browse, "PAGE_SIZE", 2)
    view = site.clients["operator"]
    p1, p2 = (view.get("/api/records", params={"page": p}).json() for p in (1, 2))
    assert (len(p1["items"]), len(p2["items"]), p1["pages"]) == (2, 1, 2)
    assert not {i["record_id"] for i in p1["items"]} & {i["record_id"] for i in p2["items"]}


def test_withdrawn_hidden_by_default(site: Site) -> None:  # T10 list side, TR-WDR-03
    for n in "ab":
        start_job(site, _study(site, n).parent)
    a, b = _finalise_all(site)
    view = site.clients["reviewer"]
    pc = view.get(f"/api/records/{a}").json()["patient_code"]
    assert add_flags(site.ctx, "OPT_OUT", [(pc, None, None)], "u_custodian").withdrawn == [a]
    assert [i["record_id"] for i in view.get("/api/records").json()["items"]] == [b]
    both = view.get("/api/records", params={"withdrawn": True}).json()["items"]
    assert {i["record_id"]: i["withdrawn"] for i in both} == {a: True, b: False}
    d = view.get(f"/api/records/{a}").json()
    assert d["state"] == "withdrawn" and d["badge"]["status"] == "withdrawn" and d["record_json"] is None
    assert view.get(f"/api/records/{a}/preview.png").status_code == 404
    w = view.get("/api/downloads/withdrawals.json").json()
    assert [(x["record_id"], x["reason"]) for x in w] == [(a, "OPT_OUT")]


def test_badge_turns_red_when_a_file_is_tampered(site: Site) -> None:  # TR-QA-02, criterion 2
    start_job(site, _study(site, "t", n=2).parent)
    [rid] = _finalise_all(site)
    view = site.clients["reviewer"]
    d = view.get(f"/api/records/{rid}").json()
    assert d["badge"]["status"] == "green" and set(d["badge"]["checks"].values()) == {"pass"}
    assert d["record_json"]["record_id"] == rid and d["report_text"] is None
    folder = site.ctx.paths.records_dir / rid
    rj = folder / "record.json"
    original = rj.read_bytes()
    rj.write_bytes(original.replace(b'"n_images":2', b'"n_images":3'))
    bad = view.get(f"/api/records/{rid}").json()["badge"]
    assert bad["status"] == "red" and bad["checks"]["C8"] == "fail", bad
    rj.write_bytes(original)
    assert view.get(f"/api/records/{rid}").json()["badge"]["status"] == "green"
    dcm = sorted(folder.glob("*.dcm"))[0]
    dcm.rename(folder / "moved.bin")  # an image gone and an unexpected file in its place
    bad = view.get(f"/api/records/{rid}").json()["badge"]
    assert bad["status"] == "red" and len(bad["findings"]) >= 1, bad
    assert _leaks(json.dumps(bad), PLANTED) == []


def test_downloads_equal_output_files_and_json_parses(site: Site) -> None:  # criterion 4, TR-REL-NF-01
    for n in "ab":
        start_job(site, _study(site, n).parent)
    a, _ = _finalise_all(site)
    pc = site.clients["reviewer"].get(f"/api/records/{a}").json()["patient_code"]
    add_flags(site.ctx, "OPT_OUT", [(pc, None, None)], "u_custodian")
    out, view = site.ctx.paths.output_root, site.clients["auditor"]
    bodies = []
    for name in FILES:
        r = view.get(f"/api/downloads/{name}")
        assert r.status_code == 200, name
        assert r.content == (out / name).read_bytes() and r.content, name
        assert name in r.headers["content-disposition"]
        bodies.append(r.text)
    for kind in ("records", "images", "withdrawals"):
        r = view.get(f"/api/downloads/{kind}.json")
        lines = (out / f"{kind}.jsonl").read_bytes().splitlines()
        assert r.json() == [json.loads(x) for x in lines] and r.json(), kind
        bodies.append(r.text)
    assert _leaks("\n".join(bodies), PLANTED) == []  # PHI: downloads carry no identifier
    before = (out / "records.jsonl").read_bytes()
    with (out / "records.jsonl").open("ab") as fh:  # an append in progress / a crash fragment
        fh.write(b'{"record_id":"S')
    assert view.get("/api/downloads/records.jsonl").content == before
    assert view.get("/api/downloads/records.json").json() == [json.loads(x) for x in before.splitlines()]
    assert view.get("/api/downloads/records.xml").status_code == 422
    assert view.get("/api/downloads/secrets.csv").status_code == 422


def test_downloads_before_any_record(site: Site) -> None:
    view = site.clients["operator"]
    assert view.get("/api/downloads/records.jsonl").content == b""
    assert view.get("/api/downloads/records.json").json() == []

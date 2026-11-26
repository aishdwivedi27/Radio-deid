"""Licensee register, re-identification tests, breach log and release configuration (SPEC §13.2-§13.3,
§13.7, §14). TR-LIC-01..05, TR-REID-02..03, TR-BRCH-01..02, TR-SGS-02, TR-GATE-03; T18.

Writes: licensees, re-identification results, release config and the release pause are Custodian only;
the breach log is kept by Admin or Custodian. Admins and reviewers read the licensees, tests and config
they need to prepare releases.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, Field

from app.api.deps import Ctx, require, require_any
from app.auth.errors import Actor
from app.services.governance import breaches, licensees, reid_tests, release_config

router = APIRouter(prefix="/api")
LicenseeId = Annotated[str, Path(pattern=r"^[A-Z0-9-]{2,40}$")]
BreachId = Annotated[int, Path(ge=1)]
Breaches = Annotated[Actor, Depends(require("breaches.manage"))]


class LicenseeBody(BaseModel):
    legal_name: str = Field(max_length=200)
    type: str
    channel: str
    purpose: str = Field(default="", max_length=2000)
    dac_approval_ref: str | None = Field(default=None, max_length=80)
    dac_approval_date: dt.date | None = None
    ec_notified_date: dt.date | None = None
    licence_ref: str | None = Field(default=None, max_length=80)
    licence_start: dt.date | None = None
    licence_expiry: dt.date | None = None
    confidentiality_date: dt.date | None = None
    deletion_certificate_date: dt.date | None = None

    def data(self) -> licensees.LicenseeInput:
        return licensees.LicenseeInput(**self.model_dump())


class NewLicensee(LicenseeBody):
    id: str


class ReidBody(BaseModel):
    modality: str
    tester: str = Field(max_length=200)
    tested_on: dt.date
    method: str = Field(max_length=2000)
    cases_attempted: int
    cases_reidentified: int
    notes: str = Field(default="", max_length=2000)
    release_id: str | None = Field(default=None, max_length=40)


class BreachBody(BaseModel):
    discovered_at: dt.datetime
    description: str
    affected_release_ids: list[str] = []
    affected_licensee_ids: list[str] = []
    statutory_notes: str = ""


class Notified(BaseModel):
    ec_notified_at: dt.datetime | None = None


class Close(BaseModel):
    statutory_notes: str | None = None


class Pause(BaseModel):
    paused: bool


class ReleaseConfig(BaseModel):
    k_min: int | None = None
    optout_freshness_days: int | None = None


# ---- licensees -------------------------------------------------------------------------------------------


@router.get("/licensees")
def list_licensees(
    ctx: Ctx, actor: Annotated[Actor, Depends(require_any(*licensees.READERS))]
) -> dict[str, Any]:
    return licensees.list_licensees(ctx, actor)


@router.get("/licensees/{licensee_id}")
def get_licensee(
    licensee_id: LicenseeId, ctx: Ctx, actor: Annotated[Actor, Depends(require_any(*licensees.READERS))]
) -> dict[str, Any]:
    return licensees.get_licensee(ctx, actor, licensee_id)


@router.post("/licensees", status_code=201)
def create_licensee(
    body: NewLicensee, ctx: Ctx, actor: Annotated[Actor, Depends(require("licensees.manage"))]
) -> dict[str, Any]:
    data = licensees.LicenseeInput(**body.model_dump(exclude={"id"}))
    return licensees.create_licensee(ctx, actor, body.id, data)


@router.put("/licensees/{licensee_id}")
def update_licensee(
    licensee_id: LicenseeId,
    body: LicenseeBody,
    ctx: Ctx,
    actor: Annotated[Actor, Depends(require("licensees.manage"))],
) -> dict[str, Any]:
    return licensees.update_licensee(ctx, actor, licensee_id, body.data())


# ---- re-identification tests -----------------------------------------------------------------------------


@router.get("/reid-tests")
def list_reid_tests(
    ctx: Ctx, actor: Annotated[Actor, Depends(require_any(*reid_tests.READERS))]
) -> dict[str, Any]:
    return reid_tests.list_tests(ctx, actor)


@router.post("/reid-tests", status_code=201)
def record_reid_test(
    body: ReidBody, ctx: Ctx, actor: Annotated[Actor, Depends(require("reid.record"))]
) -> dict[str, Any]:
    return reid_tests.record_test(ctx, actor, reid_tests.ReidInput(**body.model_dump()))


# ---- breaches --------------------------------------------------------------------------------------------


@router.get("/breaches")
def list_breaches(ctx: Ctx, actor: Breaches) -> dict[str, Any]:
    return breaches.list_breaches(ctx, actor)


@router.post("/breaches", status_code=201)
def open_breach(body: BreachBody, ctx: Ctx, actor: Breaches) -> dict[str, Any]:
    return breaches.open_breach(ctx, actor, breaches.BreachInput(**body.model_dump()))


@router.post("/breaches/{breach_id}/ec-notified")
def ec_notified(breach_id: BreachId, body: Notified, ctx: Ctx, actor: Breaches) -> dict[str, Any]:
    return breaches.ec_notified(ctx, actor, breach_id, body.ec_notified_at)


@router.post("/breaches/{breach_id}/close")
def close_breach(breach_id: BreachId, body: Close, ctx: Ctx, actor: Breaches) -> dict[str, Any]:
    return breaches.close_breach(ctx, actor, breach_id, body.statutory_notes)


@router.post("/breaches/{breach_id}/pause")
def pause(
    breach_id: BreachId,
    body: Pause,
    ctx: Ctx,
    actor: Annotated[Actor, Depends(require(breaches.PAUSE_PERMISSION))],
) -> dict[str, Any]:
    return breaches.set_pause(ctx, actor, breach_id, body.paused)


# ---- release configuration -------------------------------------------------------------------------------


@router.get("/settings/release")
def get_release_config(
    ctx: Ctx, actor: Annotated[Actor, Depends(require_any(*release_config.READERS))]
) -> dict[str, Any]:
    return release_config.get_config(ctx, actor)


@router.put("/settings/release")
def put_release_config(
    body: ReleaseConfig, ctx: Ctx, actor: Annotated[Actor, Depends(require("ethics.configure"))]
) -> dict[str, Any]:
    return release_config.set_config(ctx, actor, body.k_min, body.optout_freshness_days)

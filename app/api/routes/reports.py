"""EC annual report export (SPEC §14). TR-ECR-01.

``GET /api/reports/ec-annual?from=&to=``: Custodian and Auditor (``audit.view``). Dates are inclusive
(``YYYY-MM-DD``); without them the report covers the twelve months ending today. The answer is a zip with
``ec_annual.csv`` and ``ec_annual.md``; the export is audited ``export.created`` (type ``ec_report``).
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.api.deps import Ctx, require
from app.auth.errors import Actor
from app.services.reports import ec_annual

router = APIRouter(prefix="/api/reports")


@router.get("/ec-annual")
def ec_annual_report(
    ctx: Ctx,
    actor: Annotated[Actor, Depends(require("audit.view"))],
    date_from: Annotated[dt.date | None, Query(alias="from")] = None,
    date_to: Annotated[dt.date | None, Query(alias="to")] = None,
) -> Response:
    start, end = ec_annual.default_range(date_to)
    name, data = ec_annual.build_zip(ctx, actor, date_from or start, end)
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(data, media_type="application/zip", headers=headers)

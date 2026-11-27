"""HTTP layer for Recovery AutoPilot (protected by the app's admin-login middleware)."""
import os
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

import paths
import autopilot_service as svc

router = APIRouter()
_DASH = os.path.join(paths.RES_DIR, "autopilot", "dashboard.html")


@router.get("/autopilot", response_class=HTMLResponse)
def autopilot_page():
    with open(_DASH, "r", encoding="utf-8") as f:
        html = f.read()
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@router.post("/api/autopilot/call/{method}")
def autopilot_call(method: str, payload: dict = None):
    args = (payload or {}).get("args", [])
    if not isinstance(args, list):
        raise HTTPException(400, "args must be a list")
    try:
        return svc.call(method, args)
    except KeyError:
        raise HTTPException(404, f"Unknown AutoPilot method: {method}")
    except TypeError as e:
        raise HTTPException(400, f"Bad arguments: {e}")
    except Exception as e:
        raise HTTPException(500, f"{type(e).__name__}: {e}")


@router.get("/api/autopilot/events")
def autopilot_events(since: int = 0):
    return svc.call("get_events", [since])

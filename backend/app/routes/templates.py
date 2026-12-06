from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from ..db import get_db
from ..deps import require_roles
from ..services.email_template_service import create_template, list_templates, update_template

router = APIRouter(prefix="/api/templates", tags=["templates"])


@router.get("")
def route_list_templates(_user: dict = Depends(require_roles("admin", "accounts", "management"))):
    return {"templates": list_templates(get_db())}


@router.post("")
def route_create_template(payload: dict = Body(default_factory=dict), user: dict = Depends(require_roles("admin"))):
    created = create_template(get_db(), payload, user)
    return JSONResponse(status_code=201, content={"template": created})


@router.patch("/{template_id}")
def route_update_template(template_id: int, payload: dict = Body(default_factory=dict), user: dict = Depends(require_roles("admin"))):
    return {"template": update_template(get_db(), template_id, payload, user)}

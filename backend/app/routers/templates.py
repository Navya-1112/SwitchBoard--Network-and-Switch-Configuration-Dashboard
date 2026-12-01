from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..template_engine import render_template, TemplateRenderError

router = APIRouter(prefix="/api/templates", tags=["templates"])


@router.get("", response_model=list[schemas.TemplateOut])
def list_templates(db: Session = Depends(get_db)):
    return db.query(models.ConfigTemplate).order_by(models.ConfigTemplate.category, models.ConfigTemplate.name).all()


@router.post("", response_model=schemas.TemplateOut, status_code=201)
def create_template(payload: schemas.TemplateCreate, db: Session = Depends(get_db)):
    tmpl = models.ConfigTemplate(
        name=payload.name,
        category=payload.category,
        description=payload.description,
        platform=payload.platform,
        body=payload.body,
        variables_spec=[v.model_dump() for v in payload.variables_spec],
        is_baseline=payload.is_baseline,
    )
    db.add(tmpl)
    db.commit()
    db.refresh(tmpl)
    return tmpl


@router.put("/{template_id}", response_model=schemas.TemplateOut)
def update_template(template_id: int, payload: schemas.TemplateCreate, db: Session = Depends(get_db)):
    tmpl = db.get(models.ConfigTemplate, template_id)
    if not tmpl:
        raise HTTPException(404, "Template not found")
    tmpl.name = payload.name
    tmpl.category = payload.category
    tmpl.description = payload.description
    tmpl.platform = payload.platform
    tmpl.body = payload.body
    tmpl.variables_spec = [v.model_dump() for v in payload.variables_spec]
    tmpl.is_baseline = payload.is_baseline
    db.commit()
    db.refresh(tmpl)
    return tmpl


@router.delete("/{template_id}", status_code=204)
def delete_template(template_id: int, db: Session = Depends(get_db)):
    tmpl = db.get(models.ConfigTemplate, template_id)
    if not tmpl:
        raise HTTPException(404, "Template not found")
    db.delete(tmpl)
    db.commit()
    return None


@router.post("/render-preview")
def render_preview(payload: schemas.TemplateRenderRequest, db: Session = Depends(get_db)):
    """Render without pushing anything — used by the frontend's live
    preview pane before the user commits to a push."""
    tmpl = db.get(models.ConfigTemplate, payload.template_id)
    if not tmpl:
        raise HTTPException(404, "Template not found")
    try:
        rendered = render_template(tmpl.body, payload.variables)
    except TemplateRenderError as exc:
        raise HTTPException(422, str(exc))
    return {"rendered": rendered}

from fastapi import APIRouter, Query

from app.schemas import WorkflowSaveRequest
from app.services.workflow_store import workflow_store

router = APIRouter(prefix="/workflow", tags=["workflow"])


@router.post("/save")
def save_workflow(req: WorkflowSaveRequest):
    workflow_store.save(
        req.name,
        {
            "name": req.name,
            "nodes": [x.model_dump() for x in req.nodes],
            "edges": [x.model_dump() for x in req.edges],
        },
    )
    return {"ok": True}


@router.get("/list")
def list_workflows():
    return {"items": workflow_store.list_items()}


@router.get("/load")
def load_workflow(name: str = Query(..., description="工作流名称")):
    data = workflow_store.load(name)
    if not data:
        return {"ok": False, "reason": "not found"}
    return {"ok": True, "workflow": data}


@router.delete("/delete")
def delete_workflow(name: str = Query(..., description="工作流名称")):
    ok = workflow_store.delete(name)
    return {"ok": ok}


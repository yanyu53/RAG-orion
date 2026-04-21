"""工作流内各基础 Agent 角色对应的 LLM 模型与温度解析（OpenAI 兼容 API 下按 model 名区分）。"""

from app.config import settings

# AGENT_* 角色模型优先于 LLM_MODEL_SUPERVISOR 等（便于与 .env 里 AGENT_* 对齐）
_ROLE_TO_AGENT_MODEL = {
    "supervisor": "agent_harper_model",
    "executor": "agent_benjamin_model",
    "checker": "agent_lucas_model",
}

_ROLE_TO_AGENT_TEMP = {
    "supervisor": "agent_harper_temp",
    "executor": "agent_benjamin_temp",
    "checker": "agent_lucas_temp",
}

_ROLE_TO_FIELD = {
    "supervisor": "llm_model_supervisor",
    "executor": "llm_model_executor",
    "checker": "llm_model_checker",
    "planner": "llm_model_planner",
}

_ORION_TEAM_CODENAME = {
    "supervisor": "agent_harper_codename",
    "executor": "agent_benjamin_codename",
    "checker": "agent_lucas_codename",
}

_ORION_TEAM_DISPLAY = {
    "supervisor": "agent_harper_name",
    "executor": "agent_benjamin_name",
    "checker": "agent_lucas_name",
}

_ORION_TEAM_ROLE_LABEL = {
    "supervisor": "agent_harper_role_label",
    "executor": "agent_benjamin_role_label",
    "checker": "agent_lucas_role_label",
}


def resolve_workflow_llm_model(role: str) -> str:
    """
    返回该角色实际调用的 model 名称。
    优先 AGENT_*_MODEL，其次 LLM_MODEL_*，最后 LLM_MODEL。
    """
    r = (role or "executor").lower().strip()
    af = _ROLE_TO_AGENT_MODEL.get(r)
    if af:
        am = getattr(settings, af, None)
        if isinstance(am, str) and am.strip():
            return am.strip()
    field = _ROLE_TO_FIELD.get(r)
    if field:
        raw = getattr(settings, field, None)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    return (settings.llm_model or "").strip()


def resolve_workflow_llm_temperature(role: str) -> float:
    """该角色调用 LLM 时的 temperature；无配置时回落全局 LLM_TEMPERATURE。"""
    r = (role or "executor").lower().strip()
    tf = _ROLE_TO_AGENT_TEMP.get(r)
    if tf:
        try:
            return float(getattr(settings, tf))
        except (TypeError, ValueError):
            pass
    return float(settings.llm_temperature)


def orion_team_meta_for_role(role: str) -> dict:
    """Orion 多 Agent 气泡展示用：代号、显示名、职能标签。"""
    r = (role or "executor").lower().strip()
    ck_f, dn_f, rl_f = (
        _ORION_TEAM_CODENAME.get(r),
        _ORION_TEAM_DISPLAY.get(r),
        _ORION_TEAM_ROLE_LABEL.get(r),
    )
    codename = str(getattr(settings, ck_f, "") if ck_f else "").strip()
    display = str(getattr(settings, dn_f, "") if dn_f else "").strip()
    rlabel = str(getattr(settings, rl_f, "") if rl_f else "").strip()
    return {
        "codename": codename or r or "Agent",
        "display_name": display or r or "Agent",
        "role_label": rlabel,
    }

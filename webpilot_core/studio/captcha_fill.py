# -*- coding: utf-8 -*-
"""
webpilot_core/studio/captcha_fill.py - "Gravar Como Captcha" in the Studio: solves the captcha image near the field,
types the answer and records two steps (Resolver Captcha + Preencher with ``{{vars.captcha}}``).
"""
from typing import Any, Dict, List

from webpilot_core import captcha
from webpilot_core.ai import CurrentCall
from webpilot_core.errors import PilotError
from webpilot_core.studio import page_js
from webpilot_core.studio.session import StudioSession
from webpilot_core.validation import validate_routine

SAVE_AS = "captcha"


async def fill_captcha(session: StudioSession, field: str, timeout_ms: int, record: bool) -> Dict[str, Any]:
    """
    Solve the captcha shown next to ``field``, fill it and record the steps.

    @pattern Command
    @governedBy AGENTS.md#segurança
    @preExecution Called by ``actions.perform`` with the session lock held; ``field`` is the captcha text box.
    @postExecution ``{"steps", "text_size", "service"}``; ``PilotError`` when no image is found or the service fails.
    """
    image = await session.page.evaluate(page_js.CAPTCHA_NEAR, field)
    if not image:
        raise PilotError("CAPTCHA_IMAGE_NOT_FOUND", "Não achei a imagem do captcha perto deste campo.",
                         "O Estúdio procura uma imagem com 'captcha' no nome ou ao lado do campo, no mesmo formulário.",
                         "Use Extrair e clique na imagem do captcha para criar o passo Resolver Captcha.")
    picture = await session.engine.element_image(image, timeout_ms)
    answer = await captcha.solve(picture, "padrao", session.secret, model=CurrentCall())
    await session.engine.fill(field, answer["text"], timeout_ms)
    steps: List[Dict[str, Any]] = [
        {"action": "solve_captcha", "title": "Resolver Captcha", "selector": image, "service": "padrao",
         "save_as": SAVE_AS},
        {"action": "fill", "title": "Preencher captcha", "selector": field, "value": "{{vars." + SAVE_AS + "}}"}]
    if record:
        draft = session.routine()
        draft["steps"] = steps
        problems = [f"{i.message} ({i.fix})" for i in validate_routine(draft) if i.severity == "error"]
        if problems:
            raise PilotError("STEP_NOT_RECORDED", "O captcha foi preenchido, mas não virou passo.", problems[0],
                             "Confira o motor da rotina (precisa ser Navegador) e tente de novo.")
        for step in steps:
            session.add_step(step)
    return {"steps": steps if record else [], "text_size": len(answer["text"]), "service": answer["service"]}

# -*- coding: utf-8 -*-
"""
webpilot_core/studio/coach_tools.py - Coach tools of the live studio (``webpilot_studio_*``).

The Coach drives the same page the person sees in the Studio panel: it reads the screen (numbered elements, and the
picture when it needs to), acts on it, tests extractions and keeps the list of recorded steps. Saving the routine is
done by the Coach with the nexStudio artifact tools, using the ``routine`` these tools return.
"""
import base64
from typing import Annotated, Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from nexstudio_skill import current_call
from webpilot_core.errors import PilotError
from webpilot_core.studio import actions
from webpilot_core.studio.service import StepsOperation, error_body, open_studio, state, steps_op
from webpilot_core.studio.session import Key, store


class ParamValue(BaseModel):
    """Example value of a routine parameter, used to open and replay."""

    name: str = Field(description="Nome do parâmetro.", max_length=32)
    value: str = Field(description="Valor de exemplo.", max_length=2000)


def _key() -> Key:
    call = current_call()
    return store.key(call.tenant_id, call.user)


def _secret(name: str) -> str:
    return current_call().secret(name)


def register(skill: Any) -> None:
    """Add the studio tools to the plugin."""

    @skill.tool(scope="draft")
    async def webpilot_studio_open(
        start_url: Annotated[str, Field(description="Endereço inicial (pode ter {{params.*}} com valores em params).",
                                        min_length=1, max_length=2000)],
        steps: Annotated[Optional[List[Dict[str, Any]]], Field(
            description="Passos atuais da rotina, para continuar de onde ela para (opcional).")] = None,
        params: Annotated[Optional[List[ParamValue]], Field(description="Valores de exemplo dos parâmetros.")] = None,
        replay_steps: Annotated[bool, Field(description="Reproduzir os passos ao abrir (com os valores de exemplo).")] = True,
        options: Annotated[Optional[Dict[str, Any]], Field(
            description="options da rotina (captcha_service, captcha_webhook, proxy_url, ai_model), para usar o "
                        "captcha, o proxy e o modelo dela.")] = None,
    ) -> Dict[str, Any]:
        """Abre o Estúdio ao vivo (navegador que a pessoa acompanha no painel Estúdio) no endereço, para montar a rotina junto."""
        try:
            values = {p.name: p.value for p in params or []}
            result = await open_studio(_key(), start_url, steps=steps, values=values, secret=_secret,
                                       do_replay=replay_steps, options=options,
                                       ai_model=str((options or {}).get("ai_model") or ""))
        except PilotError as exc:
            return error_body(exc)
        replayed = (result.get("replay") or {}).get("message", "")
        return {**result, "message": f"Estúdio aberto em {result['url']}. {replayed} A pessoa acompanha no painel "
                                      "Estúdio da rotina. Leia a tela com webpilot_studio_look."}

    @skill.tool(scope="read")
    async def webpilot_studio_look(
        include_image: Annotated[bool, Field(description="Trazer também a imagem da tela (JPEG em base64).")] = False,
    ) -> Dict[str, Any]:
        """Lê a tela do Estúdio: endereço, título e os elementos clicáveis numerados, com seletor; opcionalmente a imagem."""
        try:
            session = await store.get(_key())
            seen = await actions.look(session)
        except PilotError as exc:
            return error_body(exc)
        answer: Dict[str, Any] = {"ok": True, "url": seen["url"], "title": seen["title"], "elements": seen["lines"],
                                  "steps": len(session.steps), "version": session.version,
                                  "message": f"{seen['title'] or seen['url']}: {len(seen['lines'])} elemento(s). "
                                             "Use o número em webpilot_studio_act (element)."}
        if include_image:
            answer["image_jpeg_base64"] = base64.b64encode(await actions.frame(session)).decode()
        return answer

    @skill.tool(scope="draft")
    async def webpilot_studio_act(
        action: Annotated[Literal["click", "fill", "select", "press", "scroll", "goto", "back", "wait_for"],
                          Field(description="O que fazer na página.")],
        element: Annotated[Optional[int], Field(description="Número do elemento na última leitura da tela.",
                                                ge=1, le=500)] = None,
        selector: Annotated[str, Field(description="Seletor CSS (em vez do número).", max_length=500)] = "",
        value: Annotated[str, Field(description="Texto para Preencher ou opção para Escolher.", max_length=2000)] = "",
        value_from: Annotated[Literal["typed", "param", "captcha"], Field(
            description="typed grava o texto (igual ao exemplo de um parâmetro, grava o parâmetro); param grava "
                        "{{params.<param>}} e, sem value, digita o exemplo dele. Login e senha: sempre param. captcha (fill no campo do captcha): "
                        "lê a imagem ao lado, preenche e grava Resolver Captcha + Preencher.")] = "typed",
        param: Annotated[str, Field(description="Nome do parâmetro quando value_from=param.", max_length=32)] = "",
        key: Annotated[str, Field(description="Tecla para press (Enter, Tab...).", max_length=40)] = "",
        amount: Annotated[int, Field(description="Pixels para scroll (negativo sobe).", ge=-20000, le=20000)] = 0,
        url: Annotated[str, Field(description="Endereço para goto.", max_length=2000)] = "",
        record: Annotated[bool, Field(description="Gravar como passo da rotina.")] = True,
    ) -> Dict[str, Any]:
        """Age na página do Estúdio (clicar, preencher, escolher, tecla, rolar, abrir, voltar, esperar) e grava o passo."""
        try:
            session = await store.get(_key())
            req = actions.StudioAction(action=action, element=element, selector=selector, value=value,
                                       value_from=value_from, param=param, key=key, amount=amount, url=url,
                                       record=record)
            return await actions.perform(session, req)
        except PilotError as exc:
            return error_body(exc)

    @skill.tool(scope="draft")
    async def webpilot_studio_extract(
        step: Annotated[Dict[str, Any], Field(description="Passo de extração (extract_text, extract_attribute, "
                                                          "extract_table, extract_list), assert ou solve_captcha (selector da imagem, "
                                                          "service, save_as; depois Preencher com {{vars.<save_as>}}).")],
        add: Annotated[bool, Field(description="Adicionar o passo à rotina do estúdio se der certo.")] = False,
    ) -> Dict[str, Any]:
        """Testa um passo de extração na página atual do Estúdio, mostra as primeiras linhas e, se pedido, adiciona."""
        try:
            return await actions.try_extract(await store.get(_key()), step, add=add)
        except PilotError as exc:
            return error_body(exc)

    @skill.tool(scope="draft")
    async def webpilot_studio_steps(
        operation: Annotated[StepsOperation, Field(description="list, remove, move, clear ou set.")] = "list",
        index: Annotated[Optional[int], Field(description="Passo a remover ou mover (a partir de 0).", ge=0)] = None,
        to: Annotated[Optional[int], Field(description="Nova posição, ao mover.", ge=0)] = None,
        steps: Annotated[Optional[List[Dict[str, Any]]], Field(description="Lista nova, com operation=set.")] = None,
    ) -> Dict[str, Any]:
        """Lista ou edita os passos gravados no Estúdio e devolve a rotina pronta para gravar (routine)."""
        try:
            return steps_op(await store.get(_key()), operation, index, steps, to)
        except PilotError as exc:
            return error_body(exc)

    @skill.tool(scope="draft")
    async def webpilot_studio_close() -> Dict[str, Any]:
        """Fecha o Estúdio e devolve os passos gravados (a rotina não é gravada sozinha)."""
        try:
            key = _key()
            session = store.peek(key)
            final = await state(session) if session else None
            await store.close(key)
        except PilotError as exc:
            return error_body(exc)
        if final is None:
            return {"ok": True, "message": "Nenhum estúdio estava aberto."}
        return {"ok": True, "routine": final["routine"], "message": f"Estúdio fechado com {len(final['steps'])} "
                                                                   "passo(s). Grave a rotina para não perdê-los."}

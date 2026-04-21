from openai import OpenAI

from app.config import settings


class LLMService:
    def __init__(self):
        self.provider = settings.llm_provider.lower()
        self.client = None
        self.local_model = None
        self.local_tokenizer = None
        self._try_bind_openai_client()
        if self.provider == "local_qwen" and settings.qwen_local_model_path:
            self._init_local_qwen()

    def _try_bind_openai_client(self) -> None:
        if self.provider not in {"openai", "modelscope"}:
            return
        key = (settings.openai_api_key or "").strip()
        if not key:
            return
        self.client = OpenAI(
            api_key=key,
            base_url=settings.openai_base_url,
        )

    def ensure_openai_client(self) -> None:
        """配置在运行中才就绪时重试绑定（仍须重启进程才能重读 .env）。"""
        if self.client is not None:
            return
        self._try_bind_openai_client()

    def _init_local_qwen(self):
        from transformers import AutoModelForCausalLM, AutoTokenizer

        model_path = settings.qwen_local_model_path
        self.local_tokenizer = AutoTokenizer.from_pretrained(
            model_path,
            trust_remote_code=True,
            local_files_only=True,
        )
        self.local_model = AutoModelForCausalLM.from_pretrained(
            model_path,
            trust_remote_code=True,
            local_files_only=True,
        )
        self.local_model = self.local_model.to(settings.qwen_device)
        self.local_model.eval()

    @staticmethod
    def _api_safe_history(history: list[dict]) -> list[dict]:
        """会话 JSON 可含 reasoning、orion_bubbles 等；调用远端 chat.completions 时只传 role+content。"""
        safe: list[dict] = []
        for m in history or []:
            if not isinstance(m, dict):
                continue
            role = m.get("role")
            if role not in ("user", "assistant", "system"):
                continue
            safe.append({"role": role, "content": str(m.get("content", "") or "")})
        return safe

    def _build_messages(
        self,
        query: str,
        context: str,
        history: list[dict],
        citations_mode: bool = False,
        system_prompt_override: str | None = None,
    ) -> list[dict]:
        messages = self._api_safe_history(history)
        so = (system_prompt_override or "").strip()
        system_prompt = so or (
            "你是垂直领域智能问答助手。必须优先依据给定 context 回答，"
            "若证据不足要明确说明，不要编造。"
        )
        if citations_mode and (context or "").strip():
            system_prompt += (
                " Context 中证据段落以 [1]、[2] 编号。引用其中事实时请在回答中标注对应编号（如「根据[1]…」）。"
                " 不要编造未在 Context 中出现的编号。"
            )
        messages.insert(0, {"role": "system", "content": system_prompt})
        messages.append(
            {
                "role": "user",
                "content": f"Context:\n{context}\n\nQuestion:\n{query}",
            }
        )
        return messages

    def _generate_local_qwen(
        self,
        query: str,
        context: str,
        history: list[dict],
        citations_mode: bool = False,
        system_prompt_override: str | None = None,
    ) -> str:
        import torch

        if self.local_model is None or self.local_tokenizer is None:
            return "【本地模型不可用】Qwen 本地模型尚未初始化，请检查模型路径配置。"

        messages = self._build_messages(
            query=query,
            context=context,
            history=history,
            citations_mode=citations_mode,
            system_prompt_override=system_prompt_override,
        )
        prompt_text = self.local_tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )
        inputs = self.local_tokenizer(prompt_text, return_tensors="pt")
        inputs = {k: v.to(settings.qwen_device) for k, v in inputs.items()}
        with torch.no_grad():
            output_ids = self.local_model.generate(
                **inputs,
                max_new_tokens=settings.qwen_max_new_tokens,
                do_sample=True,
                temperature=0.7,
                top_p=0.9,
                repetition_penalty=1.1,
            )
        gen_ids = output_ids[0][inputs["input_ids"].shape[1] :]
        text = self.local_tokenizer.decode(gen_ids, skip_special_tokens=True).strip()
        return text or "未生成有效回答，请重试。"

    @staticmethod
    def _is_dashscope_openai_base() -> bool:
        u = (settings.openai_base_url or "").lower()
        return "dashscope" in u

    def _openai_extra_body(self, *, dashscope_enable_thinking: bool | None = None) -> dict | None:
        """ModelScope 固定用配置；OpenAI+DashScope 须显式传 enable_thinking（不传则按 rag_dashscope_enable_thinking，避免接口默认开思考）。"""
        body: dict = {}
        if self.provider == "modelscope":
            body["enable_thinking"] = bool(settings.modelscope_enable_thinking)
        if self.provider == "openai" and self._is_dashscope_openai_base():
            et = (
                bool(dashscope_enable_thinking)
                if dashscope_enable_thinking is not None
                else bool(settings.rag_dashscope_enable_thinking)
            )
            body["enable_thinking"] = et
        return body or None

    @staticmethod
    def _model_matches_substrings(model: str, substrings_csv: str) -> bool:
        if not (substrings_csv or "").strip():
            return False
        ml = (model or "").lower()
        for part in substrings_csv.split(","):
            p = part.strip().lower()
            if p and p in ml:
                return True
        return False

    def _openai_completion_max_tokens(self, model: str) -> int:
        """厂商对 glm/gui-plus 等限制 max_tokens（如 ≤2048）；与是否流式无关。"""
        mt = max(1, int(settings.llm_max_tokens))
        if self._model_matches_substrings(
            model, settings.llm_stream_aggregate_substrings
        ) or self._model_matches_substrings(model, settings.llm_stream_only_substrings):
            cap = max(1, int(settings.llm_stream_aggregate_max_tokens))
            mt = min(mt, cap)
        return mt

    def _openai_chat_stream_aggregate(
        self,
        *,
        messages: list[dict],
        use_model: str,
        temperature: float,
        dashscope_enable_thinking: bool | None = None,
    ) -> str:
        max_tok = self._openai_completion_max_tokens(use_model)
        stream = self.client.chat.completions.create(
            model=use_model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tok,
            top_p=settings.llm_top_p,
            stream=True,
            extra_body=self._openai_extra_body(
                dashscope_enable_thinking=dashscope_enable_thinking
            ),
        )
        parts: list[str] = []
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta is None:
                continue
            # 部分 DashScope/通义兼容流把主要正文放在 reasoning_content，content 仅零星字符
            rp = getattr(delta, "reasoning_content", None) or ""
            if isinstance(rp, str) and rp:
                parts.append(rp)
            ct = getattr(delta, "content", None) or ""
            if isinstance(ct, str) and ct:
                parts.append(ct)
        return "".join(parts).strip()

    @staticmethod
    def _message_text_content(msg) -> str:
        """优先正文；无正文时用 reasoning。仅当 RAG 显式开启 DashScope 思考时，才用「正文极短 + reasoning 很长」回退。"""
        raw = getattr(msg, "content", None) or ""
        text = (raw if isinstance(raw, str) else str(raw or "")).strip()
        rc = getattr(msg, "reasoning_content", None) or ""
        rcs = (rc if isinstance(rc, str) else str(rc or "")).strip()
        if (
            bool(getattr(settings, "rag_dashscope_enable_thinking", False))
            and text
            and len(text) < 24
            and len(rcs) > 80
        ):
            return rcs
        if text:
            return text
        return rcs

    def generate(
        self,
        query: str,
        context: str,
        history: list[dict],
        citations_mode: bool = False,
        model: str | None = None,
        temperature: float | None = None,
        force_non_stream: bool = False,
        system_prompt_override: str | None = None,
        dashscope_enable_thinking: bool | None = None,
    ) -> str:
        if self.provider == "local_qwen":
            return self._generate_local_qwen(
                query=query,
                context=context,
                history=history,
                citations_mode=citations_mode,
                system_prompt_override=system_prompt_override,
            )

        self.ensure_openai_client()

        if self.client is None:
            # 离线可运行 mock 模式，方便本地调试接口和检索链路
            if context:
                return (
                    "【Mock回答】我已基于检索到的知识片段生成答案。\n"
                    f"问题：{query}\n"
                    "结论：请结合返回的 references 进行人工复核。"
                )
            return (
                "【Mock回答】当前未检索到足够证据，建议补充知识库后重试。"
            )

        messages = self._build_messages(
            query=query,
            context=context,
            history=history,
            citations_mode=citations_mode,
            system_prompt_override=system_prompt_override,
        )
        use_model = ((model or "").strip() or (settings.llm_model or "").strip())
        if not use_model:
            raise ValueError("未配置 LLM 模型名：请在 .env 中设置 LLM_MODEL。")
        temp = settings.llm_temperature if temperature is None else float(temperature)
        stream_only = self._model_matches_substrings(
            use_model, settings.llm_stream_only_substrings
        )
        use_aggregate = self._model_matches_substrings(
            use_model, settings.llm_stream_aggregate_substrings
        )
        # glm-4.5-air 等：仅支持 stream，不能走 stream=False
        if stream_only or (use_aggregate and not force_non_stream):
            return self._openai_chat_stream_aggregate(
                messages=messages,
                use_model=use_model,
                temperature=temp,
                dashscope_enable_thinking=dashscope_enable_thinking,
            )
        max_tok = self._openai_completion_max_tokens(use_model)
        resp = self.client.chat.completions.create(
            model=use_model,
            messages=messages,
            temperature=temp,
            max_tokens=max_tok,
            top_p=settings.llm_top_p,
            stream=False,
            extra_body=self._openai_extra_body(
                dashscope_enable_thinking=dashscope_enable_thinking
            ),
        )
        return self._message_text_content(resp.choices[0].message)

    def generate_stream(
        self,
        query: str,
        context: str,
        history: list[dict],
        citations_mode: bool = False,
        model: str | None = None,
        temperature: float | None = None,
    ):
        if self.provider == "local_qwen":
            text = self._generate_local_qwen(
                query=query, context=context, history=history, citations_mode=citations_mode
            )
            for ch in text:
                yield {"type": "token", "token": ch}
            return

        self.ensure_openai_client()

        if self.client is None:
            text = self.generate(
                query=query,
                context=context,
                history=history,
                citations_mode=citations_mode,
                model=model,
                temperature=temperature,
            )
            for ch in text:
                yield {"type": "token", "token": ch}
            return

        messages = self._build_messages(
            query=query, context=context, history=history, citations_mode=citations_mode
        )
        use_model = ((model or "").strip() or (settings.llm_model or "").strip())
        if not use_model:
            raise ValueError("未配置 LLM 模型名：请在 .env 中设置 LLM_MODEL。")
        temp = settings.llm_temperature if temperature is None else float(temperature)
        max_tok = self._openai_completion_max_tokens(use_model)
        stream = self.client.chat.completions.create(
            model=use_model,
            messages=messages,
            temperature=temp,
            max_tokens=max_tok,
            top_p=settings.llm_top_p,
            stream=True,
            extra_body=self._openai_extra_body(dashscope_enable_thinking=None),
        )
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            reasoning_token = getattr(delta, "reasoning_content", "") or ""
            if reasoning_token:
                yield {"type": "reasoning", "token": reasoning_token}
            token = delta.content or ""
            if token:
                yield {"type": "token", "token": token}

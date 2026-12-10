"""多级兜底：ClarifyLoop(≤2轮) → 建工单派单 → webhook通知 → badcase沉淀。"""
import httpx
import json


class MultiLevelFallback:
    def __init__(self, ticket_store, webhook_url: str = "", badcase_path: str = "eval/badcase.jsonl"):
        self.tickets = ticket_store
        self.webhook_url = webhook_url
        self.badcase_path = badcase_path

    async def handle_low_confidence(self, tenant_id: str, user_id: str,
                                     question: str, history: list[dict],
                                     confidence: float = 0.0,
                                     clarify_round: int = 0) -> dict:
        """
        主入口：根据 clarify_round 决定追问 / 转人工。
        返回 {"action": "clarify"|"ticket", "ticket_no": ...|"", "message": ...}
        """
        if clarify_round < 2:
            return {"action": "clarify", "ticket_no": "",
                    "message": f"为了更准确地回答，请补充：{question}", "clarify_round": clarify_round + 1}
        return await self._create_ticket(tenant_id, user_id, question, history, confidence, "")

    async def handle_user_request_human(self, tenant_id: str, user_id: str,
                                          question: str, history: list[dict]) -> dict:
        """用户主动说"转人工" → 直接建工单。"""
        return await self._create_ticket(tenant_id, user_id, question, history, confidence=0.0, intent="")

    async def _create_ticket(self, tenant_id: str, user_id: str,
                              question: str, history: list[dict],
                              confidence: float, intent: str = "") -> dict:
        context = {
            "history": history,
            "collected_info": self._extract_info(history),
            "confidence_curve": [confidence],
            "suggested_team": self._team_for_intent(intent),
            "suggested_priority": "normal" if confidence >= 0.2 else "urgent",
        }
        no = await self.tickets.create(tenant_id, user_id, question,
                                        team=context["suggested_team"],
                                        priority=context["suggested_priority"],
                                        context=context)
        await self._notify_webhook(no, context)
        await self._save_badcase(no, question, history, confidence)
        return {"action": "ticket", "ticket_no": no, "message": f"已为您建工单 {no}，专员将在工作时间联系您。"}

    def _extract_info(self, history: list[dict]) -> dict:
        return {"questions": [h.get("q", "") for h in history]}

    def _team_for_intent(self, intent: str) -> str:
        return {"refund": "aftersales", "return": "aftersales", "reship": "aftersales",
                "compensate": "quality", "promo": "ops"}.get(intent, "general")

    async def _notify_webhook(self, ticket_no: str, context: dict):
        if not self.webhook_url:
            return
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                await client.post(self.webhook_url, json={"ticket_no": ticket_no, "context": context})
        except Exception:
            pass

    async def _save_badcase(self, ticket_no: str, question: str, history: list[dict], confidence: float):
        import pathlib
        line = json.dumps({
            "ticket_no": ticket_no, "question": question,
            "history": history, "confidence": confidence,
        }, ensure_ascii=False)
        pathlib.Path(self.badcase_path).parent.mkdir(parents=True, exist_ok=True)
        with open(self.badcase_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

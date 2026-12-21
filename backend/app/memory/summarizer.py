import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.llm.base import LLMProvider
from app.llm.pricing import calculate_token_cost
from app.models.session import ConversationSummary, LLMUsageRecord, Message

logger = logging.getLogger(__name__)


class SummarizationService:
    """
    Maintains rolling Tier 2 long-term memory outside the critical turn path.
    - Excludes the recent message window from compression.
    - Triggers only when enough NEW eligible messages have accumulated.
    - Never re-summarizes already summarized messages.
    - Uses optimistic version check so stale background jobs cannot overwrite newer summaries.
    """

    def __init__(self, settings: Settings, provider: LLMProvider) -> None:
        self.settings = settings
        self.provider = provider

    async def maybe_summarize_session(self, db: AsyncSession, session_id: str) -> bool:
        latest_summary = await db.scalar(
            select(ConversationSummary)
            .where(ConversationSummary.session_id == session_id)
            .order_by(ConversationSummary.version.desc())
            .limit(1)
        )
        prev_up_to_seq = latest_summary.summarized_up_to_seq if latest_summary else 0
        prev_version = latest_summary.version if latest_summary else 0
        prev_count = latest_summary.summarized_message_count if latest_summary else 0
        prev_text = latest_summary.summary_text if latest_summary else ""

        max_seq = await db.scalar(
            select(func.max(Message.sequence_num)).where(
                Message.session_id == session_id,
                Message.is_committed.is_(True),
            )
        )
        if not max_seq:
            return False

        # Exclude the latest recent_message_window messages from compression
        cutoff_seq = max_seq - self.settings.recent_message_window
        if cutoff_seq <= prev_up_to_seq:
            return False

        eligible_msgs = (
            await db.scalars(
                select(Message)
                .where(
                    Message.session_id == session_id,
                    Message.is_committed.is_(True),
                    Message.sequence_num > prev_up_to_seq,
                    Message.sequence_num <= cutoff_seq,
                )
                .order_by(Message.sequence_num.asc())
            )
        ).all()

        if len(eligible_msgs) < self.settings.summary_trigger_threshold:
            return False

        transcript_lines = [
            f"[{m.speaker_name}]: {m.content}" for m in eligible_msgs
        ]
        prompt = [
            {
                "role": "system",
                "content": (
                    "Summarize these story events concisely, preserving key facts, "
                    "player decisions, item changes, and character relationship shifts."
                ),
            },
            {
                "role": "user",
                "content": (
                    (f"Previous summary:\n{prev_text}\n\n" if prev_text else "")
                    + "New events to fold into the summary:\n"
                    + "\n".join(transcript_lines)
                ),
            },
        ]

        try:
            new_summary_text, usage = await self.provider.complete_chat(
                prompt,
                max_tokens=800,
                model_override=self.settings.summary_model,
            )
            if not new_summary_text or not new_summary_text.strip():
                raise ValueError("Summary model returned empty content")
        except Exception as exc:
            logger.warning(
                "Background summarization failed; preserving previous summary",
                extra={"session_id": session_id},
                exc_info=exc,
            )
            db.add(
                LLMUsageRecord(
                    session_id=session_id,
                    operation="summary",
                    provider=self.provider.provider_name,
                    model=self.settings.summary_model,
                    input_tokens=0,
                    output_tokens=0,
                    total_tokens=0,
                    is_estimated=True,
                    latency_ms=0,
                    context_message_count=len(eligible_msgs),
                    summarized_message_count=prev_count,
                    success=False,
                    error_code="summary_failed",
                )
            )
            await db.commit()
            return False

        # Re-check latest version to prevent a stale job from overwriting a newer summary
        current_latest_ver = await db.scalar(
            select(func.max(ConversationSummary.version)).where(
                ConversationSummary.session_id == session_id
            )
        )
        if (current_latest_ver or 0) != prev_version:
            logger.info(
                "Skipping stale summary write due to newer summary version",
                extra={"session_id": session_id},
            )
            return False

        new_up_to_seq = eligible_msgs[-1].sequence_num
        new_count = prev_count + len(eligible_msgs)
        db.add(
            ConversationSummary(
                session_id=session_id,
                version=prev_version + 1,
                summary_text=new_summary_text.strip(),
                summarized_up_to_seq=new_up_to_seq,
                summarized_message_count=new_count,
            )
        )

        est_cost = calculate_token_cost(
            model=self.settings.summary_model,
            input_tokens=usage.input_tokens,
            cached_input_tokens=usage.cached_input_tokens,
            output_tokens=usage.output_tokens,
            settings=self.settings,
            is_summary=True,
        )

        db.add(
            LLMUsageRecord(
                session_id=session_id,
                operation="summary",
                provider=self.provider.provider_name,
                model=self.settings.summary_model,
                input_tokens=usage.input_tokens,
                cached_input_tokens=usage.cached_input_tokens,
                output_tokens=usage.output_tokens,
                total_tokens=usage.total_tokens,
                is_estimated=usage.is_estimated,
                ttft_ms=usage.ttft_ms,
                latency_ms=usage.latency_ms,
                estimated_cost_usd=est_cost,
                context_message_count=len(eligible_msgs),
                summarized_message_count=new_count,
                success=True,
            )
        )
        await db.commit()
        return True

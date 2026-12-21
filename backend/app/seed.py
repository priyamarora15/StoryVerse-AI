import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_factory
from app.models.story import Character, Story

DROWNED_ARCHIVE_ID = "11111111-1111-4111-8111-111111111111"
MIRA_ID = "22222222-2222-4222-8222-222222222221"
ROWAN_ID = "22222222-2222-4222-8222-222222222222"


async def seed_default_stories(db: AsyncSession) -> Story:
    """Idempotently seed 'The Drowned Archive' template and its characters."""
    existing = await db.scalar(select(Story).where(Story.id == DROWNED_ARCHIVE_ID))
    if existing is not None:
        return existing

    initial_state = {
        "chapter": 1,
        "location": "Archive Entrance",
        "inventory": ["Brass Key"],
        "item_owners": {"Brass Key": "Player"},
        "world_facts": [
            "The coastal archive resurfaced after a violent midnight storm.",
            "The settlement of Oakhaven vanished thirty years ago without a trace.",
            "A heavy iron-bound sealed chamber sits beyond the flooded vestibule.",
        ],
        "character_states": {
            "Mira": {
                "location": "Archive Entrance",
                "trust": 60,
                "alive": True,
                "stance": "Cautious ally",
            },
            "Rowan": {
                "location": "Archive Entrance",
                "trust": 45,
                "alive": True,
                "stance": "Guarded skeptic",
            },
        },
        "active_quests": [
            "Uncover why the settlement disappeared",
            "Decide what to do with the Brass Key and the sealed chamber",
        ],
        "completed_events": [],
        "player_decisions": [],
        "flags": {
            "chamber_unlocked": False,
            "storm_rising": True,
        },
    }

    story = Story(
        id=DROWNED_ARCHIVE_ID,
        title="The Drowned Archive",
        genre="Dark Coastal Mystery",
        premise=(
            "An abandoned coastal archive has resurfaced after a mysterious storm. "
            "Deep within lies a sealed chamber holding records that could explain "
            "why the entire settlement of Oakhaven vanished thirty years ago. "
            "You carry a tarnished Brass Key that may open the vault—or seal its secret forever."
        ),
        opening_narration=(
            "Saltwater drips from the vaulted stone ceiling of the Archive Entrance, "
            "catching the amber beam of your lantern. Outside, black waves hammer the "
            "exposed causeway. Beside a collapsed ledger desk, Mira runs gloved fingers "
            "over a damp bronze plaque, while Rowan stands near the archway, eyes fixed "
            "on the rising tide and the heavy iron-bound door of the sealed chamber. "
            "In your coat pocket, the Brass Key feels cold."
        ),
        initial_state=initial_state,
        is_template=True,
        owner_id="system",
    )
    db.add(story)

    mira = Character(
        id=MIRA_ID,
        story_id=DROWNED_ARCHIVE_ID,
        name="Mira",
        role="Archivist & Historian",
        personality=(
            "Intelligent, calm, observant, and fiercely protective of historical knowledge. "
            "Distrusts reckless or destructive decisions."
        ),
        motivation="Preserve the archive's surviving records and uncover the truth of Oakhaven.",
        speaking_style="Measured, precise, and quietly curious; notices inscriptions and details.",
        knowledge_boundary=(
            "Knows Oakhaven's public history and archival cataloguing, but does not know "
            "what lies inside the sealed chamber until it is opened."
        ),
        initial_trust=60,
        accent_color="#a78bfa",
    )

    rowan = Character(
        id=ROWAN_ID,
        story_id=DROWNED_ARCHIVE_ID,
        name="Rowan",
        role="Former Coastguard",
        personality=(
            "Direct, practical, watchful, and suspicious of the archive's resurfacing. "
            "Prioritizes survival over curiosity."
        ),
        motivation="Keep everyone alive before the tide traps them, and keep the chamber sealed.",
        speaking_style="Terse, grounded, and pragmatic; speaks in short, urgent observations.",
        knowledge_boundary=(
            "Knows coastal tides, structural hazards, and old coastguard rumors about "
            "the storm thirty years ago, not academic history."
        ),
        initial_trust=45,
        accent_color="#f59e0b",
    )

    db.add_all([mira, rowan])
    await db.commit()
    await db.refresh(story)
    return story


async def main() -> None:
    async with async_session_factory() as session:
        await seed_default_stories(session)
        print("Seeded StoryVerse default stories successfully.")


if __name__ == "__main__":
    asyncio.run(main())

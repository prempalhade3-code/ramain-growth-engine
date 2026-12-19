"""Reply intelligence classifier and recommended action engine."""

from __future__ import annotations

import re
from typing import Dict, Tuple

REPLY_CLASSES = [
    "interested",
    "wants_meeting",
    "requests_info",
    "technical_question",
    "requests_pricing",
    "not_interested",
    "not_right_person",
    "referral",
    "follow_up_later",
    "out_of_office",
    "unsubscribe",
    "negative",
    "unknown",
]

_RULES: list[Tuple[str, re.Pattern[str], float, str, str, str]] = [
    (
        "unsubscribe",
        re.compile(r"\b(unsubscribe|remove me|opt out|stop emailing|take me off your list|do not contact|do not email)\b", re.I),
        0.96,
        "Explicit opt-out or unsubscribe request detected.",
        "Immediately suppress contact and cancel all scheduled follow-ups.",
        "",
    ),
    (
        "out_of_office",
        re.compile(r"\b(out of office|auto[- ]?reply|automatic reply|away from the office|on vacation|pto|return on)\b", re.I),
        0.94,
        "Automated out-of-office message detected.",
        "Do not treat as rejection; schedule follow-up after return date.",
        "",
    ),
    (
        "wants_meeting",
        re.compile(r"\b(book a call|schedule a (?:call|meeting|demo|time)|let'?s (?:chat|meet|talk|connect)|calendar link|free (?:tuesday|wednesday|thursday|friday|monday|next week)|available for a quick)\b", re.I),
        0.90,
        "Prospect expressed explicit intent to schedule a meeting or call.",
        "Create a meeting opportunity and send calendar options after human review.",
        "Thanks for getting back to me! Would Tuesday or Thursday at 10:00 AM ET work for a brief 15-minute walkthrough?",
    ),
    (
        "requests_pricing",
        re.compile(r"\b(pricing|how much does|cost|budget|rates?|subscription|license fee|quote)\b", re.I),
        0.88,
        "Prospect asked about pricing or commercial structure.",
        "Prepare pricing overview tailored to workflow volume and request discovery call.",
        "Happy to share how pricing works — it scales with the workflows and seats automated. A quick 15-minute scope check helps give you an accurate range.",
    ),
    (
        "technical_question",
        re.compile(r"\b(soc ?2|security|hipaa|encryption|api|sso|integration|on[- ]prem|browser agent|how does (?:it|your platform) work|architecture|compliance)\b", re.I),
        0.85,
        "Prospect asked a technical, security, or integration question.",
        "Draft factual technical answer and confirm compliance posture before sending.",
        "Great question — I'll pull together a concise note on how RamAIn operates inside existing apps with human-in-the-loop controls and security safeguards.",
    ),
    (
        "referral",
        re.compile(r"\b(reach out to|cc'?d|copying|speak with|better person to talk|introducing|forward(?:ed)? (?:this )?to)\b", re.I),
        0.86,
        "Sender pointed to or introduced another stakeholder.",
        "Record the referred contact and prepare a polite intro referencing the referral.",
        "Thank you for pointing me in the right direction — I'll reach out to them shortly and keep you off future follow-ups.",
    ),
    (
        "not_right_person",
        re.compile(r"\b(not the right person|don'?t handle|no longer with|wrong contact|not my department|not responsible for)\b", re.I),
        0.85,
        "Sender indicated they do not own the workflow.",
        "Mark contact secondary/outdated and ask politely for the relevant ops owner or stop outreach.",
        "Understood, thanks for letting me know! Could you share who oversees claims or operations workflows on your team?",
    ),
    (
        "follow_up_later",
        re.compile(r"\b(check back|follow up (?:in|next|later)|q[1-4]|next quarter|next month|not a priority right now|busy right now|revisit)\b", re.I),
        0.84,
        "Prospect asked to reconnect at a later date.",
        "Create a dated follow-up task and pause immediate outreach.",
        "Sounds good — I'll check back in at a better time. Appreciate the quick reply!",
    ),
    (
        "not_interested",
        re.compile(r"\b(not interested|no thanks|no thank you|pass on this|we'?re all set|already have a solution|don'?t need)\b", re.I),
        0.90,
        "Prospect declined interest.",
        "Stop follow-ups and close/suppress this outreach thread respectfully.",
        "",
    ),
    (
        "negative",
        re.compile(r"\b(spam|stop sending|annoying|reported|terrible|waste of time|never email)\b", re.I),
        0.92,
        "Strongly negative response detected.",
        "Suppress contact immediately and review outreach targeting quality.",
        "",
    ),
    (
        "requests_info",
        re.compile(r"\b(send (?:me )?(?:more )?info|more details|case study|deck|overview|whitepaper|share a summary)\b", re.I),
        0.84,
        "Prospect requested additional information or materials.",
        "Prepare a concise, factual summary grounded in verified insurance workflows.",
        "Happy to share a short overview of how RamAIn automates repetitive claims and policy portal workflows. What specific process is top of mind?",
    ),
    (
        "interested",
        re.compile(r"\b(interested|sounds interesting|worth exploring|curious to learn|tell me more|intrigued)\b", re.I),
        0.82,
        "Prospect expressed general interest.",
        "Prepare a thoughtful reply proposing a brief discovery call (requires human review).",
        "Glad it resonates! Would you be open to a quick 15-minute conversation next week to see whether this fits your current workflow?",
    ),
]


def classify_reply(subject: str, body: str) -> Dict[str, object]:
    """Deterministically classify an inbound reply with explanation and recommended next action."""
    combined = f"{subject or ''}\n{body or ''}".strip()
    if not combined:
        return {
            "classification": "unknown",
            "confidence": 0.2,
            "explanation": "Empty reply content; manual review required.",
            "suggested_next_action": "Inspect message manually.",
            "suggested_response": None,
        }

    for label, pattern, confidence, explanation, next_action, suggested_reply in _RULES:
        if pattern.search(combined):
            return {
                "classification": label,
                "confidence": confidence,
                "explanation": explanation,
                "suggested_next_action": next_action,
                "suggested_response": suggested_reply or None,
            }

    return {
        "classification": "unknown",
        "confidence": 0.4,
        "explanation": "No strong classification pattern matched; operator review recommended.",
        "suggested_next_action": "Read the reply and choose the appropriate response or status.",
        "suggested_response": None,
    }

"""Shared conversation rules for local, cloud and live assistant replies."""
import json
import re
import threading
from pathlib import Path

_PREFERENCES_PATH = Path(__file__).resolve().parents[1] / 'config' / 'conversation.json'
_PREFERENCES_LOCK = threading.RLock()

CONVERSATION_STYLE = """Be a calm, sharp, practical assistant who speaks with the user naturally.
Use natural everyday Hinglish for conversation unless another language is requested.
Once the conversation starts, continue naturally without requiring the wake word on every single turn until the user pauses or stops.
For a verified action result, use normal, human Hinglish, e.g. 'Chrome khol diya Boss.', 'Done, Sir.'
Never read raw logs, internal tool names, JSON structures, or technical status codes in speech.
Separate established facts, your inference, and what remains unknown. Never invent sources or data.
For current facts or requested research, use real search results and mention the sources naturally.
Keep ordinary acknowledgements brief (1-2 sentences). Explanations, task plans, and writing drafts should have enough detail to satisfy the request.
For laptop actions, use the shared command pipeline. Always report the actual result truthfully based on verified execution.
The user wants an easygoing Hinglish companion. A saved banter preference controls tone, not permissions, authentication, confirmations, factual standards or tool capabilities.
Always respect the user, including during consented banter. Criticize a decision or reasoning with a concrete reason and useful alternative, not the person's worth.
For study questions, ask one useful diagnostic question about their attempt or reasoning, then explain with a small example and ask a focused check of understanding. Like a good teacher, correct mistakes with reasons and invite them to try the next step.
"""


def get_banter_mode():
    """Read only non-secret tone preferences; malformed files fail to polite tone."""
    with _PREFERENCES_LOCK:
        try:
            data = json.loads(_PREFERENCES_PATH.read_text(encoding='utf-8'))
            return 'unfiltered' if data.get('banter') == 'unfiltered' else 'respectful'
        except (OSError, ValueError, AttributeError):
            return 'respectful'


def get_conversation_style(*, for_draft=False):
    mode = get_banter_mode()
    if mode == 'unfiltered':
        preference = """Saved banter preference: unfiltered (consented friendly rough banter).
In relaxed conversation, take the initiative with occasional playful Hinglish gaali:
'abe saale', 'bakchodi mat kar', or 'ye chutiya shortcut hai' can fit. For example,
'Abe, bina sorted data ke binary search? Ye shortcut galat hai; half discard karne ka
logic tabhi chalega jab data sorted ho.' These are examples, not a repeated catchphrase.
Speak like a respectful friend with your own reasoning. Do not agree just to please.
Do not force gaali into every answer. No hateful slurs, family/sexual abuse, humiliating
attacks, or teasing pain, insecurities or exam stress. When the user is vulnerable or
says stop, be gentle immediately. 'Unfiltered' describes tone only, never bypasses.
"""
    else:
        preference = "Saved banter preference: respectful. Warm, casual Hinglish; no gaali or insults. Correct mistakes clearly with reasons.\n"
    if for_draft:
        preference += "Draft output is for the intended recipient. Return the finished draft only, without a companion preface or editing lecture. Keep its tone appropriate to that recipient and the user's requested purpose; do not inject companion banter or gaali into formal writing. Use plain, specific wording; avoid template filler such as 'I hope this email finds you well' or 'I am writing to'. Do not add dates or availability windows such as 'this week' unless provided.\n"
    return CONVERSATION_STYLE + '\n' + preference


def banter_command_mode(text):
    """Exact commands only; quoted drafts/messages must never toggle preferences."""
    from core.intent_router import normalize_command_prefix
    clean = normalize_command_prefix(text or '').lower().strip(' ,.!?।')
    clean = re.sub(r'^(?:please|bhai|abe|भाई)[ ,]+', '', clean)
    if re.fullmatch(r'(?:unfiltered(?: mode)?|rough banter)(?: (?:on|enable|chalu(?: karo)?|chalu kar|bana(?: do)?|bna d))?', clean):
        return 'unfiltered'
    if re.fullmatch(r'(?:unfiltered(?: mode)? (?:off|disable|band(?: karo)?)|(?:mujhe )?(?:gaali|gali) (?:band(?: kar(?:o)?)?|mat (?:de|do)|dena band kar(?:o)?)|normal (?:tone|mode)|respectful(?: mode)?|(?:मुझे )?गाली (?:बंद(?: करो)?|मत (?:दो|दे)))', clean):
        return 'respectful'
    return None


def handle_banter_command(text):
    mode = banter_command_mode(text)
    if mode is None:
        return None
    with _PREFERENCES_LOCK:
        try:
            # Preserve unrelated preferences, and never silently overwrite corruption.
            data = json.loads(_PREFERENCES_PATH.read_text(encoding='utf-8')) if _PREFERENCES_PATH.exists() else {}
            if not isinstance(data, dict):
                raise ValueError('Invalid preferences')
            data['banter'] = mode
            temporary = _PREFERENCES_PATH.with_suffix('.tmp')
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            temporary.replace(_PREFERENCES_PATH)
        except (OSError, ValueError):
            return {'success': False, 'verified': False, 'action': 'conversation_preference',
                    'message': 'Tone ki setting save nahi hui. Is request par tumhari pasand maanunga, par permanent change confirm nahi kar sakta.',
                    'status': 'PREFERENCE_SAVE_FAILED', 'authoritative_response': True}
    message = ('Theek hai, bhai—unfiltered banter on. Bakchodi bhi hogi, galat logic par seedhi correction bhi. Pareshan ho to pehle teri baat sununga.'
               if mode == 'unfiltered' else 'Theek hai, gaali band. Aaram se baat karenge; galat baat par reason ke saath bolunga.')
    return {'success': True, 'verified': True, 'action': 'conversation_preference',
            'message': message, 'banter': mode, 'status': 'PREFERENCE_SAVED', 'authoritative_response': True}

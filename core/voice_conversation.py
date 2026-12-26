"""Explicit conversation controls; never infer pausing from ordinary sentences."""
import re
from core.intent_router import normalize_command_prefix


def conversation_control(text):
    clean = normalize_command_prefix(text or '').lower().strip(' ,.!?।')
    if clean in {'wait', 'wait kar', 'wait karo', 'ab wait kar', 'baad mein baat karte hain',
                 'baad me baat karte hain', 'pause conversation', 'stop listening',
                 'wake word ka wait kar', 'अभी रुको', 'बाद में बात करते हैं', 'सुनना बंद करो'}:
        return 'pause'
    if clean in {'baat karte hain', 'sun raha hai', 'keep listening', 'continue conversation',
                 'start listening', 'बात करते हैं', 'सुनते रहो'}:
        return 'resume'
    return None


def natural_action_reply(result, user_text: str = ""):
    """Change only presentation of an exact verified app result, matching explicit/Devanagari language."""
    message = str(result.get('message', ''))
    if result.get('success') and result.get('verified'):
        lang = "hinglish"
        explicit = False
        if str(user_text or "").strip():
            try:
                from core.language_policy import detect_turn_language
                d = detect_turn_language(user_text)
                lang = d.language
                explicit = d.explicit
            except Exception:
                lang = "hinglish"
        match = re.fullmatch(r'Opened ([^\n]+)\.', message)
        if match:
            if explicit and lang == "english":
                return message
            if lang == "hindi":
                return f'{match.group(1)} खोल दिया।'
            return f'{match.group(1)} khol diya, bhai.'
        match = re.fullmatch(r'The answer is ([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\.', message)
        if match:
            if explicit and lang == "english":
                return message
            if lang == "hindi":
                return f'इसका जवाब {match.group(1)} है।'
            return f'Iska jawab {match.group(1)} hai, bhai.'
    return message

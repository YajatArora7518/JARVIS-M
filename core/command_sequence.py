"""Bounded explicit sequences through the existing verified command pipeline."""
import re
from core.intent_router import classify_intent


def _app_context(text):
    """Bind a short second step only to the app named in this request."""
    pair = re.fullmatch(r"(?:open|launch|start)\s+([a-z ]+?)\s+(?:and(?: then)?|then|aur)\s+(.+)",text.strip().rstrip(".!?"),re.I)
    if not pair:
        return None
    app, task = (x.casefold() for x in pair.groups())
    if app == "calendar" and re.fullmatch(r"(?:show|read)(?: me)? today['’]s (?:calendar|schedule|events|agenda)",task):
        return ["Open Calendar", "today calendar events"]
    if app == "file explorer":
        dest = re.fullmatch(r"(?:navigate to|go to|open) (downloads|documents|pictures|desktop|music|videos)",task)
        if dest:
            return ["Open File Explorer", "navigate to " + dest[1]]
    if app in {"notepad", "gmail", "whatsapp"} and re.fullmatch(
            r"(?:write|draft|prepare|compose) (?:a |an )?(?:short )?(?:note|email|message)",task):
        return ["Open " + pair[1], pair[2]]
    return None


def split_sequence(text):
    if text.startswith('[FILE_UPLOADED] '):
        return None
    if classify_intent(text).get('intent') in {'PERSONAL_ASSISTANT_STATUS', 'CASUAL_CONVERSATION', 'INFORMATIONAL_QUESTION'}:
        return None
    contextual = _app_context(text)
    if contextual:
        return contextual
    # Expand an explicit comma- or conjunction-separated application list ("Open VS Code and Notepad")
    app_list = re.fullmatch(r'(open|launch|start|bring up)\s+([^;\n?]+)', text.strip().rstrip('.!'), re.I)
    if app_list and not re.search(r'["\x27]|\b(?:then|phir|fir|and why|and how|what|check|minimize|maximize|close)\b', app_list[2], re.I):
        targets = [t.strip() for t in re.split(r'\s*,\s*|\s+(?:and|aur)\s+', app_list[2], flags=re.I) if t.strip()]
        if len(targets) >= 2 and all(1 <= len(t.split()) <= 3 for t in targets) and not any(
                re.match(r'(?:open|launch|start|send|call|delete|close|calculate)\s+', t, re.I)
                for t in targets):
            verb = "open" if app_list[1].lower() == "bring up" else app_list[1]
            return [f'{verb} {t}' for t in targets]
    quoted = list(re.finditer(r'"(?:\\.|[^"\\])*"|\x27[^\x27]*\x27', text))
    cuts = [m for m in re.finditer(r'\s*(?:;|\b(?:and then|then|phir|fir|aur|and|फिर|उसके बाद)\b)\s*', text, re.I)
            if not any(q.start() <= m.start() < q.end() for q in quoted)]
    parts, start = [], 0
    for cut in cuts:
        parts.append(text[start:cut.start()].strip(' ,'))
        start = cut.end()
    parts.append(text[start:].strip(' ,'))
    if len(parts) < 2 or not all(parts):
        return None
    # Do not split ordinary prose or a list of app names.
    for part in parts:
        intent = classify_intent(part).get('intent')
        if intent in {'DRAFT_TEXT', 'COMPLEX_PLANNER'}:
            return None
        if intent == 'OTHER':
            from core.command_pipeline import _parse_power_request
            if not _parse_power_request(part):
                return None
    return parts


def execute_sequence(text, source, execute, progress=None):
    parts = split_sequence(text)
    if not parts:
        return None
    if len(parts) > 8:
        return {'success': False, 'verified': False, 'status': 'SEQUENCE_DETAILS_REQUIRED',
                'message': 'Ek request mein 8 tak clear steps do, bhai.'}
    from actions.social_chat import parse_social_command
    for part in parts:
        social = parse_social_command(part, include_whatsapp=True)
        literal_quotes = [q.group(0)[1:-1] for q in re.finditer(r'"[^"\n]+"|\x27[^\x27\n]+\x27', part)]
        send = (social and social.get('action') == 'send') or classify_intent(part).get('intent') == 'WHATSAPP_MESSAGE'
        quoted_payload = bool(literal_quotes) and (not social or social.get('message_text', '').strip('"\x27') in literal_quotes)
        if send and not quoted_payload:
            return {'success': False, 'verified': False, 'status': 'SEQUENCE_DETAILS_REQUIRED',
                    'message': 'Multiple steps mein message ka exact text quotes mein do, taaki agla command message mein na jaye.'}
    return run_sequence_steps(parts, source, execute, progress)


def run_sequence_steps(parts, source, execute, progress=None, previous=None):
    """Resume only remaining commands; previously verified steps are never replayed."""
    results = list(previous or [])
    offset = len(results)
    total = offset + len(parts)
    from core.execution_control import execution_cancelled, command_checkpoint, ExecutionStopped
    for local_index, part in enumerate(parts, 1):
        index = offset + local_index
        try:
            command_checkpoint()
        except ExecutionStopped:
            pass
        if execution_cancelled():
            return {"success": False, "verified": False, "status": "CANCELLED", "action": "command_sequence",
                    "message": f"Cancelled before step {index}/{total}.",
                    "steps": results, "remaining_commands": parts[local_index - 1:]}
        if progress:
            progress(f'Step {index}/{total}: {part}')
        # Missing content must never turn into an external action.
        if index > 1 and re.fullmatch(r"(?:write|draft|prepare|compose) (?:a |an )?(?:short )?(?:note|email|message)",part,re.I):
            result = {"success":False,"verified":False,"requires_clarification":True,
                      "status":"CONTENT_REQUIRED","message": "Note mein kya likhun?" if part.lower().endswith("note")
                      else "Kiske liye aur kya draft karun? Abhi kuch send nahi hua."}
        else:
            result = execute(part, source=source)
        results.append({'step': index, 'command': part, 'result': result})
        if not result.get('success') or not result.get('verified') or result.get('requires_confirmation'):
            return {**result, 'success': False, 'verified': False, 'action': 'command_sequence',
                    'message': f'Step {index}/{total} par ruka: ' + str(result.get('message', 'Result verify nahi hua.'))
                               + ('\nBaaki steps abhi nahi chale: ' + '; '.join(parts[local_index:]) if parts[local_index:] else ''),
                    'steps': results, 'remaining_commands': parts[local_index:], 'status': result.get('status', 'SEQUENCE_STOPPED')}
    from core.voice_conversation import natural_action_reply
    return {'success': True, 'verified': True, 'action': 'command_sequence', 'status': 'COMPLETED',
            'message': '\n'.join(f"{r['step']}. {natural_action_reply(r['result'])}" for r in results), 'steps': results}

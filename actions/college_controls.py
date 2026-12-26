"""Read/pause commands share the existing college tool; writes use review UI."""
import json
from agent.awareness.college_google import CollegeError


def command_action(text):
    text=(text or '').strip().lower()
    commands={'college intelligence status':'intelligence_status','college notices':'notices','college briefing':'briefing',
              'pause college monitoring':'pause_monitoring','resume college monitoring':'resume_monitoring',
              'check college mail':'check_college_mail','college settings':'college_settings','connect college gmail':'college_settings'}
    return commands.get(text)


def run_college_action(action):
    from actions.college_intelligence import get_college_intelligence
    service=get_college_intelligence()
    try:
        operations={'intelligence_status':service.status,'notices':service.notices,'briefing':service.briefing,
                    'pause_monitoring':service.pause,'resume_monitoring':service.resume,'check_college_mail':service.poll}
        if action=='college_settings':
            return {'success':False,'verified':False,'status':'USER_INTERACTION_REQUIRED','message':'Open College Intelligence from the College panel to connect Gmail, configure settings and approve changes.'}
        if action not in operations: raise CollegeError('UNKNOWN_COLLEGE_ACTION')
        data=operations[action]()
        return {'success':True,'verified':True,'status':'OK','action':action,'data':data,'message':json.dumps(data,ensure_ascii=False)}
    except CollegeError as exc:
        return {'success':False,'verified':False,'status':str(exc),'message':str(exc)}

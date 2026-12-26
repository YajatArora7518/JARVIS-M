"""Optional Twilio transport; only a verified, explicitly owned destination."""
import os
import re
import time
from datetime import datetime,timezone
from xml.sax.saxutils import escape
import requests
from agent.awareness.college_google import CollegeError,save_secret,load_secret


class CollegeCaller:
    def __init__(self,service,transport=None):
        self.service=service;self.http=transport or requests.Session()
        self.proof=service.root/'config'/'college_phone_verified.user.json'

    def settings(self):
        cfg={key:os.environ.get('TWILIO_'+key,'').strip() for key in ['ACCOUNT_SID','AUTH_TOKEN','FROM_NUMBER','VERIFY_SERVICE_SID']}
        if not re.fullmatch('AC[0-9a-fA-F]{32}',cfg['ACCOUNT_SID']) or not cfg['AUTH_TOKEN'] or not re.fullmatch(r'\+[1-9]\d{7,14}',cfg['FROM_NUMBER']): raise CollegeError('CALL_PROVIDER_CONFIGURATION_REQUIRED')
        return cfg

    def request(self,method,url,**kwargs):
        cfg=self.settings()
        try:
            response=self.http.request(method,url,auth=(cfg['ACCOUNT_SID'],cfg['AUTH_TOKEN']),timeout=(5,10),allow_redirects=False,**kwargs)
            if response.status_code==429: raise CollegeError('CALL_RATE_LIMITED')
            if not 200<=response.status_code<300: raise CollegeError('CALL_PROVIDER_REJECTED')
            data=response.json()
            if not isinstance(data,dict): raise ValueError()
            return data
        except (requests.RequestException,ValueError): raise CollegeError('CALL_OUTCOME_UNKNOWN') from None

    def verify(self,code=None):
        self.service.permitted('COLLEGE_CALL');cfg=self.service.config();provider=self.settings()
        if not cfg['owns_number'] or not cfg['own_number']: raise CollegeError('OWN_NUMBER_CONSENT_REQUIRED')
        sid=provider['VERIFY_SERVICE_SID']
        if not re.fullmatch('VA[0-9a-fA-F]{32}',sid): raise CollegeError('PHONE_VERIFICATION_CONFIGURATION_REQUIRED')
        base=f'https://verify.twilio.com/v2/Services/{sid}/'
        if code is None:
            result=self.request('POST',base+'Verifications',data={'To':cfg['own_number'],'Channel':'sms'})
            return {'verification_status':result.get('status','unknown')}
        if not re.fullmatch(r'\d{4,10}',str(code)): raise CollegeError('INVALID_VERIFICATION_CODE')
        result=self.request('POST',base+'VerificationCheck',data={'To':cfg['own_number'],'Code':code})
        if result.get('status')!='approved' or result.get('to')!=cfg['own_number']: raise CollegeError('PHONE_VERIFICATION_FAILED')
        save_secret(self.proof,{'number':cfg['own_number'],'account':provider['ACCOUNT_SID'],'verified_at':time.time()})
        return {'verification_status':'approved'}

    def call(self,text):
        self.service.permitted('COLLEGE_CALL');cfg=self.service.config();provider=self.settings();proof=load_secret(self.proof)
        if not cfg['automatic_calls'] or not cfg['owns_number']: raise CollegeError('CALL_CONSENT_REQUIRED')
        if proof.get('number')!=cfg['own_number'] or proof.get('account')!=provider['ACCOUNT_SID']: raise CollegeError('OWN_NUMBER_VERIFICATION_REQUIRED')
        result=self.request('POST',f'https://api.twilio.com/2010-04-01/Accounts/{provider["ACCOUNT_SID"]}/Calls.json',data={
            'To':proof['number'],'From':provider['FROM_NUMBER'],
            'Twiml':'<Response><Say>'+escape('Urgent college notice. '+text[:600])+'</Say></Response>',
            'Timeout':'20','TimeLimit':'60'})
        if not re.fullmatch('CA[0-9a-fA-F]{32}',str(result.get('sid',''))): raise CollegeError('CALL_OUTCOME_UNKNOWN')
        return {'sid':result['sid'],'provider_status':result.get('status','unknown'),'delivered':False}

    def status(self,sid):
        self.service.permitted('COLLEGE_CALL')
        if not re.fullmatch('CA[0-9a-fA-F]{32}',sid): raise CollegeError('INVALID_CALL_REFERENCE')
        provider=self.settings()
        result=self.request('GET',f'https://api.twilio.com/2010-04-01/Accounts/{provider["ACCOUNT_SID"]}/Calls/{sid}.json')
        return {'provider_status':result.get('status','unknown'),'duration':result.get('duration'),
                'delivered':False,'note':'Provider completion does not prove the user heard the notice.'}


def dispatch_urgent_calls(service):
    from actions.college_intelligence import quiet_hours
    cfg=service.config();now=datetime.now(timezone.utc)
    if not cfg['automatic_calls'] or quiet_hours(cfg,now): return
    service.permitted('COLLEGE_CALL')
    with service.lock:
        state=service.state()
        if state['paused'] or time.time()-state.get('last_call_attempt',0)<cfg['call_cooldown_seconds']: return
        for notice in state['notices'].values():
            if notice.get('call') or notice.get('acknowledged') or notice.get('supersedes') or notice.get('cancelled'): continue
            if notice['extraction_status'] not in {'EXTRACTED','APPROVED'} or not notice.get('authenticated') or not notice['urgent'] or not notice.get('start'): continue
            remaining=(datetime.fromisoformat(notice['start'])-now).total_seconds()
            if not 0<remaining<=7200 or notice['category'] not in {'exam','assignment','registration'}: continue
            # Persist an attempt before POST. A timeout/restart can never redial.
            notice['call']={'provider_status':'ATTEMPT_RESERVED','delivered':False}
            state['last_call_attempt']=time.time();service.save(state)
            try: notice['call']=CollegeCaller(service).call(notice['title'])
            except CollegeError as exc: notice['call']={'provider_status':str(exc),'delivered':False}
            service.save(state)
            break

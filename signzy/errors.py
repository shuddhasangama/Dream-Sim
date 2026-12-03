"""Stable public classifications. Provider text belongs only in encrypted evidence."""
import re

# dec3 phone fixes (owner, 3 Dec): every Signzy pause now ends by itself (the guard re-probes after 5, 15, then
# every 60 minutes), so members see one calm line for any pause, never "contact support".
PAUSE_MESSAGE="Verification is paused for a short while. We'll continue automatically."
# Signzy's own wording when the account has no credit left. Preproduction answers HTTP 403
# {"message":"No remaining API credits. Contact support for assistance."} on EVERY API; older answers said
# "Insufficient wallet balance" (402 / 200 envelope). Matched BEFORE any status rule, so a credits answer is
# never mislabelled access_denied ("product not enabled") or authentication_failed.
CREDITS_WORDS=re.compile(r'no remaining (api )?credits?|insufficient (wallet|credits?|balance|funds)|credits? (exhausted|used up|finished)'
                         r'|(wallet|credits?|balance|funds).{0,40}(exhaust\w*|insufficient|empty|not enough|zero|low balance)',re.I)
ACTIONS={
 'credits_exhausted':('operator','Signzy credits are used up. Ask Signzy to add credits; checks resume automatically.',PAUSE_MESSAGE),
 # Legacy code (rows written before 3 Dec): same behaviour as credits_exhausted. New answers never use it.
 'credits_unavailable':('operator','Signzy credits are used up. Ask Signzy to add credits; checks resume automatically.',PAUSE_MESSAGE),
 'payment_required':('operator','Check Signzy account billing and entitlement. The pause re-checks itself and resumes automatically.',PAUSE_MESSAGE),
 'authentication_failed':('operator','Check credentials and sandbox/production environment. The pause re-checks itself after 5, 15 and then every 60 minutes and resumes when the provider accepts the credentials.',PAUSE_MESSAGE),
 'access_denied':('operator','Ask Signzy to enable this product for the configured environment. The pause re-checks itself and resumes automatically.',PAUSE_MESSAGE),
 'rate_limited':('operator','Respect the provider cooldown. Do not replay the attempted request automatically.','The verification provider is busy. Please wait; avoid starting another check.'),
 'invalid_input':('user_or_support','Review the encrypted validation response and correct the source input before a new approved attempt.','Some details could not be accepted. Review your details or contact support.'),
 'no_records_found':('user_or_support','Review source coverage and identity linkage. No record does not prove unemployment or legal clearance.','No matching records were returned. This check has not confirmed your details.'),
 'provider_unavailable':('operator','Check the provider incident and request logs before deciding whether another attempt is safe.','The verification provider is temporarily unavailable. Your check has not been marked failed.'),
 'network_error_outcome_unknown':('operator','Reconcile the request with Signzy logs and billing before any approved retry.','The result could not be confirmed. Please contact support before starting another check.'),
 'invalid_provider_response':('operator','Inspect encrypted evidence and confirm the response contract; do not replay automatically.','The result could not be interpreted. Please contact support before starting another check.'),
 'uidai_unavailable':('operator','UIDAI did not complete the Aadhaar transaction (often temporary, and common in sandbox). The member may start a new link after the cooldown; no automatic retry.','Aadhaar could not be verified right now. This can happen in test mode or when UIDAI is busy. Please try again later.'),
 'session_incomplete':('user','The member did not finish this provider session (left, cancelled, expired or unknown to the provider). Member-scoped: no pause; the member starts a fresh session.',"DigiLocker wasn't finished. Try again."),
 'provider_error':('operator','Inspect the encrypted provider response and request reference; do not automatically resubmit.','The verification could not be completed. Please contact support.')
}
def action(kind):
 owner,next_action,message=ACTIONS.get(kind,ACTIONS['provider_error'])
 return {'error_code':kind,'action_owner':owner,'next_action':next_action,'user_message':message,'retry_automatically':False,'automatic_verification':False}

def classify(status,body):
 body=body if isinstance(body,dict) else {}
 raw_error=body.get('error');error=raw_error if isinstance(raw_error,dict) else {}
 text=' '.join(str(v) for v in (error.get('reason',''),error.get('message',''),raw_error if isinstance(raw_error,str) else '',body.get('reason',''),body.get('message',''))).casefold()
 try:code=int(error.get('statusCode',error.get('status',status)))
 except (ValueError,TypeError):code=status
 kind=None
 if CREDITS_WORDS.search(text):kind='credits_exhausted'   # first: whatever the status (403, 402, 200 envelope)
 elif 'uidai' in text:kind='uidai_unavailable'   # e.g. "Transaction failed at UIDAI": temporary, retry after the cooldown
 elif 'no api key' in text or 'authentication credentials' in text or status==401 or code==401:kind='authentication_failed'
 elif status==402 or code==402:kind='payment_required'
 elif status==403 or code==403:kind='access_denied'
 elif status==429 or code==429:kind='rate_limited'
 elif code==404 and any(w in text for w in ('no record','no matching record','records not found')):kind='no_records_found'
 elif code==400:kind='invalid_input'
 elif code==409 and 'upstream' in text:kind='provider_unavailable'
 elif status and status>=500 or isinstance(code,int) and code>=500:kind='provider_unavailable'
 elif raw_error or status and status>=400:kind='provider_error'
 return {**action(kind),'outcome':'request_failed'} if kind else {}

# dec3 phone fixes (owner, 3 Dec, A3): the owner sees the provider's own error line on a stuck step. Kept short
# and stripped of anything that could be personal: e-mail addresses, links, any run of 4+ digits (Aadhaar,
# phone, PAN digits) and PAN-shaped tokens are replaced; at most 160 characters. Never names or photos: only
# the provider's error/reason/message fields are read, never result fields.
_REDACT=((re.compile(r'[\w.+-]+@[\w-]+(\.[\w-]+)+'),'[email]'),(re.compile(r'https?://\S+'),'[link]'),
         (re.compile(r'\b[A-Z]{5}\d{4}[A-Z]\b',re.I),'[id]'),(re.compile(r'\d[\d\s-]{2,}\d'),'[number]'))
def provider_message(body):
 body=body if isinstance(body,dict) else {}
 raw=body.get('error');error=raw if isinstance(raw,dict) else {}
 for value in (error.get('message'),error.get('reason'),raw if isinstance(raw,str) else None,body.get('message'),body.get('reason')):
  if isinstance(value,str) and value.strip():
   text=' '.join(value.split())
   for pattern,mask in _REDACT:text=pattern.sub(mask,text)
   return text[:160]
 return None

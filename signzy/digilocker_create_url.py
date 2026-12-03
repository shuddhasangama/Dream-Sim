"""DigiLocker consent-link creation using the supplied preproduction contract."""
import re
from urllib.parse import urlsplit

PATH = '/digilocker-v2/createUrl'

def https_url(value):
    if not isinstance(value,str) or len(value)>2048 or any(ord(c)<32 for c in value):
        raise ValueError('A valid HTTPS callback URL is required')
    parsed=urlsplit(value)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment or '<' in value or '>' in value:
        raise ValueError('Use an actual HTTPS callback URL, not the example placeholder')
    return value

LOGO_PATH = '/static/dhashu-logo-on-white.png'   # dark ink on white, served by Dream-Sim

def logo_on_host(url):
    """Our dark-on-white logo on the same https host as the given (callback) URL."""
    return https_url(f'https://{urlsplit(https_url(url)).netloc}{LOGO_PATH}')

def identifier(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,120}',value):
        raise ValueError('Invalid DigiLocker request identifier')
    return value

def payload(values):
    if not isinstance(values,dict) or not {'callbackUrl','internalId','serviceName'} <= values.keys() or set(values)-{'callbackUrl','internalId','serviceName','includePhoto','includePan','returnUrl','logoUrl'}:
        raise ValueError('callbackUrl, internalId and serviceName are required')
    if type(values.get('includePhoto',False)) is not bool:
        raise ValueError('includePhoto must be a boolean')
    if type(values.get('includePan',False)) is not bool:
        raise ValueError('includePan must be a boolean')
    service=values['serviceName']
    if not isinstance(service,str) or not service.strip() or len(service)>120 or any(ord(c)<32 for c in service):
        raise ValueError('Use the service name registered with Signzy')
    # dec3 (P0): after Allow or Cancel Signzy sends the member's browser to successRedirectUrl /
    # failureRedirectUrl. These were the marketing site (https://dhashu.com/), so members landed on
    # the website instead of the app. They are now OUR return page (the callback URL's GET page),
    # which opens the installed app (intent:// on Android, dhashu:// elsewhere) and only shows a web
    # fallback when the app is not installed. The logo is our own dark-on-white file on the API host
    # (the old dhashu.com logo is white and vanished on Signzy's white "Thank you" page).
    back=https_url(values.get('returnUrl') or values['callbackUrl'])
    # No hard-coded website logo any more: without logoUrl, our own logo on the callback's (API) host.
    logo=https_url(values['logoUrl']) if values.get('logoUrl') else logo_on_host(values['callbackUrl'])
    return {'signup':True,'callbackUrl':https_url(values['callbackUrl']),
            'successRedirectUrl':back,'successRedirectTime':'2',
            'failureRedirectUrl':back,'failureRedirectTime':'2',
            'logoVisible':'true','logo':logo,'docType':['ADHAR','PANCR'] if values.get('includePan',False) else ['ADHAR'],'purpose':'kyc',
            'serviceName':service.strip(),'getScope':True,'internalId':identifier(values['internalId']),
            'getBase64Files':False,'getEAadhaarPdf':False,'getEAadhaarJpeg':values.get('includePhoto',False)}

def session(body):
    result=body.get('result') if isinstance(body,dict) else None
    if not isinstance(result,dict):raise ValueError('DigiLocker session response requires review')
    request_id=identifier(result.get('requestId'))
    url=https_url(result.get('url'))
    if urlsplit(url).hostname not in {'api.digitallocker.gov.in','digilocker.meripehchaan.gov.in','digilocker.signzy.tech'}:
        raise ValueError('Unexpected consent-link host; review before opening')
    return request_id,url

def summarize(status,body):
    try:session(body);valid=True
    except ValueError:valid=False
    return {'outcome':'consent_link_created' if status==200 and valid else 'response_received_contract_review_required' if status==200 else 'request_failed_or_unexpected_response',
            'consent_link_received':status==200 and valid,'automatic_verification':False}

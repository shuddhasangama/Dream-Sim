"""Launch catalogue. Only explicitly enabled markets can accept signup."""
CITIES=[
    {'code':'BLR','name':'Bangalore','aliases':['Bengaluru'],'enabled':True},
    {'code':'DEL','name':'Delhi','aliases':['New Delhi'],'enabled':True},
    {'code':'BOM','name':'Mumbai','aliases':['Bombay'],'enabled':True},
    {'code':'HYD','name':'Hyderabad','aliases':[],'enabled':False},
    {'code':'MAA','name':'Chennai','aliases':[],'enabled':False},
    {'code':'CCU','name':'Kolkata','aliases':[],'enabled':False},
    {'code':'PNE','name':'Pune','aliases':[],'enabled':False},
    {'code':'JAI','name':'Jaipur','aliases':[],'enabled':False},
    {'code':'CHD','name':'Chandigarh','aliases':[],'enabled':False},
    {'code':'COK','name':'Kochi','aliases':['Cochin'],'enabled':False},
    {'code':'AMD','name':'Ahmedabad','aliases':[],'enabled':False},
]
def active():return [dict(c) for c in CITIES if c['enabled']]
def display(value):
    """full-journey (admin fix 3): ONE display name per city everywhere (waitlist, users, city
    readiness, invites). Any spelling we know (code, name or alias, e.g. "Bengaluru") shows as the
    canonical name ("Bangalore"); an unknown value is shown as it is. Stored values are not changed."""
    city=find(value)
    return city['name'] if city else value
def code(value):
    city=find(value)
    return city['code'] if city else None
def find(value):
    if not isinstance(value,str):return None
    value=value.strip().casefold()
    return next((dict(c) for c in CITIES if value in [x.casefold() for x in [c['code'],c['name'],*c['aliases']]]),None)

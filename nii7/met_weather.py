"""MET Norway Locationforecast adapter (CC BY 4.0); model estimates, not station readings.
https://api.met.no/weatherapi/locationforecast/2.0/documentation
Identical Moscow requests no more frequently than every three hours.
"""
from datetime import datetime, timezone, timedelta
import json
import math
import urllib.request
import time

URL='https://api.met.no/weatherapi/locationforecast/2.0/compact?lat=55.7558&lon=37.6173'


def _stamp(value):
    try:
        return datetime.strptime(value,'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).timestamp()
    except (ValueError,TypeError):
        raise ValueError('invalid forecast timestamp')


def convert_met(data, now):
    try:
        props=data['properties'];meta=props['meta'];units=meta['units']
        if (units['air_temperature']!='celsius' or units['wind_speed']!='m/s'
                or units['precipitation_amount']!='mm'):
            raise ValueError('unexpected forecast units')
        updated=_stamp(meta['updated_at'])
        if not -900<=now-updated<=12*3600:raise ValueError('stale forecast model')
        series=props['timeseries']
        if not isinstance(series,list) or len(series)>250:raise ValueError('invalid forecast series')
        past=[(_stamp(row['time']),row) for row in series if _stamp(row['time'])<=now]
        if not past:raise ValueError('no current forecast')
        at,row=max(past,key=lambda pair:pair[0])
        if now-at>3*3600:raise ValueError('stale forecast point')
        detail=row['data']['instant']['details']
        hour=row['data']['next_1_hours']
        local=datetime.fromtimestamp(at,timezone(timedelta(hours=3)))
        # Approximate seasonal daylight only; no claim of measured illumination.
        sunrise=(9,8,7,6,5,4,4,5,6,7,8,9)[local.month-1]
        sunset=(16,17,18,20,21,22,22,21,19,18,16,16)[local.month-1]
        day=int(sunrise<=local.hour<sunset)
        symbol=hour.get('summary',{}).get('symbol_code','')
        if symbol.endswith('_day'):day=1
        elif symbol.endswith('_night'):day=0
        for value in (detail['air_temperature'],detail['wind_speed'],hour['details']['precipitation_amount']):
            if type(value) not in (int,float) or not math.isfinite(value):
                raise ValueError('invalid forecast numeric value')
        result={'current_units':{'time':'unixtime','temperature_2m':'°C',
                    'precipitation':'mm','wind_speed_10m':'km/h','is_day':''},
                'current':{'time':int(at),'temperature_2m':detail['air_temperature'],
                    'precipitation':hour['details']['precipitation_amount'],
                    'wind_speed_10m':detail['wind_speed']*3.6,'is_day':day}}
        return result
    except (KeyError,TypeError,IndexError,OverflowError) as error:
        raise ValueError('invalid forecast response') from error


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError('weather redirect refused')


def fetch_met():
    request=urllib.request.Request(URL,headers={
        'User-Agent':'NII7-PETRI/1.0 personal RaspberryPi weather installation',
        'Accept':'application/json'})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect())
    with opener.open(request,timeout=8) as response:
        raw=response.read(65537)
    if len(raw)>65536:raise ValueError('forecast too large')
    return convert_met(json.loads(raw.decode('utf-8')),time.time())

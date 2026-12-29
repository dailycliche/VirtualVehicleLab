# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0

from .model import check
# name -> unit, producer, consumer, min, max. Raw values already engineering units.
CONTRACT={
'clutch_fill':('fraction','gearbox','TCM',0,1),'reduce':('boolean','TCM','ECM',0,1),
'torque_seen':('Nm','ECM','TCM',-200,850),'converter_heat':('kW','converter','oil',0,1500),
'wheel_kW':('kW','driveline','recorder',-300,1500),
'ms':('ms','clock','recorder',0,3600000),
'rpm':('rpm','plant','ECM',0,12000),'map_kPa':('kPa absolute','plant','ECM',0,120),
'maf_g_s':('g/s','sensor','ECM',0,2000),'air_mg':('mg/cyl','plant','recorder',0,2500),
'target':('lambda','ECM','injector',.75,1.2),'wideband':('lambda','plant','ECM',0,10),
'trim_pct':('%','ECM','injector',-20,20),'spark':('deg','ECM','plant',0,45),
'torque_Nm':('Nm','plant','TCM',-200,850),'kW':('kW','plant','recorder',-300,1500),
'idle_cmd':('rpm','ECM','throttle',550,1150),'shift_cmd':('rpm','TCM','gearbox',1600,6100),
'pulse_ms':('ms','ECM','injector',0,350),'iat_C':('deg C','sensor','ECM',-50,100),
'VE':('%','plant','recorder',25,130),'pedal_pct':('%','driver','ECM',0,100),
'throttle_pct':('%','ECM','plant',0,100),'coolant_C':('deg C','plant','ECM',-50,130),
'gear':('index','gearbox','ECM',1,6),'gear_cmd':('index','TCM','gearbox',1,6),
'output_rpm':('rpm','gearbox','TCM',0,16000),'input_rpm':('rpm','gearbox','TCM',0,16000),
'slip_rpm':('rpm','converter','TCM',0,16000),'lock':('boolean','converter','TCM',0,1),
'ATF_C':('deg C','converter','recorder',-50,250),'km_h':('km/h','plant','recorder',0,450),
'accel':('m/s^2','plant','recorder',-20,15)}
def contract(s,rows,dt):
    forced={'pedal_pct'}
    if s in ('Load','Dyno'):forced.update(['rpm','map_kPa','throttle_pct'])
    definitions={}
    faults=[]
    for key,(unit,producer,consumer,lo,hi) in CONTRACT.items():
        definitions[key]=dict(unit=unit,producer='scenario' if key in forced else producer,consumer=consumer,
            source='script' if key in forced else 'synthetic',forced=key in forced,scale=1,offset=0,
            encoding='boolean' if key in ('lock','reduce') else 'number',valid_range=[lo,hi],max_age_ms=dt,age_ms=0,
            expires='next tick',validity='null missing, otherwise range checked')
    for i,r in enumerate(rows):
        check(r['ms']==i*dt and r.keys()==CONTRACT.keys(),'trace contract')
        for k,x in r.items():
            if x is not None and not CONTRACT[k][3]<=x<=CONTRACT[k][4]:faults.append([i,k,'out of range'])
    return definitions,faults


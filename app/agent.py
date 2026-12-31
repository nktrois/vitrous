"""Constrained stdio MCP / CLI bridge. Reuses the application's validation; never reads printer credentials."""
import access
import argparse
import json
import re
import sys
import urllib.error
import urllib.request

import runtime

TOOLS=[
 {'name':'atelier_status','description':'Read the real printer state and its age; refreshes it when a printer is configured. Does not change the machine.','inputSchema':{'type':'object','properties':{},'additionalProperties':False},'annotations':{'readOnlyHint':True}},
 {'name':'atelier_files','description':'List the files in Vitrous and the filaments their sliced plates describe. No free access to the file system.','inputSchema':{'type':'object','properties':{},'additionalProperties':False},'annotations':{'readOnlyHint':True}},
 {'name':'atelier_queue','description':'Read the prepared queue and unconfirmed prints. Nothing starts automatically.','inputSchema':{'type':'object','properties':{},'additionalProperties':False},'annotations':{'readOnlyHint':True}},
 {'name':'atelier_add_queue','description':'Add a sliced 3MF chosen by the user to the queue; does not start the machine.','inputSchema':{'type':'object','properties':{'file_id':{'type':'string','pattern':'^[a-f0-9]{32}$'},'note':{'type':'string','maxLength':500}},'required':['file_id'],'additionalProperties':False}},
 {'name':'atelier_print','description':'Prepare a print request for the owner to review in Vitrous. Sends no file and starts nothing. The owner must confirm the plate, profile, filaments and calibration options in the web interface. Read state and files first; never claim the print started from this tool response.','inputSchema':{'type':'object','properties':{
   'file_id':{'type':'string','pattern':'^[a-f0-9]{32}$'},'queue_id':{'type':'string','pattern':'^[a-f0-9]{32}$'},
   'requested_by_user':{'type':'boolean','const':True},'plate_clear':{'type':'boolean','const':True},'profile_confirmed':{'type':'boolean','const':True},'manual_tools':{'type':'boolean'},
   'leveling':{'type':'boolean','default':True,'description':'Bed levelling before printing. Keep true when the previous calibration or the conditions are unknown.'},
   'flow_calibration':{'type':'boolean','default':False,'description':'Flow calibration before printing, chosen from the filament and the calibration already done.'},
   'calibration_references':{'type':'array','minItems':1,'maxItems':5,'items':{'type':'string','pattern':'^[a-f0-9]{32}$'}},
   'mappings':{'type':'array','minItems':0,'maxItems':4,'items':{'type':'object','properties':{'tool':{'type':'integer','minimum':0,'maximum':3},'slot':{'type':'integer','minimum':1,'maximum':4},'color':{'type':'string','pattern':'^#[a-fA-F0-9]{6}$'}},'required':['tool','slot'],'additionalProperties':False}}},
   'required':['file_id','requested_by_user'],'additionalProperties':False},'annotations':{'readOnlyHint':False,'destructiveHint':False,'idempotentHint':False}},
 {'name': 'atelier_estimate', 'description': 'Estimate preparation separately from slicer printing time, using observed owned starts when comparable. Returns uncertainty and a planning allowance, never a guaranteed deadline. Read-only; no printer command. The owner still confirms any launch in Vitrous.', 'inputSchema': {'type': 'object', 'properties': {'file_id': {'type': 'string', 'pattern': '^[a-f0-9]{32}$'}, 'leveling': {'type': 'boolean', 'default': True}, 'flow_calibration': {'type': 'boolean', 'default': False}, 'preparation_minutes': {'type': 'number', 'minimum': 0, 'maximum': 120}, 'mappings': {'type': 'array', 'maxItems': 4, 'items': {'type': 'object', 'properties': {'tool': {'type': 'integer', 'minimum': 0, 'maximum': 3}, 'slot': {'type': 'integer', 'minimum': 1, 'maximum': 4}, 'color': {'type': 'string', 'pattern': '^#[a-fA-F0-9]{6}$'}}, 'required': ['tool', 'slot'], 'additionalProperties': False}}}, 'required': ['file_id'], 'additionalProperties': False}, 'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True}},
 {'name':'atelier_control','description':'Pause, resume, cancel or light, only when the user explicitly asks. No free movement and no G-code.','inputSchema':{'type':'object','properties':{'action':{'type':'string','enum':['pause','resume','cancel','light-on','light-off']},'requested_by_user':{'type':'boolean','const':True}},'required':['action','requested_by_user'],'additionalProperties':False},'annotations':{'readOnlyHint':False,'destructiveHint':True,'idempotentHint':False}},
 {'name':'atelier_history','description':'Read the observed prints, their results and the commands, confirmed or not.','inputSchema':{'type':'object','properties':{},'additionalProperties':False},'annotations':{'readOnlyHint':True}}
]
TOOLS.extend([
 {'name':'atelier_set_temperatures','description':'Apply only temperature targets the user explicitly asked for; they are confirmed by reading them back. Which nozzles exist and the limits depend on the model: read atelier_status.machine (nozzles, chamber, limits). A missing field stays unchanged; 0 turns that heater off.','inputSchema':{'type':'object','properties':{
  'requested_by_user':{'type':'boolean','const':True},'targets':{'type':'object','minProperties':1,'properties':{**{'t'+str(i):{'type':'number','minimum':0,'maximum':320} for i in range(1,5)},'bed':{'type':'number','minimum':0,'maximum':110},'chamber':{'type':'number','minimum':0,'maximum':65}},'additionalProperties':False}},'required':['requested_by_user','targets'],'additionalProperties':False},'annotations':{'readOnlyHint':False,'destructiveHint':True,'idempotentHint':False}},
 {'name':'atelier_clear_platform','description':'Acknowledge the end of a print only after the user explicitly confirms they removed the part and prepared the plate. Moves no axis.','inputSchema':{'type':'object','properties':{'requested_by_user':{'type':'boolean','const':True},'plate_clear':{'type':'boolean','const':True}},'required':['requested_by_user','plate_clear'],'additionalProperties':False},'annotations':{'readOnlyHint':False,'destructiveHint':True,'idempotentHint':False}}
])

TOOLS.append({'name':'atelier_resolve_launch','description':'Release the lock left by an uncertain start, only after the owner explicitly asks, has checked the plate in person, and the machine reads as idle. Starts nothing. Use the real pending_launch.id from atelier_status.','inputSchema':{'type':'object','properties':{'launch_id':{'type':'string','pattern':'^[a-f0-9]{32}$'},'requested_by_user':{'type':'boolean','const':True},'plate_clear':{'type':'boolean','const':True}},'required':['launch_id','requested_by_user','plate_clear'],'additionalProperties':False},'annotations':{'readOnlyHint':False,'destructiveHint':True,'idempotentHint':False}})



IDENTIFIER={'type':'string','pattern':'^[a-f0-9]{32}$'}
TOOLS.extend([
 {'name':'atelier_calibrations','description':'Read the declared setup and the calibrations the owner confirmed. Neither a request nor a finished print proves a calibration succeeded. Compare plate, nozzles, material and temperatures before reusing one.','inputSchema':{'type':'object','properties':{},'additionalProperties':False},'annotations':{'readOnlyHint':True}},
 {'name':'atelier_diagnostics','description':'Read link freshness, camera, recordings, quotas, free space and ntfy errors. No image and no machine command.','inputSchema':{'type':'object','properties':{},'additionalProperties':False},'annotations':{'readOnlyHint':True}},
 {'name':'atelier_bundle','description':'Prepare the contents list and private link of a print’s export bundle. Images stay out of the MCP answer. A manually selected source is not a proven geometric match. Nothing is sent to a provider or published.','inputSchema':{'type':'object','properties':{'job_id':IDENTIFIER,'source_id':IDENTIFIER},'required':['job_id'],'additionalProperties':False},'annotations':{'readOnlyHint':True}},
 {'name':'atelier_calibration_record','description':'Log only what the owner confirms they did: setup, completed calibration or invalidation. Starts no calibration. The current revision is required; no confirmation is inferred from a machine status or a request.','inputSchema':{'type':'object','properties':{
  'action':{'type':'string','enum':['context','confirm','invalidate']},'confirmed_by_user':{'type':'boolean','const':True},'expected_revision':{'type':'integer','minimum':0},'id':IDENTIFIER,'reason':{'type':'string','maxLength':300},
  'context':{'type':'object','properties':{'plate':{'type':'string','maxLength':120},'nozzles':{'type':'array','minItems':1,'maxItems':4,'items':{'type':'string','maxLength':80}}},'required':['plate','nozzles'],'additionalProperties':False},
  'record':{'type':'object','properties':{'kind':{'type':'string','enum':['leveling','flow']},'performed_at':{'type':'number'},'bed':{'type':'number','minimum':0,'maximum':110},'chamber':{'type':'number','minimum':0,'maximum':65},'head':{'type':'integer','minimum':1,'maximum':4},'material_grade':{'type':'string','maxLength':120},'nozzle_temperature':{'type':'number','minimum':0,'maximum':320},'profile':{'type':'string','maxLength':160},'notes':{'type':'string','maxLength':1000}},'required':['kind'],'additionalProperties':False}
 },'required':['action','confirmed_by_user','expected_revision'],'additionalProperties':False},'annotations':{'readOnlyHint':False,'destructiveHint':False,'idempotentHint':False}}
])

class Bridge:
    def __init__(self):
        self.opener=runtime.local_opener()
    def auth(self):
        # Same data folder as the server: ATELIER_DATA in Docker, the launcher folder on a PC.
        for folder in (access.default_data(),runtime.DATA):
            token=access.read_token(folder)
            if token:return {'Authorization':'Bearer '+token}
        return {}
    def request(self,path,body=None):
        if path=='/api/challenge' and isinstance(body,dict) and body.get('action')=='start':raise ValueError('Starts require the owner to confirm in Vitrous.')
        if not (path in ('/api/bootstrap','/api/plan','/api/status','/api/refresh','/api/files','/api/queue','/api/queue/add','/api/print-requests','/api/history','/api/challenge','/api/action','/api/calibrations','/api/diagnostics','/api/vision/worker','/api/launch-resolution') or re.fullmatch(r'/api/dossiers/job/[a-f0-9]{32}(?:\?source_id=[a-f0-9]{32})?',path)):
            raise ValueError('Local resource refused.')
        headers={'Content-Type':'application/json',**self.auth()}
        if body is not None:headers['X-Atelier-CSRF']=self.request('/api/bootstrap')['csrf']
        request=urllib.request.Request(runtime.API_URL+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
        try:
            with self.opener.open(request,timeout=125) as response:data=response.read(4*1024*1024)
            return json.loads(data)
        except urllib.error.HTTPError as error:
            try:message=json.loads(error.read(65536)).get('error','Operation refused.')
            except Exception:message='Operation refused.'
            raise ValueError(str(message)[:500])
        except (OSError,ValueError):raise ValueError('Vitrous is unavailable. Check its state before trying again.')
    def call(self,name,args):
        tool=next((tool for tool in TOOLS if tool['name']==name),None)
        if not tool or not isinstance(args,dict):raise ValueError('Unknown tool or arguments.')
        schema=tool['inputSchema']
        if set(args)-set(schema['properties']) or set(schema.get('required',[]))-set(args):raise ValueError('Missing or unknown arguments.')
        for key in ('requested_by_user','plate_clear','profile_confirmed','confirmed_by_user'):
            if (key in schema.get('required',[]) or key in args) and args.get(key) is not True:raise ValueError('The explicit request and the required checks are not confirmed.')
        for key in ('file_id','queue_id'):
            if key in args and (not isinstance(args[key],str) or not re.fullmatch('[a-f0-9]{32}',args[key])):raise ValueError('Invalid identifier.')
        if name=='atelier_calibrations':return self.request('/api/calibrations')
        if name=='atelier_resolve_launch':return self.request('/api/launch-resolution',args)
        if name=='atelier_diagnostics':return self.request('/api/diagnostics')
        if name=='atelier_calibration_record':return self.request('/api/calibrations',args)
        if name=='atelier_bundle':
            jid=args.get('job_id');sid=args.get('source_id')
            if not isinstance(jid,str) or not re.fullmatch('[a-f0-9]{32}',jid) or sid is not None and (not isinstance(sid,str) or not re.fullmatch('[a-f0-9]{32}',sid)):raise ValueError('Invalid identifier.')
            return self.request('/api/dossiers/job/'+jid+('?source_id='+sid if sid else ''))
        if name=='atelier_status':
            current=self.request('/api/status')
            if current.get('configured'):
                try:return self.request('/api/refresh',{})
                except ValueError:return self.request('/api/status')
            return current
        if name in ('atelier_files','atelier_queue','atelier_history'):
            return self.request({'atelier_files':'/api/files','atelier_queue':'/api/queue','atelier_history':'/api/history'}[name])
        if name=='atelier_estimate':return self.request('/api/plan',args)
        if name=='atelier_add_queue':return self.request('/api/queue/add',args)
        if name=='atelier_control':
            if args.get('action') not in ('pause','resume','cancel','light-on','light-off'):raise ValueError('Command not allowed.')
            challenge=self.request('/api/challenge',{'action':args['action']})
            return self.request('/api/action',{'challenge':challenge['challenge']})
        if name=='atelier_print':
            mappings=args.get('mappings',[])
            if not isinstance(mappings,list) or len(mappings)>4:raise ValueError('Invalid mappings.')
            for key in ('leveling','flow_calibration'):
                if key in args and type(args[key]) is not bool:raise ValueError('Invalid calibration option.')
            return self.request('/api/print-requests',{'file_id':args['file_id'],'requested_by_user':True,
                                'queue_id':args.get('queue_id'),'mappings':mappings,'manual_tools':args.get('manual_tools') is True,
                                'leveling':args.get('leveling',True),'flow_calibration':args.get('flow_calibration',False),
                                **({'calibration_references':args['calibration_references']} if 'calibration_references' in args else {})})
        if name=='atelier_set_temperatures':
            if not isinstance(args.get('targets'),dict) or not args['targets']:raise ValueError('Give at least one target.')
            challenge=self.request('/api/challenge',{'action':'set-temperatures','targets':args['targets']})
            return self.request('/api/action',{'challenge':challenge['challenge']})
        if name=='atelier_clear_platform':
            challenge=self.request('/api/challenge',{'action':'clear-platform'})
            return self.request('/api/action',{'challenge':challenge['challenge'],'plate_checked':True})
        raise ValueError('Tool unavailable.')


def _rpc(bridge,message):
    mid=message.get('id');method=message.get('method');params=message.get('params') or {}
    if mid is None:return None
    try:
        if method=='initialize':
            requested=params.get('protocolVersion')
            result={'protocolVersion':requested if requested in ('2025-11-25','2025-06-18','2025-03-26','2024-11-05') else '2024-11-05',
                    'capabilities':{'tools':{'listChanged':False}},'serverInfo':{'name':'vitrous','version':runtime.VERSION}}
        elif method=='ping':result={}
        elif method=='tools/list':result={'tools':TOOLS}
        elif method=='tools/call':
            try:result={'content':[{'type':'text','text':json.dumps(bridge.call(params.get('name'),params.get('arguments',{})),ensure_ascii=False)}],'isError':False}
            except ValueError as error:result={'content':[{'type':'text','text':str(error)}],'isError':True}
        else:return {'jsonrpc':'2.0','id':mid,'error':{'code':-32601,'message':'Method not found'}}
        return {'jsonrpc':'2.0','id':mid,'result':result}
    except Exception:return {'jsonrpc':'2.0','id':mid,'error':{'code':-32603,'message':'Local tool unavailable.'}}


def rpc(bridge,message):
    name=(message.get('params') or {}).get('name') if isinstance(message.get('params') or {},dict) else None
    mutation=message.get('method')=='tools/call' and any(t['name']==name and not t.get('annotations',{}).get('readOnlyHint') for t in TOOLS)
    if not mutation or message.get('id') is None:return _rpc(bridge,message)
    if not isinstance(getattr(bridge,'_replies',None),dict):bridge._replies={}
    key=json.dumps(message['id']);fingerprint=json.dumps(message,sort_keys=True)
    if key in bridge._replies:
        before,response=bridge._replies[key]
        if before!=fingerprint:return {'jsonrpc':'2.0','id':message['id'],'error':{'code':-32600,'message':'Command identifier already used.'}}
        return response
    response=_rpc(bridge,message);bridge._replies[key]=(fingerprint,response)
    if len(bridge._replies)>256:del bridge._replies[next(iter(bridge._replies))]
    return response


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--call',choices=[t['name'] for t in TOOLS]);parser.add_argument('--stdio',action='store_true');args=parser.parse_args()
    bridge=Bridge()
    if args.call:
        try:
            raw=sys.stdin.read(65537)
            if len(raw)>65536:raise ValueError('Arguments too large.')
            print(json.dumps(bridge.call(args.call,json.loads(raw or '{}')),ensure_ascii=False))
        except (ValueError,TypeError):print(json.dumps({'error':'Call refused or service unavailable. No automatic retry.'}));sys.exit(1)
    elif args.stdio:
        for line in sys.stdin:
            if len(line)>65536:continue
            try:message=json.loads(line)
            except ValueError:continue
            if not isinstance(message,dict):continue
            response=rpc(bridge,message)
            if response:print(json.dumps(response,ensure_ascii=False),flush=True)
    else:parser.print_help()

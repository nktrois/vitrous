"""The chat model proposes; only the owner's click in the page sends a command."""
import http.client,json,tempfile,threading,time,unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock,patch
import agent,chat,runtime,server
from test_workshop import sliced,state


def call(name,arguments):return {'role':'assistant','content':'','tool_calls':[{'id':'x','type':'function','function':{'name':name,'arguments':json.dumps(arguments)}}]}
def say(text):return {'role':'assistant','content':text}


class FakeModel(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def answer(self,data,status=200):
        raw=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):self.answer({'data':[{'id':'other','state':'not-loaded','type':'llm'},{'id':'local','state':'loaded','type':'llm'},{'id':'embed','type':'embeddings'}]})
    def do_POST(self):
        self.server.requests.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
        self.server.gate.wait(10)
        try:self.answer({'choices':[{'message':self.server.replies.pop(0)}]})
        except OSError:pass


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.model=ThreadingHTTPServer(('127.0.0.1',0),FakeModel);self.model.daemon_threads=True
        self.model.requests=[];self.model.replies=[];self.model.gate=threading.Event();self.model.gate.set()
        threading.Thread(target=self.model.serve_forever,daemon=True).start()
        self.setting=patch.object(runtime,'CHAT_URL',f'http://127.0.0.1:{self.model.server_port}');self.setting.start()
        self.app=server.App(self.tmp.name,False);self.chat=self.app.chat
        self.app.state=state('printing','part.3mf')
        self.chat.bridge=Mock();self.chat.bridge.call.return_value={'confirmed':True}
    def tearDown(self):
        self.model.gate.set();self.app.close();self.setting.stop();self.model.shutdown();self.model.server_close();self.tmp.cleanup()
    def wait(self):
        end=time.time()+10
        while time.time()<end:
            current=self.chat.public()
            if not current['running']:return current
            time.sleep(.01)
        self.fail('chat still running')
    def ask(self,*replies,text='fixture'):
        self.model.replies+=replies;self.chat.send({'text':text});return self.wait()

    def test_reads_run_and_their_result_reaches_the_model(self):
        self.chat.bridge.call.return_value={'state':{'state':'printing'},'empty':None}
        result=self.ask(call('atelier_status',{}),say('Printing.'))
        self.chat.bridge.call.assert_called_once_with('atelier_status',{})
        self.assertEqual(result['items'][-1]['text'],'Printing.');self.assertIsNone(result['pending'])
        self.assertEqual(json.loads(self.model.requests[1]['messages'][-1]['content']),{'state':{'state':'printing'}})
        self.assertEqual(self.model.requests[0]['model'],'local')

    def test_every_action_waits_for_one_click_and_runs_once(self):
        for name in chat.ACTIONS:self.assertNotIn(name,chat.READS)
        result=self.ask(call('atelier_control',{'action':'pause','requested_by_user':True}))
        self.chat.bridge.call.assert_not_called()
        card=result['pending'];self.assertNotIn('arguments',card);self.assertEqual(card['details'],[['Fichier','part.3mf']])
        self.model.replies.append(say('Paused.'))
        self.chat.decide({'id':card['id'],'accept':True})
        self.assertEqual(self.wait()['items'][-2]['outcome'],'done')
        self.chat.bridge.call.assert_called_once_with('atelier_control',{'action':'pause','requested_by_user':True})
        with self.assertRaises(ValueError):self.chat.decide({'id':card['id'],'accept':True})
        self.assertEqual(self.chat.bridge.call.call_count,1)

    def test_refusal_wrong_id_expiry_and_new_message_send_nothing(self):
        card=self.ask(call('atelier_control',{'action':'cancel'}))['pending'];self.assertTrue(card['danger'])
        for body in ({'id':'wrong','accept':True},{'id':card['id'],'accept':'yes'},{'accept':True}):
            with self.assertRaises(ValueError):self.chat.decide(body)
        self.model.replies.append(say('Fine.'));self.chat.decide({'id':card['id'],'accept':False})
        self.assertEqual(self.wait()['items'][-2]['outcome'],'refused')
        card=self.ask(call('atelier_control',{'action':'cancel'}))['pending'];self.chat.pending['expires_at']=0
        with self.assertRaises(ValueError):self.chat.decide({'id':card['id'],'accept':True})
        self.ask(call('atelier_control',{'action':'cancel'}))
        self.assertIsNone(self.ask(say('Dropped.'))['pending'])
        self.chat.bridge.call.assert_not_called()

    def test_a_card_for_another_print_is_never_sent(self):
        card=self.ask(call('atelier_control',{'action':'cancel'}))['pending']
        self.app.state=state('printing','next.3mf');self.model.replies.append(say('Changed.'))
        self.chat.decide({'id':card['id'],'accept':True})
        self.assertEqual(self.wait()['items'][-2]['outcome'],'cancelled');self.chat.bridge.call.assert_not_called()

    def test_second_action_unknown_tool_and_bad_arguments_are_refused(self):
        both=call('atelier_control',{'action':'light-on'});both['tool_calls']+=call('atelier_control',{'action':'cancel'})['tool_calls']
        self.assertEqual(self.ask(both)['pending']['title'],'Allumer l’éclairage')
        for bad in (call('shell',{}),call('atelier_resolve_launch',{}),call('atelier_calibration_record',{}),call('atelier_control',{'action':'start'}),
                    call('atelier_set_temperatures',{'targets':{'bed':900}}),call('atelier_set_temperatures',{'targets':{'gcode':1}}),
                    call('atelier_print',{'file_id':'../../x'}),call('atelier_add_queue',{})):
            with self.subTest(bad=bad):
                self.assertIsNone(self.ask(bad,say('No.'))['pending'])
                self.assertTrue(self.model.requests[-1]['messages'][-1]['content'].startswith('Refused'))
        self.chat.bridge.call.assert_not_called()

    def test_unconfirmed_command_is_reported_and_not_repeated(self):
        for effect in ({'return_value':{'confirmed':False}},{'side_effect':ValueError('busy')},{'side_effect':RuntimeError()}):
            self.chat.bridge.call=Mock(**effect)
            card=self.ask(call('atelier_set_temperatures',{'targets':{'bed':60}}))['pending']
            self.model.replies.append(say('Check it.'));self.chat.decide({'id':card['id'],'accept':True})
            self.assertIn(self.wait()['items'][-2]['outcome'],('uncertain','error'));self.assertEqual(self.chat.bridge.call.call_count,1)

    def test_confirmations_are_hidden_from_the_model_and_print_only_requests(self):
        text=json.dumps([t['function']['parameters'] for t in chat.tools()])
        for field in chat.OWNER_FIELDS:self.assertNotIn(field,text)
        path=Path(self.tmp.name)/'source';sliced(path);fid=self.app.store.register(path,'fixture.3mf')
        real=agent.Bridge()
        with patch.object(real,'request',side_effect=lambda path,body:self.app.store.request_print(body)),patch.object(self.app,'client') as client:
            self.chat.bridge=real
            card=self.ask(call('atelier_print',{'file_id':fid,'mappings':[{'tool':0,'slot':1}]}))['pending']
            self.model.replies.append(say('Review it.'));self.chat.decide({'id':card['id'],'accept':True});result=self.wait()
        client.assert_not_called();self.assertTrue(result['items'][-2]['queue'])
        self.assertTrue(self.app.store.queue()[0]['owner_approval_required']);self.assertIsNone(self.app.store.pending_launch())

    def test_the_same_print_request_is_not_offered_twice(self):
        path=Path(self.tmp.name)/'source';sliced(path);fid=self.app.store.register(path,'fixture.3mf')
        same={'file_id':fid,'mappings':[{'tool':0,'slot':1}]}
        self.app.store.request_print({**same,'requested_by_user':True})
        for arguments in (same,{'file_id':fid},{**same,'leveling':True}):
            with self.subTest(arguments=arguments):
                self.assertIsNone(self.ask(call('atelier_print',arguments),say('Already there.'))['pending'])
                self.assertIn('already waits in the queue',self.model.requests[-1]['messages'][-1]['content'])
        for change in ({'mappings':[{'tool':0,'slot':2}]},{'leveling':False},{'flow_calibration':True}):
            with self.subTest(change=change):
                card=self.ask(call('atelier_print',{**same,**change}))['pending'];self.assertIsNotNone(card)
                self.model.replies.append(say('No.'));self.chat.decide({'id':card['id'],'accept':False});self.wait()
        self.assertEqual(len(self.app.store.queue()),1)

    def test_stop_discards_the_answer_and_history_survives_a_restart(self):
        self.ask(say('Kept.'));self.model.gate.clear();self.model.replies.append(call('atelier_control',{'action':'cancel'}))
        self.chat.send({'text':'stop me'});self.assertFalse(self.chat.stop()['running']);self.model.gate.set();time.sleep(.1)
        self.assertIsNone(self.chat.public()['pending'])
        again=chat.Chat(self.app,Mock());self.assertEqual(again.public()['items'][1]['text'],'Kept.')
        self.assertEqual(self.chat.clear()['items'],[]);self.assertEqual(chat.Chat(self.app,Mock()).public()['items'],[])

    def test_context_always_answers_tool_calls_and_starts_with_the_user(self):
        self.ask(call('atelier_control',{'action':'pause'}));self.chat.pending=None
        rows=self.chat.context();self.assertEqual([r['role'] for r in rows],['system','user','assistant','tool'])
        for number in range(80):self.chat.add({'role':'user' if number%2==0 else 'assistant','content':'x'})
        self.assertEqual(self.chat.context()[1]['role'],'user')

    def test_endless_tool_calls_and_unreachable_model_end_with_an_error(self):
        self.assertTrue(self.ask(*[call('atelier_queue',{})]*chat.MAX_ROUNDS)['error'])
        self.chat.url='http://127.0.0.1:9';self.chat.catalog=([],0.0)
        self.assertFalse(self.chat.models()['available'])
        with self.assertRaises(ValueError):self.chat.send({'text':'hello'})

    def test_http_needs_csrf_and_a_page_origin_and_agents_cannot_reach_it(self):
        web=server.Server(('127.0.0.1',0),self.app);threading.Thread(target=web.serve_forever,daemon=True).start()
        def post(path,body,**headers):
            c=http.client.HTTPConnection('127.0.0.1',web.server_port,timeout=30)
            c.request('POST',path,json.dumps(body),{'Content-Type':'application/json',**headers});r=c.getresponse();r.read();c.close();return r.status
        try:
            csrf={'X-Atelier-CSRF':self.app.csrf};origin={'Origin':f'http://127.0.0.1:{web.server_port}'}
            for path in ('/api/chat/send','/api/chat/decide','/api/chat/stop','/api/chat/clear','/api/chat/server'):
                self.assertEqual(post(path,{}),403);self.assertEqual(post(path,{},**csrf),403)
                self.assertEqual(post(path,{},**csrf,Origin='http://evil.example'),403)
            self.assertEqual(post('/api/chat/stop',{},**csrf,**origin),200)
        finally:web.shutdown();web.server_close()
        with self.assertRaises(ValueError):agent.Bridge().request('/api/chat/decide',{})


    def slicer(self):
        result=Mock();result.catalog={'profiles':{'petg-x':{'family':'PETG','name':'Some PETG @X','enabled_for_preparation':True},'off':{'family':'PLA','name':'Off','enabled_for_preparation':False}}}
        return result
    def add_model(self):
        import struct
        v=[(0,0,0),(10,0,0),(0,10,0),(0,0,10)];data=bytearray(80)+struct.pack('<I',4)
        for face in ((0,2,1),(0,1,3),(1,2,3),(0,3,2)):
            data+=struct.pack('<3f',0,0,0)+b''.join(struct.pack('<3f',*v[i]) for i in face)+b'\0\0'
        path=Path(self.tmp.name)/'part.stl';path.write_bytes(data);return self.app.store.register(path,'part.stl')

    def test_slicing_is_offered_only_with_a_slicer_and_waits_for_a_click(self):
        self.ask(say('No slicer.'))
        self.assertNotIn('vitrous_slice',[t['function']['name'] for t in self.model.requests[-1]['tools']])
        fid=self.add_model();request={'file_id':fid,'slot':4,'profile':'petg-x','quality':'strong','supports':'tree'}
        self.assertIn('Refused',self.refused(request))
        slicer=self.chat.local_slicer=self.slicer();self.app.state['slots']=[{'slot':1,'material':'ASA','color':'#111111','loaded':True},{'slot':4,'material':'PETG','color':'#2E54DD','loaded':True}]
        for change in ({'slot':1},{'slot':2},{'profile':'off'},{'slot':None,'profile':'off'},{'then_print':'yes'},{'quality':'best'},{'supports':'yes'},{'file_id':'0'*32},{'path':'x'}):
            with self.subTest(change=change):self.assertIn('Refused',self.refused({**request,**change}))
        slicer.call.assert_not_called()
        card=self.ask(call('vitrous_slice',request))['pending']
        self.assertIn(['Matière','PETG · Some PETG'],card['details']);self.assertIn(['Dimensions','10 × 10 × 10 mm'],card['details'])
        self.assertIn('petg-x: PETG',self.model.requests[-1]['messages'][0]['content']);slicer.call.assert_not_called()
        done=Path(self.tmp.name)/'done.3mf';sliced(done);ready=self.app.store.register(done,'ready.3mf')
        slicer.call.side_effect=lambda name,arguments:{'atelier_slicer_stage':{'model':'library-x.stl','parts':[{'part_id':'part-001'}]},'atelier_slicer_prepare':{},'atelier_slicer_publish':{'file_id':ready}}[name]
        self.model.replies.append(say('Ready.'));self.chat.decide({'id':card['id'],'accept':True});result=self.wait()
        self.assertEqual(result['items'][-2]['outcome'],'done')
        prepared=slicer.call.call_args_list[1].args[1]
        self.assertEqual(prepared['assignments'],[{'part_id':'part-001','slot':4,'profile':'petg-x','color':'#2E54DD'}]);self.assertEqual((prepared['quality'],prepared['supports']),('strong','tree'))
        answer=json.loads(self.model.requests[-1]['messages'][-1]['content']);self.assertEqual((answer['file_id'],answer['mappings']),(ready,[{'tool':3,'slot':4}]))
        self.chat.bridge.call.assert_not_called()
        # One click may also cover the print request, which still has to be started from the queue.
        card=self.ask(call('vitrous_slice',{**request,'then_print':True}))['pending'];self.assertEqual(card['details'][-1][0],'Ensuite')
        self.model.replies.append(say('Requested.'));self.chat.decide({'id':card['id'],'accept':True});result=self.wait()
        self.chat.bridge.call.assert_called_once_with('atelier_print',{'file_id':ready,'mappings':[{'tool':3,'slot':4}],'requested_by_user':True})
        self.assertTrue(result['items'][-2]['queue']);self.assertEqual(result['items'][-2]['outcome'],'done');self.assertIn('waits in the queue',self.model.requests[-1]['messages'][-1]['content'])
        # The request exists: give the slot, not the zero-based numbers that would invite a second request.
        answer=json.loads(self.model.requests[-1]['messages'][-1]['content']);self.assertEqual(answer['slot'],4);self.assertNotIn('mappings',answer)
        self.chat.bridge.call.side_effect=ValueError('Queue full.')
        card=self.ask(call('vitrous_slice',{**request,'then_print':True}))['pending'];self.model.replies.append(say('Failed.'))
        self.chat.decide({'id':card['id'],'accept':True});result=self.wait();self.chat.bridge.call.side_effect=None
        self.assertEqual(result['items'][-2]['outcome'],'error');self.assertIn('Queue full',self.model.requests[-1]['messages'][-1]['content'])
    def refused(self,arguments):
        self.assertIsNone(self.ask(call('vitrous_slice',arguments),say('Sorry.'))['pending'])
        return self.model.requests[-1]['messages'][-1]['content']

    def test_a_file_other_than_the_one_named_never_gets_a_card(self):
        other=Path(self.tmp.name)/'other.3mf';sliced(other);wrong=self.app.store.register(other,'prepared-old.3mf')
        asked='print C:\\Users\\x\\My_Part.stl in PETG';self.ask(say('No slicer. Is prepared-old.3mf the right one?'),text=asked)
        for text in (asked,'yes'):
            for name in ('atelier_print','atelier_add_queue'):
                with self.subTest(text=text,name=name):
                    self.assertIsNone(self.ask(call(name,{'file_id':wrong}),say('Sorry.'),text=text)['pending'])
                    self.assertIn('asked for My_Part.stl',self.model.requests[-1]['messages'][-1]['content'])
        self.app.store.annotate(wrong,{'title':'my part · PETG · Solide'})
        self.assertTrue(self.ask(call('atelier_print',{'file_id':wrong}),text=asked)['pending'])
        self.app.store.annotate(wrong,{'title':'Something'})
        self.assertTrue(self.ask(call('atelier_print',{'file_id':wrong}),text='use prepared-old.3mf')['pending'])

    def test_ollama_beside_vitrous_gets_its_own_format_and_a_large_enough_context(self):
        seen=[]
        class Ollama(FakeModel):
            def do_GET(self):
                if self.path=='/api/tags':self.answer({'models':[{'name':'small:3b','capabilities':['completion','tools']},{'name':'eyes','capabilities':['vision']},{'name':'hidden','capabilities':['tools']}]})
                elif self.path=='/api/ps':self.answer({'models':[]})
                else:self.answer({},404)
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers['Content-Length'])));seen.append((self.path,body))
                first=len(seen)==1
                self.answer({'message':{'role':'assistant','content':'' if first else 'Ready.','tool_calls':[{'function':{'name':'atelier_status','arguments':{}}}] if first else []}})
        fake=ThreadingHTTPServer(('127.0.0.1',0),Ollama);fake.daemon_threads=True;threading.Thread(target=fake.serve_forever,daemon=True).start()
        try:
            with patch.object(runtime,'EXCLUDED_MODELS',frozenset({'hidden'})):
                self.assertEqual(self.chat.configure({'url':f'http://127.0.0.1:{fake.server_port}'})['models'],1)
                self.assertEqual(self.chat.models()['default'],'small:3b')
                self.chat.bridge.call.return_value={'state':'ready'};self.assertEqual(self.ask()['items'][-1]['text'],'Ready.')
        finally:fake.shutdown();fake.server_close()
        path,body=seen[1];self.assertEqual(path,'/api/chat');self.assertEqual(body['options']['num_ctx'],chat.OLLAMA_CONTEXT)
        self.assertEqual(body['messages'][-2]['tool_calls'][0]['function']['arguments'],{})
        self.assertEqual(body['messages'][-1],{'role':'tool','content':'{"state": "ready"}','tool_name':'atelier_status'})

    def test_long_library_is_shortened_with_the_named_file_first_and_old_readings_dropped(self):
        files=[{'id':f'{i:032x}','name':f'plate-{i}.3mf','sha256':'f'*64,'info':{'sliced':True,'tools':[{'tool':3,'material':'PETG','color':'#111111'}],'estimated_seconds':600}} for i in range(90)]
        self.chat.bridge.call.return_value={'files':files}
        self.ask(call('atelier_files',{}),say('Found.'),text='print plate-77.3mf')
        sent=self.model.requests[-1]['messages'][-1]['content'];rows=json.loads(sent)
        self.assertEqual(([row['name'] for row in rows['files']],rows['not_shown']),(['plate-77.3mf'],89));self.assertIn('atelier_print',rows['hint']);self.assertLess(len(sent),700)
        self.ask(call('atelier_files',{}),say('Missing.'),text='print absent.stl')
        missing=json.loads(self.model.requests[-1]['messages'][-1]['content']);self.assertNotIn('files',missing);self.assertIn('No file has the name',missing['hint'])
        self.ask(call('atelier_files',{}),say('Here they are.'),text='which files do I have?')
        sent=self.model.requests[-1]['messages'][-1]['content'];rows=json.loads(sent)
        self.assertEqual((len(rows['files']),rows['not_shown']),(chat.MAX_FILES,90-chat.MAX_FILES))
        self.assertNotIn('sha256',sent);self.assertEqual(rows['files'][1]['filaments'],['T4 PETG #111111']);self.assertLess(len(sent),6000)
        self.ask(say('Yes.'),text='thanks')
        self.assertIn('old reading removed',[m['content'] for m in self.model.requests[-1]['messages'] if m['role']=='tool'][-1])

    def test_a_small_model_may_give_a_file_name_and_leave_out_obvious_choices(self):
        slicer=self.chat.local_slicer=self.slicer();fid=self.add_model();request={'file_id':'part','profile':'petg-x','quality':'strong'}
        petg=lambda slot:{'slot':slot,'material':'PETG','color':'#2E54DD','loaded':True}
        self.app.state['slots']=[{'slot':1,'material':'ASA','color':'#111111','loaded':True},petg(4)]
        card=self.ask(call('vitrous_slice',request),text='slice part.stl in PETG')['pending']
        for row in (['Fichier','part.stl'],['Emplacement','4'],['Supports','Arborescents']):self.assertIn(row,card['details'])
        kept=self.chat.pending['arguments'];self.assertEqual((kept['file_id'],kept['slot'],kept['supports']),(fid,4,'tree'))
        # Two slots fit, or none: the owner chooses.
        for slots,words in (([petg(2),petg(4)],'Slots 2, 4'),([],'No slot holds')):
            self.app.state['slots']=slots;self.assertIn(words,self.refused(request))
        # An unknown or ambiguous name, or a model where a sliced plate is needed, never picks a file.
        self.app.state['slots']=[petg(4)];self.assertIn('no file with this name',self.refused({**request,'file_id':'par'}))
        for name in ('atelier_print','atelier_add_queue'):
            for given in ('part.stl',fid):
                with self.subTest(name=name,given=given):
                    self.assertIsNone(self.ask(call(name,{'file_id':given}),say('Slice it first.'))['pending'])
                    self.assertIn('not sliced yet',self.model.requests[-1]['messages'][-1]['content'])
        self.add_model();self.assertIn('Several files',self.refused(request));slicer.call.assert_not_called()
        plate=Path(self.tmp.name)/'hook.3mf';sliced(plate);ready=self.app.store.register(plate,'hook.3mf')
        self.assertTrue(self.ask(call('atelier_print',{'file_id':'hook.3mf'}),text='print hook.3mf')['pending']);self.assertEqual(self.chat.pending['arguments']['file_id'],ready)
        card=self.ask(call('atelier_print',{'file_id':'hook.3mf','leveling':False}),text='print hook.3mf')['pending'];self.assertIn(['Nivellement du plateau','Désactivé'],card['details'])

    def test_slicing_and_printing_in_one_reply_share_one_card(self):
        self.chat.local_slicer=self.slicer();self.add_model();self.app.state['slots']=[{'slot':4,'material':'PETG','color':'#2E54DD','loaded':True}]
        both=call('vitrous_slice',{'file_id':'part.stl','profile':'petg-x','quality':'strong'})
        for name,expected in (('part.stl',True),('other.stl',None)):
            with self.subTest(name=name):
                both['tool_calls'][1:]=call('atelier_print',{'file_id':name})['tool_calls']
                card=self.ask(both,text='slice part.stl in PETG and print it')['pending']
                self.assertEqual(self.chat.pending['arguments'].get('then_print'),expected);self.assertEqual(card['details'][-1][0]=='Ensuite',bool(expected))
        self.chat.bridge.call.assert_not_called()

    def test_the_model_is_told_which_named_file_exists(self):
        fid=self.add_model();self.ask(say('Which material?'),text='print part.stl')
        sent=self.model.requests[-1]['messages'][-1]['content'];self.assertTrue(sent.startswith('print part.stl'));self.assertIn(fid,sent);self.assertIn('not sliced yet',sent)
        self.assertEqual(self.chat.public()['items'][0]['text'],'print part.stl')
        self.ask(say('Missing.'),text='print absent.stl');self.assertIn('no file is named exactly absent.stl',self.model.requests[-1]['messages'][-1]['content'])
        self.ask(say('Hello.'),text='hello');self.assertEqual(self.model.requests[-1]['messages'][-1]['content'],'hello')

    def test_the_result_of_an_action_stays_short(self):
        self.ask(call('atelier_control',{'action':'light-off'}))
        self.chat.bridge.call.return_value={'confirmed':True,'state':{'state':'printing','light':'close','slots':[1,2],'nozzles':[20]}}
        self.model.replies.append(say('Off.'));self.chat.decide({'id':self.chat.public()['pending']['id'],'accept':True});self.wait()
        self.assertEqual(json.loads(self.model.requests[-1]['messages'][-1]['content']),{'confirmed':True,'state':{'state':'printing','light':'close'}})

    def test_a_worker_on_another_computer_slices_and_goes_offline(self):
        import slicer_pc
        relay=self.chat.pc_slicer;profiles={'petg-x':{'family':'PETG','name':'Some PETG'}}
        self.assertFalse(self.chat.public()['slicing'])
        for bad in ({'action':'poll'},{'action':'poll','profiles':{'../x':{'family':'P','name':'P'}}},{'action':'run','profiles':{}},{'action':'complete','id':'x','result':{}}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):relay.worker(bad)
        self.assertEqual(relay.worker({'action':'poll','profiles':profiles}),{'task':None})
        self.assertTrue(self.chat.public()['slicing']);self.assertEqual(self.chat.profiles()['petg-x']['family'],'PETG')
        with self.assertRaises(ValueError):relay.call('atelier_print',{})
        import importlib.util
        path=Path(__file__).resolve().parents[2]/'tools/slicer_worker.py'
        spec=importlib.util.spec_from_file_location('slicer_worker_test',path);worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)
        pc=Mock();pc.catalog={'profiles':{'petg-x':{'family':'PETG','name':'Some PETG','enabled_for_preparation':True}}}
        for outcome in ({'model':'a.stl','parts':[]},ValueError('Bad part.')):
            pc.call.side_effect=[outcome];done=[]
            def ask():
                try:done.append(relay.call('atelier_slicer_stage',{'file_id':'a'*32}))
                except ValueError as error:done.append(str(error))
            thread=threading.Thread(target=ask);thread.start();end=time.time()+5
            while not worker.cycle(pc,lambda _,body:relay.worker(json.loads(json.dumps(body)))) and time.time()<end:time.sleep(.01)
            thread.join(5);self.assertEqual(done,['Bad part.' if isinstance(outcome,ValueError) else outcome])
        relay.seen=0;self.assertFalse(self.chat.public()['slicing'])
        with self.assertRaises(ValueError):relay.call('atelier_slicer_stage',{})
        with self.assertRaises(ValueError):worker.cycle(pc,lambda _,body:relay.worker({'action':'complete','id':'late','result':{}}))

    def test_slicing_failure_is_reported_and_nothing_is_published(self):
        fid=self.add_model();slicer=self.chat.local_slicer=self.slicer();slicer.call.side_effect=ValueError('Engine changed.')
        self.app.state['slots']=[{'slot':4,'material':'PETG','color':None,'loaded':True}]
        card=self.ask(call('vitrous_slice',{'file_id':fid,'slot':4,'profile':'petg-x','quality':'strong','supports':'none'}))['pending']
        self.model.replies.append(say('Failed.'));self.chat.decide({'id':card['id'],'accept':True})
        self.assertEqual(self.wait()['items'][-2]['outcome'],'error');self.assertEqual(slicer.call.call_count,1)

    def test_owner_chooses_the_server_in_the_interface_and_the_key_stays_with_it(self):
        url=self.chat.url
        saved=self.chat.configure({'url':url+'/v1','key':'secret-token'})
        self.assertEqual((saved['url'],saved['key_set'],saved['models']),(url,True,2));self.assertNotIn('secret-token',json.dumps(saved)+json.dumps(self.chat.public()))
        self.assertTrue(self.chat.configure({'url':url,'key':''})['key_set'])
        for bad in ('https://api.example.com','http://8.8.8.8:1','http://169.254.169.254','ftp://10.0.0.1',5):
            with self.subTest(url=bad),self.assertRaises(ValueError):self.chat.configure({'url':bad})
        self.assertEqual(self.chat.url,url)
        again=chat.Chat(self.app,Mock());self.assertEqual((again.url,again.key,again.origin),(url,'secret-token','interface'))
        with patch.object(self.chat,'models',return_value={'models':[]}):self.assertFalse(self.chat.configure({'url':'10.42.7.21:1234'})['key_set'])
        self.assertEqual(self.chat.url,'http://10.42.7.21:1234')
        self.chat.configure({'url':''});self.assertFalse(self.chat.public()['configured']);self.assertIsNone(chat.Chat(self.app,Mock()).url)


class ChatSettingsTests(unittest.TestCase):
    def test_only_private_model_servers_are_accepted_and_off_by_default(self):
        self.assertIsNone(runtime.settings_from({})['CHAT_URL'])
        for url in ('http://127.0.0.1:1234','http://192.0.2.1:1234','http://192.168.1.4:1234','http://100.64.0.9:1234','http://desk:1234','https://desk.example.ts.net'):
            self.assertEqual(runtime.settings_from({'ATELIER_CHAT_URL':url})['CHAT_URL'],url)
        for url in ('https://api.example.com','http://8.8.8.8:1234','http://user:pw@127.0.0.1:1234','http://127.0.0.1:1234/a/../b','http://127.0.0.1:1234/a?b=c','https://api.example.com/v1','file:///x'):
            with self.subTest(url=url),self.assertRaises(ValueError):runtime.settings_from({'ATELIER_CHAT_URL':url})
    def test_model_server_may_publish_its_api_under_a_prefix(self):
        for url,expected in (('http://127.0.0.1:1234/v1','http://127.0.0.1:1234'),('http://127.0.0.1:1234/v1/','http://127.0.0.1:1234'),
                             ('http://127.0.0.1:10100/inference/v1','http://127.0.0.1:10100/inference'),('http://desk:10100/inference','http://desk:10100/inference')):
            self.assertEqual(runtime.settings_from({'ATELIER_CHAT_URL':url})['CHAT_URL'],expected)
        seen=[]
        class Model(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                seen.append(self.path);found=self.path=='/inference/v1/models'
                body=json.dumps({'data':[{'id':'local:long-identifier','name':'Readable name'}]} if found else {}).encode()
                self.send_response(200 if found else 404);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        web=ThreadingHTTPServer(('127.0.0.1',0),Model);threading.Thread(target=web.serve_forever,daemon=True).start()
        with tempfile.TemporaryDirectory() as folder,patch.object(runtime,'CHAT_URL',f'http://127.0.0.1:{web.server_port}/inference'):
            app=server.App(folder,False)
            try:self.assertEqual(app.chat.models()['models'],[{'name':'local:long-identifier','loaded':None,'label':'Readable name'}])
            finally:app.close();web.shutdown();web.server_close()
        self.assertEqual(seen,['/inference/api/v0/models','/inference/api/tags','/inference/v1/models'])
    def test_disabled_chat_refuses_messages(self):
        with tempfile.TemporaryDirectory() as folder:
            app=server.App(folder,False)
            try:
                self.assertFalse(app.chat.public()['configured'])
                with self.assertRaises(ValueError):app.chat.send({'text':'hello'})
            finally:app.close()


if __name__=='__main__':unittest.main()

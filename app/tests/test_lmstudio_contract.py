import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]


class LMStudioContractTests(unittest.TestCase):
    def test_examples_leave_model_choice_to_host_and_default_to_readonly(self):
        for name in sorted(p.name for p in (ROOT/'app/agents/examples').glob('*.json')):
            config=json.loads((ROOT/'app/agents/examples'/name).read_text())
            self.assertEqual(len(config['mcpServers']), 1)
            entry=next(iter(config['mcpServers'].values()))
            self.assertIn('--stdio',entry['args'])
            self.assertIn('--read-only',entry['args'])
            self.assertNotIn('model',entry)
            self.assertNotIn('headers',entry)
            if entry['command']=='ssh':
                self.assertIn('StrictHostKeyChecking=yes',entry['args'])
                self.assertIn('BatchMode=yes',entry['args'])

    def test_stdio_initialization_catalog_and_help_need_no_model_or_printer(self):
        messages=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-11-25'}},
                  {'jsonrpc':'2.0','method':'notifications/initialized'},
                  {'jsonrpc':'2.0','id':2,'method':'tools/list'},
                  {'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'atelier_help','arguments':{}}}]
        process=subprocess.run([sys.executable,'-B',str(ROOT/'app/agents/server.py'),'--stdio','--read-only'],
            input='\n'.join(json.dumps(m) for m in messages)+'\n',capture_output=True,text=True,encoding='utf-8',timeout=10)
        self.assertEqual(process.returncode,0,process.stderr)
        replies=[json.loads(line) for line in process.stdout.splitlines()]
        self.assertEqual([r['id'] for r in replies],[1,2,3])
        names={t['name'] for t in replies[1]['result']['tools']}
        self.assertIn('atelier_status',names)
        self.assertNotIn('atelier_print',names)
        self.assertNotIn('atelier_control',names)
        self.assertFalse(replies[2]['result']['isError'])

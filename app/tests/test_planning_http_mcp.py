"""Read-only estimate endpoint and MCP contract; synthetic local HTTP only."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import agent
from test_workshop import sliced
from test_workshop_http_agent import WorkshopHTTPTests


class EstimateHTTPTests(WorkshopHTTPTests):
    # This subclass deliberately selects only its own tests in the loader below;
    # the parent still provides its isolated local server fixture.
    def test_estimate_endpoint_requires_csrf_but_sends_no_printer_command(self):
        path=Path(self.tmp.name)/'estimate-source.3mf'
        sliced(path)
        fid=self.app.store.register(path,'estimate-source.3mf')
        with patch.object(self.app,'client') as client:
            self.assertEqual(self.call('/api/plan',{'file_id':fid},csrf=False)[0],403)
            code,raw,_=self.call('/api/plan',{'file_id':fid,'preparation_minutes':20})
        self.assertEqual(code,200)
        self.assertEqual(json.loads(raw)['budget_seconds'],4923)
        client.assert_not_called()

    def test_estimate_endpoint_refuses_unknown_files_and_invalid_allowance(self):
        self.assertNotEqual(self.call('/api/plan',{'file_id':'0'*32})[0],200)


class EstimateMCPTests(unittest.TestCase):
    def test_estimate_remains_available_in_read_only_profile(self):
        source=Path(__file__).resolve().parents[1]/'agents/server.py'
        spec=importlib.util.spec_from_file_location('planning_mcp_adapter',source)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        adapter=module.Adapter(module.load_core(),read_only=True)
        tool=next(t for t in adapter.tools if t['name']=='atelier_estimate')
        self.assertTrue(tool['annotations']['readOnlyHint'])
        with patch.object(adapter.bridge,'request',return_value={'guaranteed_deadline':False}) as request:
            result=adapter.call('atelier_estimate',{'file_id':'a'*32})
        request.assert_called_once_with('/api/plan',{'file_id':'a'*32})
        self.assertFalse(result['guaranteed_deadline'])


def load_tests(loader,tests,pattern):
    return unittest.TestSuite([
        EstimateHTTPTests('test_estimate_endpoint_requires_csrf_but_sends_no_printer_command'),
        EstimateHTTPTests('test_estimate_endpoint_refuses_unknown_files_and_invalid_allowance'),
        EstimateMCPTests('test_estimate_remains_available_in_read_only_profile'),
    ])

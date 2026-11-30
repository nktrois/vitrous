"""Two Vitrous MCP servers must not publish colliding tool names to a client."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[2]


class ToolPrefixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec=importlib.util.spec_from_file_location('vitrous_tool_prefix_test',ROOT/'app/agents/server.py')
        cls.module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        cls.core=cls.module.load_core()

    def companion(self, **kwargs):
        with mock.patch.object(self.module,'remote_companion',return_value=True):
            return self.module.Adapter(self.core,preparation_only=True,**kwargs)

    def test_combined_catalog_has_unique_names_without_mutating_shared_definitions(self):
        control=self.module.Adapter(self.core)
        original=[tool['name'] for tool in control.tools]
        companion=self.companion(tool_prefix='prep_')
        combined=original+[tool['name'] for tool in companion.tools]
        self.assertEqual(len(combined),len(set(combined)))
        self.assertIn('prep_atelier_slicer_prepare',combined)
        self.assertNotIn('prep_atelier_print',combined)
        self.assertEqual([tool['name'] for tool in self.module.Adapter(self.core).tools],original)
        self.assertTrue(set(original)&{tool['name'] for tool in self.companion().tools})

    def test_alias_dispatch_uses_canonical_tool_and_preserves_result_data(self):
        adapter=self.companion(tool_prefix='prep_')
        result={'filename':'atelier_slicer_prepare.stl','printer_commands':0}
        with mock.patch.object(self.module.Preparation,'call',return_value=result) as call:
            self.assertIs(adapter.call('prep_atelier_slicer_catalog',{}),result)
        call.assert_called_once_with('atelier_slicer_catalog',{})
        with self.assertRaisesRegex(ValueError,'not available'):
            adapter.call('atelier_slicer_catalog',{})
        with self.assertRaises(ValueError): adapter.call('prep_atelier_slicer_catalog',{'unrecognised':True})

    def test_help_guide_instructions_and_prompt_point_to_exposed_names(self):
        adapter=self.companion(tool_prefix='prep_')
        help=adapter.call('prep_atelier_help',{})
        self.assertEqual(help['next_tool'],'prep_atelier_files')
        self.assertEqual(help['next_tools'],['prep_atelier_files','prep_atelier_slicer_catalog'])
        self.assertIn('prep_atelier_slicer_prepare',help['guide'])
        self.assertIn('atelier_status',help['guide'])
        initialize=adapter.dispatch({'jsonrpc':'2.0','id':1,'method':'initialize','params':{}})
        self.assertIn('prep_atelier_help',initialize['result']['instructions'])
        self.assertIn('separate control server',initialize['result']['instructions'])
        prompt=adapter.dispatch({'jsonrpc':'2.0','id':2,'method':'prompts/get','params':{'name':'preparer_impression','arguments':{'objectif':'atelier_files.stl'}}})
        self.assertIn('prep_atelier_files',prompt['result']['messages'][0]['content']['text'])
        self.assertIn('"atelier_files.stl"',prompt['result']['messages'][0]['content']['text'])
        self.assertEqual(json.loads(adapter.resource('atelier://capabilities'))['tool_prefix'],'prep_')

    def test_prefix_does_not_expand_permission_or_accept_unexposed_aliases(self):
        adapter=self.companion(tool_prefix='prep_',read_only=True)
        for name in ('prep_atelier_print','atelier_print','prep_atelier_slicer_prepare'):
            with self.subTest(name=name),self.assertRaises(ValueError): adapter.call(name,{})
        self.assertTrue(all(tool.get('annotations',{}).get('readOnlyHint') for tool in adapter.tools))

    def test_alias_keeps_mutating_request_deduplication(self):
        adapter=self.companion(tool_prefix='prep_')
        request={'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'prep_atelier_slicer_stage','arguments':{'file_id':'a'*32}}}
        with mock.patch.object(self.module.Preparation,'call',return_value={'printer_commands':0}) as call:
            first=adapter.dispatch(request)
            self.assertFalse(first['result']['isError'])
            self.assertEqual(adapter.dispatch(request),first)
        call.assert_called_once()
        conflicting={**request,'params':{'name':'prep_atelier_slicer_stage','arguments':{'file_id':'b'*32}}}
        self.assertIn('error',adapter.dispatch(conflicting))

    def test_invalid_prefixes_fail_closed(self):
        for prefix in ('../','two words','1bad','x'*21,'é'):
            with self.subTest(prefix=prefix),self.assertRaises(ValueError): self.companion(tool_prefix=prefix)

"""Preparation agents can read and slice, with no physical or queue mutation tools."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]


class PreparationProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=ROOT/'app/agents/server.py'
        spec=importlib.util.spec_from_file_location('preparation_profile_adapter_test',path)
        cls.module=importlib.util.module_from_spec(spec);spec.loader.exec_module(cls.module)
        cls.core=cls.module.load_core()

    def test_remote_companion_leaves_reading_to_the_control_server(self):
        from unittest import mock
        with mock.patch.object(self.module,'remote_companion',return_value=True):
            adapter=self.module.Adapter(self.core,preparation_only=True)
        names=[tool['name'] for tool in adapter.tools]
        self.assertEqual(names[0],'atelier_help')
        self.assertEqual(names[1],'atelier_files')
        self.assertTrue(all(name.startswith('atelier_slicer_') for name in names[2:]))
        self.assertNotIn('atelier_status',names)
        self.assertEqual(adapter.call('atelier_help',{})['next_tool'],'atelier_files')
        with mock.patch.object(self.module.Preparation,'request',return_value=b'{"files": []}') as remote:
            self.assertEqual(adapter.call('atelier_files',{}),{'files':[]})
        remote.assert_called_once_with('/api/files')

    def test_context_and_slicing_share_a_profile_without_machine_actions(self):
        adapter=self.module.Adapter(self.core,preparation_only=True)
        names={tool['name'] for tool in adapter.tools}
        self.assertTrue({'atelier_help','atelier_context','atelier_files','atelier_status',
                         'atelier_slicer_stage','atelier_slicer_inspect','atelier_slicer_prepare','atelier_slicer_publish'}<=names)
        self.assertFalse(adapter.capabilities()['physical_controls'])
        self.assertTrue(adapter.capabilities()['preparation_only'])
        forbidden={tool['name'] for tool in self.core.TOOLS if not tool.get('annotations',{}).get('readOnlyHint')}
        self.assertFalse(names&forbidden)
        for name in forbidden:
            with self.subTest(tool=name),self.assertRaisesRegex(ValueError,'not available'):
                adapter.call(name,{})

    def test_readonly_still_removes_slicing_mutations(self):
        adapter=self.module.Adapter(self.core,read_only=True,preparation_only=True)
        self.assertTrue(all(tool.get('annotations',{}).get('readOnlyHint') for tool in adapter.tools))
        for name in ('atelier_slicer_stage','atelier_slicer_prepare','atelier_slicer_publish'):
            with self.subTest(tool=name),self.assertRaises(ValueError):adapter.call(name,{})
        self.assertFalse(adapter.capabilities()['physical_controls'])

    def test_full_profile_remains_explicitly_available(self):
        adapter=self.module.Adapter(self.core)
        self.assertIn('atelier_print',{tool['name'] for tool in adapter.tools})
        self.assertTrue(adapter.capabilities()['physical_controls'])

    def test_cli_preparation_profile_cannot_publish_printer_commands(self):
        process=subprocess.run([sys.executable,'-B',str(ROOT/'app/agents/server.py'),'--describe','--preparation-only'],
            capture_output=True,text=True,encoding='utf-8',check=True,timeout=10)
        result=json.loads(process.stdout)
        names={tool['name'] for tool in result['tools']}
        self.assertIn('atelier_slicer_prepare',names)
        self.assertIn('atelier_files',names)
        self.assertNotIn('atelier_print',names)
        self.assertNotIn('atelier_control',names)
        self.assertFalse(result['physical_controls'])

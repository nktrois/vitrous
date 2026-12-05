"""Structured estimates for a neutral cable-clip file, without any real printer."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from library import Store, estimates
from storage import Store as OriginalStore
from test_preparation import fixture


def model(folder, metadata=None, plate=None):
    fixture(folder, supports='none')
    path = folder/'ready.3mf'
    with zipfile.ZipFile(path) as archive:
        entries = {item.filename:archive.read(item.filename) for item in archive.infolist()}
    entries['Metadata/plate_1.json'] = json.dumps(plate or {'bbox_objects':[]}).encode()
    entries['Metadata/slice_info.config'] = (metadata or '<root><plate><metadata key="index" value="1"/><metadata key="prediction" value="2469"/><metadata key="weight" value="6.97"/><filament id="2" type="ASA" color="#1B1B1B" used_g="6.97"/></plate></root>').encode()
    settings = json.loads(entries['Metadata/project_settings.config'])
    settings['printer_settings_id'] = 'Flashforge Creator 5 Pro 0.4 nozzle'
    entries['Metadata/project_settings.config'] = json.dumps(settings).encode()
    with zipfile.ZipFile(path,'w') as archive:
        for name,value in entries.items():
            archive.writestr(name,value)
    return path


class StructuredEstimateTests(unittest.TestCase):
    def test_xml_supplies_missing_mass_time_and_explicit_tool_index(self):
        with tempfile.TemporaryDirectory() as data:
            result = estimates(model(Path(data)))
            self.assertEqual(result['estimated_seconds'],2469)
            self.assertEqual(result['filament_g'],6.97)
            self.assertEqual(result['filaments'],[{'tool':1,'grams':6.97}])
            self.assertEqual(result['printer_profile'],'Flashforge Creator 5 Pro 0.4 nozzle')

    def test_existing_json_estimates_keep_precedence(self):
        with tempfile.TemporaryDirectory() as data:
            result = estimates(model(Path(data),plate={'prediction':120,'filament':[{'id':3,'used_g':'4.5'}]}))
            self.assertEqual(result['estimated_seconds'],120)
            self.assertEqual(result['filament_g'],4.5)
            self.assertEqual(result['filaments'],[{'tool':2,'grams':4.5}])

    def test_invalid_xml_numbers_do_not_invent_weight_or_tool(self):
        with tempfile.TemporaryDirectory() as data:
            result = estimates(model(Path(data),metadata='<root><plate><metadata key="prediction" value="NaN"/><metadata key="weight" value="-1"/><filament id="99" used_g="-3"/></plate></root>'))
            self.assertIsNone(result['filament_g'])
            self.assertIsNone(result['estimated_seconds'])
            self.assertEqual(result['filaments'],[])

    def test_xml_entity_definitions_are_not_used_as_estimates(self):
        with tempfile.TemporaryDirectory() as data:
            result = estimates(model(Path(data),metadata='<!DOCTYPE root [<!ENTITY fake "6.97">]><root><plate><filament id="2" used_g="&fake;"/></plate></root>'))
            self.assertIsNone(result['filament_g'])
            self.assertEqual(result['filaments'],[])

    def test_existing_partial_cache_is_enriched_once_without_changing_the_file(self):
        with tempfile.TemporaryDirectory() as data:
            root = Path(data)
            path = model(root)
            old = OriginalStore(root/'data')
            fid = old.register(path,'clip_cable.3mf')
            before = old.file(fid)[1].read_bytes()
            with old.db() as db:
                info = json.loads(db.execute('SELECT info FROM files WHERE id=?',(fid,)).fetchone()[0])
                info.update(estimated_seconds=60,filament_g=None,filaments=[],printer_profile=None,estimate_version=1)
                db.execute('UPDATE files SET info=? WHERE id=?',(json.dumps(info),fid))
            new = Store(root/'data')
            row, stored = new.file(fid)
            self.assertEqual(stored.read_bytes(),before)
            self.assertEqual(row['info']['filament_g'],6.97)
            self.assertEqual(row['info']['filaments'],[{'tool':1,'grams':6.97}])
            self.assertEqual(row['info']['estimated_seconds'],2469)
            with patch('library.estimates',side_effect=AssertionError('Cache read twice')):
                Store(root/'data')

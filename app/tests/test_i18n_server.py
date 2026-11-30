"""Server-side English for notifications."""
import unittest
from unittest.mock import patch

import i18n
import runtime


class ServerTranslationTests(unittest.TestCase):
    def test_french_stays_french_by_default(self):
        with patch.object(runtime, 'LANGUAGE', 'fr'):
            self.assertEqual(i18n.translate('Impression terminée'), 'Impression terminée')

    def test_english_exact_and_with_values(self):
        with patch.object(runtime, 'LANGUAGE', 'en'):
            self.assertEqual(i18n.translate('Impression terminée'), 'Print finished')
            self.assertEqual(i18n.translate('Vitrous : retour à la normale'), 'Vitrous: back to normal')
            self.assertEqual(i18n.translate('Le fichier attend du PETG, l’imprimante annonce du PLA.'),
                             'The file expects PETG; the printer reports PLA.')
            self.assertEqual(i18n.translate('support-camera.3mf'), 'support-camera.3mf')

    def test_push_uses_the_server_language(self):
        import server, tempfile
        with tempfile.TemporaryDirectory() as folder, patch.object(runtime, 'LANGUAGE', 'en'):
            app = server.App(folder, False)
            try:
                app.automations.push = {'enabled': True, 'topic': 'synthetic', 'token': ''}
                with patch('automation.local_request') as send:
                    app.automations.send_push('Impression terminée', 'support.3mf')
                self.assertEqual(send.call_args[0][2]['title'], 'Print finished')
            finally:
                app.close()


if __name__ == '__main__':
    unittest.main()

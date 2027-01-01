"""Exécuter python -m unittest test_cache depuis backend, sans clé réelle."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from fastapi.testclient import TestClient

with patch("groq.Groq"):
    import main


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.api = TestClient(main.app, raise_server_exceptions=False)
        self.addCleanup(self.api.close)
        mock = patch.object(main.client.chat.completions, "create")
        self.create = mock.start()
        self.addCleanup(mock.stop)
        self.message = self.create.return_value.choices[0].message
        self.message.content = '{"intro_blog": "La citadelle"}'

    def tearDown(self):
        for handler in (main.get_city_details, main._generate_recommendation):
            handler.cache_clear()

    def test_fiche_par_ville_et_meteo(self):
        for ville, meteo in [("Liège", "pluie"), ("Liège", "pluie"),
                             ("Liège", "soleil"), ("Namur", "soleil")]:
            result = self.api.get(f"/city-details/{ville}", params={"weather": meteo})
            self.assertEqual(result.json()["intro_blog"], "La citadelle")
        self.assertEqual(self.create.call_count, 3)

    def test_ouvertures_simultanees(self):
        debut = Barrier(4)

        def ouvrir(_):
            debut.wait(timeout=5)
            return self.api.get("/city-details/Namur?weather=soleil").json()

        with ThreadPoolExecutor(max_workers=4) as pool:
            fiches = list(pool.map(ouvrir, range(4)))
        self.assertEqual(fiches, [{"intro_blog": "La citadelle"}] * 4)
        self.create.assert_called_once()

    def test_fiche_invalide_puis_relance(self):
        self.message.content = "{"
        url = "/city-details/Namur?weather=pluie"
        self.assertGreaterEqual(self.api.get(url).status_code, 500)
        self.message.content = '{"intro_blog": "Namur"}'
        for _ in range(2):
            self.assertEqual(self.api.get(url).json(), {"intro_blog": "Namur"})
        self.assertEqual(self.create.call_count, 2)

    def test_description_par_categorie_sans_memoriser_le_repli(self):
        self.create.side_effect = TimeoutError()
        self.assertIn("Wallonia", main.get_ai_recommendation("Dinant", "Culture"))
        self.create.side_effect = None
        self.message.content = "Dinant"
        for categorie in ("Culture", "Culture", "Nature"):
            self.assertEqual(main.get_ai_recommendation("Dinant", categorie), "Dinant")
        self.assertEqual(self.create.call_count, 3)

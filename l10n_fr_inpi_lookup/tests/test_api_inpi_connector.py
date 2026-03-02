# Copyright 2024 Le Filament (https://le-filament.com)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)

from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

from requests.exceptions import (
    ConnectionError as RequestsConnectionError,
)
from requests.exceptions import (
    HTTPError,
    RequestException,
)

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

from ..inpi.inpi_models import (
    InpiActivite,
    InpiAdresse,
    InpiAdresseEntreprise,
    InpiContent,
    InpiDescriptionEtablissement,
    InpiEtablissement,
    InpiFormality,
    InpiIdentiteEntrepreneur,
    InpiIdentiteEntreprise,
    InpiIdentitePersonneMorale,
    InpiIdentitePersonnePhysique,
    InpiNatureCreation,
    InpiPersone,
    InpiPersonneMorale,
    InpiPersonnePhysique,
    InpiResponse,
    RolePourEntreprise,
)

LOGGER_PATH = "odoo.addons.l10n_fr_inpi_lookup.models.api_inpi_connector"


class TestApiInpi(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write(
            {
                "inpi_url": "https://registre-national-entreprises.inpi.fr/api",
                "inpi_user": "test_user",
                "inpi_pass": "test_pass",
                "inpi_timeout": 10,
            }
        )
        cls.api_inpi = cls.env["api.inpi"].create({"company_id": cls.company.id})

    def _make_mock_response(self, json_data, headers=None, raise_error=None):
        mock_resp = MagicMock()
        mock_resp.json.return_value = json_data
        mock_resp.headers = headers or {}
        if raise_error:
            mock_resp.raise_for_status.side_effect = raise_error
        else:
            mock_resp.raise_for_status.return_value = None
        return mock_resp

    def _make_inpi_response(self, **kwargs):
        defaults = {
            "id": "1",
            "siren": "123456789",
            "updatedAt": datetime(2024, 1, 1, 12, 0, 0),
            "nombreRepresentantsActifs": 1,
            "nombreEtablissementsOuverts": 1,
            "formality": None,
        }
        defaults.update(kwargs)
        return InpiResponse(**defaults)

    # ------------------------------------------------------
    # _compute_country
    # ------------------------------------------------------

    def test_compute_country(self):
        self.assertEqual(
            self.api_inpi._compute_country("31000"),
            self.env.ref("base.fr").id,
        )
        self.assertEqual(
            self.api_inpi._compute_country("97400"),
            self.env.ref("base.re").id,
        )
        self.assertEqual(
            self.api_inpi._compute_country("98800"),
            self.env.ref("base.nc").id,
        )
        self.assertEqual(
            self.api_inpi._compute_country(None),
            self.env.ref("base.fr").id,
        )
        self.assertEqual(
            self.api_inpi._compute_country("974"),
            self.env.ref("base.fr").id,
        )

    # ------------------------------------------------------
    # _call_api / api_get / api_post
    # ------------------------------------------------------

    @patch(f"{LOGGER_PATH}.requests.get")
    def test_api_get_success(self, mock_get):
        mock_get.return_value = self._make_mock_response(
            {"ok": True}, headers={"X-Test": "1"}
        )
        data, headers = self.api_inpi.api_get("https://example.com/test")
        self.assertEqual(data, {"ok": True})
        self.assertEqual(headers["X-Test"], "1")

    @patch(f"{LOGGER_PATH}.requests.post")
    def test_api_post_success(self, mock_post):
        mock_post.return_value = self._make_mock_response({"token": "abc"})
        data, _headers = self.api_inpi.api_post("https://example.com/login")
        self.assertEqual(data, {"token": "abc"})

    @patch(f"{LOGGER_PATH}.requests.get")
    def test_call_api_exceptions(self, mock_get):
        mock_get.side_effect = RequestsConnectionError("Connection refused")
        with self.assertLogs(LOGGER_PATH, level="ERROR"):
            with self.assertRaises(RequestsConnectionError):
                self.api_inpi.api_get("https://example.com/fail")

        mock_get.side_effect = RequestException("Generic request error")
        with self.assertLogs(LOGGER_PATH, level="ERROR"):
            with self.assertRaises(RequestException):
                self.api_inpi.api_get("https://example.com/fail")

        mock_get.side_effect = ValueError("Unexpected error")
        with self.assertRaises(ValueError):
            self.api_inpi.api_get("https://example.com/fail")

    # ------------------------------------------------------
    # _generate_access_token
    # ------------------------------------------------------

    def test_generate_access_token_missing_credentials(self):
        company_no_creds = self.env["res.company"].create({"name": "No Creds"})
        api_no_creds = self.env["api.inpi"].create({"company_id": company_no_creds.id})
        with self.assertRaises(UserError):
            api_no_creds._generate_access_token()

    @patch(f"{LOGGER_PATH}.JWT.decode")
    @patch(f"{LOGGER_PATH}.requests.post")
    def test_generate_access_token_success(self, mock_post, mock_jwt_decode):
        exp_ts = int((datetime.now() + timedelta(hours=1)).timestamp())
        mock_post.return_value = self._make_mock_response({"token": "valid.jwt.token"})
        mock_jwt_decode.return_value = {"exp": exp_ts}

        self.api_inpi._generate_access_token()
        self.assertEqual(self.api_inpi.access_token, "valid.jwt.token")
        self.assertEqual(
            self.api_inpi.token_validity_date,
            datetime.fromtimestamp(exp_ts),
        )

    @patch(f"{LOGGER_PATH}.requests.post")
    def test_generate_access_token_api_error_payload(self, mock_post):
        mock_post.return_value = self._make_mock_response({"error": "Invalid login"})
        with self.assertRaises(UserError):
            self.api_inpi._generate_access_token()

    @patch(f"{LOGGER_PATH}.requests.post")
    def test_generate_access_token_http_error(self, mock_post):
        mock_post.return_value = self._make_mock_response(
            {}, raise_error=HTTPError("401 Unauthorized")
        )
        with self.assertLogs(LOGGER_PATH, level="ERROR"):
            with self.assertRaises(UserError):
                self.api_inpi._generate_access_token()

    # ------------------------------------------------------
    # _get_data (token refresh + pagination)
    # ------------------------------------------------------

    @patch(f"{LOGGER_PATH}.JWT.decode")
    @patch(f"{LOGGER_PATH}.requests.post")
    @patch(f"{LOGGER_PATH}.requests.get")
    def test_get_data_with_token_generation_and_pagination(
        self, mock_get, mock_post, mock_jwt_decode
    ):
        exp_ts = int((datetime.now() + timedelta(hours=1)).timestamp())
        mock_post.return_value = self._make_mock_response({"token": "new_token"})
        mock_jwt_decode.return_value = {"exp": exp_ts}

        mock_get.side_effect = [
            self._make_mock_response(
                [{"siren": "111111111"}],
                headers={"pagination-page": "1", "pagination-max-page": "2"},
            ),
            self._make_mock_response(
                [{"siren": "222222222"}],
                headers={"pagination-page": "2", "pagination-max-page": "2"},
            ),
            self._make_mock_response(
                [],
                headers={"pagination-page": "3", "pagination-max-page": "2"},
            ),
        ]

        res = self.api_inpi._get_data("/companies")
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["siren"], "111111111")
        self.assertEqual(res[1]["siren"], "222222222")
        self.assertEqual(self.api_inpi.access_token, "new_token")

    @patch(f"{LOGGER_PATH}.requests.get")
    def test_get_data_invalid_pagination_headers(self, mock_get):
        self.api_inpi.write(
            {
                "access_token": "existing_token",
                "token_validity_date": datetime.today() + timedelta(days=1),
            }
        )
        mock_get.return_value = self._make_mock_response(
            {"siren": "123456789"},
            headers={"pagination-page": "invalid", "pagination-max-page": "NaN"},
        )
        res = self.api_inpi._get_data("/companies/123456789")
        self.assertEqual(res, {"siren": "123456789"})

    # ------------------------------------------------------
    # Helpers statiques
    # ------------------------------------------------------

    def test_get_siret(self):
        p_nic = InpiPersonneMorale(
            identite=InpiIdentitePersonneMorale(
                entreprise=InpiIdentiteEntreprise(siren="123456789", nicSiege="00012")
            )
        )
        self.assertEqual(self.api_inpi._get_siret(p_nic), "12345678900012")

        p_ets = InpiPersonneMorale(
            identite=InpiIdentitePersonneMorale(
                entreprise=InpiIdentiteEntreprise(siren="123456789", nicSiege=None)
            ),
            etablissementPrincipal=InpiEtablissement(
                descriptionEtablissement=InpiDescriptionEtablissement(
                    siret="12345678900099"
                )
            ),
        )
        self.assertEqual(self.api_inpi._get_siret(p_ets), "12345678900099")
        self.assertIsNone(self.api_inpi._get_siret(None))

    def test_get_name(self):
        pm = InpiPersonneMorale(
            identite=InpiIdentitePersonneMorale(
                entreprise=InpiIdentiteEntreprise(denomination="LE FILAMENT")
            )
        )
        self.assertEqual(self.api_inpi._get_name(pm, True), "LE FILAMENT")

        pp = InpiPersonnePhysique(
            identite=InpiIdentitePersonnePhysique(
                entrepreneur=InpiIdentiteEntrepreneur(
                    descriptionPersonne=InpiPersone(
                        nom="DUPONT", prenoms=["Jean", "Paul"]
                    )
                )
            )
        )
        self.assertEqual(self.api_inpi._get_name(pp, False), "DUPONT Jean Paul")

        p_unknown = InpiPersonneMorale(
            identite=InpiIdentitePersonneMorale(entreprise=None)
        )
        self.assertEqual(self.api_inpi._get_name(p_unknown, True), "Nom inconnu")

    def test_get_siege(self):
        ets_siege_prin = InpiEtablissement(
            descriptionEtablissement=InpiDescriptionEtablissement(
                rolePourEntreprise=RolePourEntreprise.SIEGE_ETS_PRIN.value
            )
        )
        ets_other = InpiEtablissement(
            descriptionEtablissement=InpiDescriptionEtablissement(
                rolePourEntreprise="99"
            )
        )
        ets_siege_sec = InpiEtablissement(
            descriptionEtablissement=InpiDescriptionEtablissement(
                rolePourEntreprise=RolePourEntreprise.SIEGE.value
            )
        )
        ets_siege_ferme = InpiEtablissement(
            descriptionEtablissement=InpiDescriptionEtablissement(
                rolePourEntreprise=RolePourEntreprise.SIEGE_FERME.value
            )
        )

        p1 = InpiPersonneMorale(
            etablissementPrincipal=ets_siege_prin, autresEtablissements=[]
        )
        self.assertEqual(self.api_inpi._get_siege(p1), ets_siege_prin)

        p2 = InpiPersonneMorale(
            etablissementPrincipal=ets_other,
            autresEtablissements=[ets_other, ets_siege_sec],
        )
        self.assertEqual(self.api_inpi._get_siege(p2), ets_siege_sec)

        p3 = InpiPersonneMorale(
            etablissementPrincipal=ets_other,
            autresEtablissements=[ets_siege_ferme],
        )
        self.assertEqual(self.api_inpi._get_siege(p3), ets_siege_ferme)

        self.assertIsNone(self.api_inpi._get_siege(None))

    def test_get_inpi_address(self):
        adresse = InpiAdresse(
            numVoiePresent=True,
            numVoie="10",
            indiceRepetitionPresent=True,
            indiceRepetition="BIS",
            typeVoiePresent=True,
            typeVoie="RUE",
            voiePresent=True,
            voie="DE LA PAIX",
            datePriseEffetAdressePresent=True,
            datePriseEffetAdresse=date(2024, 1, 1),
            cedexPresent=True,
            cedex="CEDEX 1",
            complementLocalisationPresent=True,
            complementLocalisation="BATIMENT A",
            codePostalPresent=True,
            codePostal="31000",
            communePresent=True,
            commune="TOULOUSE",
        )
        res = self.api_inpi._get_inpi_address(adresse)
        self.assertEqual(
            res,
            {
                "street": "10 BIS RUE DE LA PAIX",
                "cedex": "CEDEX 1",
                "street2": "BATIMENT A",
                "zip": "31000",
                "city": "TOULOUSE",
                "date_prise_effet": date(2024, 1, 1),
            },
        )

    def test_get_date_creation(self):
        data1 = self._make_inpi_response(
            formality=InpiFormality(
                typePersonne="M",
                content=InpiContent(
                    natureCreation=InpiNatureCreation(dateCreation=date(2020, 5, 1)),
                    personneMorale=InpiPersonneMorale(),
                ),
            )
        )
        self.assertEqual(self.api_inpi._get_date_creation(data1), date(2020, 5, 1))

        data2 = self._make_inpi_response(
            formality=InpiFormality(
                typePersonne="M",
                content=InpiContent(
                    natureCreation=None,
                    personneMorale=InpiPersonneMorale(
                        identite=InpiIdentitePersonneMorale(
                            entreprise=InpiIdentiteEntreprise(
                                dateImmat=date(2019, 3, 15)
                            )
                        )
                    ),
                ),
            )
        )
        self.assertEqual(self.api_inpi._get_date_creation(data2), date(2019, 3, 15))

        data3 = self._make_inpi_response(
            formality=InpiFormality(
                typePersonne="P",
                content=InpiContent(
                    natureCreation=None,
                    personnePhysique=InpiPersonnePhysique(
                        identite=InpiIdentitePersonnePhysique(entreprise=None),
                        etablissementPrincipal=InpiEtablissement(
                            activites=[InpiActivite(dateDebut=date(2018, 1, 10))]
                        ),
                    ),
                ),
            )
        )
        self.assertEqual(self.api_inpi._get_date_creation(data3), date(2018, 1, 10))

        data4 = self._make_inpi_response(
            formality=InpiFormality(
                typePersonne="P",
                content=InpiContent(natureCreation=None, personnePhysique=None),
            )
        )
        self.assertEqual(self.api_inpi._get_date_creation(data4), "")

    # ------------------------------------------------------
    # inpi_prepare_partner_from_data
    # ------------------------------------------------------

    def _build_adresse(self, zip_code="31000", city="TOULOUSE"):
        return InpiAdresse(
            numVoiePresent=True,
            numVoie="1",
            indiceRepetitionPresent=False,
            typeVoiePresent=True,
            typeVoie="RUE",
            voiePresent=True,
            voie="TEST",
            datePriseEffetAdressePresent=False,
            cedexPresent=False,
            complementLocalisationPresent=False,
            codePostalPresent=True,
            codePostal=zip_code,
            communePresent=True,
            commune=city,
        )

    def test_inpi_prepare_partner_personne_morale_and_cessation(self):
        adresse = self._build_adresse()
        siege = InpiEtablissement(
            descriptionEtablissement=InpiDescriptionEtablissement(
                rolePourEntreprise=RolePourEntreprise.SIEGE_ETS_PRIN.value,
                siret="12345678900010",
            ),
            adresse=adresse,
            activites=[],
        )
        pm = InpiPersonneMorale(
            identite=InpiIdentitePersonneMorale(
                entreprise=InpiIdentiteEntreprise(
                    denomination="ACME SAS",
                    siren="123456789",
                    nicSiege="00010",
                    dateImmat=date(2021, 1, 1),
                    effectifSalarie=12,
                    codeApe="6201Z",
                    formeJuridique="5710",
                )
            ),
            etablissementPrincipal=siege,
            autresEtablissements=[],
            detailCessationEntreprise={"dateEffet": "2024-06-01"},
        )
        inpi_resp = self._make_inpi_response(
            siren="123456789",
            formality=InpiFormality(
                typePersonne="M",
                content=InpiContent(
                    natureCreation=InpiNatureCreation(dateCreation=date(2021, 1, 1)),
                    natureCessation="FERMETURE",
                    personneMorale=pm,
                ),
            ),
        )

        vals = self.api_inpi.inpi_prepare_partner_from_data(inpi_resp)
        self.assertEqual(vals["name"], "ACME SAS")
        self.assertEqual(vals["siren"], "123456789")
        self.assertEqual(vals["siret"], "12345678900010")
        self.assertEqual(vals["zip"], "31000")
        self.assertEqual(vals["city"], "TOULOUSE")
        self.assertEqual(vals["ape"], "6201Z")
        self.assertEqual(vals["legal_type"], "5710")
        self.assertEqual(vals["staff"], 12)
        self.assertFalse(vals["active"])

    def test_inpi_prepare_partner_personne_physique(self):
        adresse = self._build_adresse(zip_code="97400", city="SAINT-DENIS")
        pp = InpiPersonnePhysique(
            identite=InpiIdentitePersonnePhysique(
                entreprise=InpiIdentiteEntreprise(nicSiege=None),
                entrepreneur=InpiIdentiteEntrepreneur(
                    descriptionPersonne=InpiPersone(nom="MARTIN", prenoms=["Alice"])
                ),
            ),
            adresseEntreprise=InpiAdresseEntreprise(adresse=adresse),
            etablissementPrincipal=None,
            detailCessationEntreprise={},
        )
        inpi_resp = self._make_inpi_response(
            siren="987654321",
            formality=InpiFormality(
                typePersonne="P",
                content=InpiContent(
                    natureCreation=InpiNatureCreation(dateCreation=date(2022, 2, 2)),
                    natureCessation=None,
                    personnePhysique=pp,
                ),
            ),
        )

        self.assertFalse(
            self.api_inpi.inpi_prepare_partner_from_data(
                inpi_resp, with_natural_person=False
            )
        )

        vals = self.api_inpi.inpi_prepare_partner_from_data(
            inpi_resp, with_natural_person=True
        )
        self.assertEqual(vals["name"], "MARTIN Alice")
        self.assertEqual(vals["country_id"], self.env.ref("base.re").id)
        self.assertIsNone(vals["staff"])
        self.assertTrue(vals["active"])

    # ------------------------------------------------------
    # get_data_by_name / get_data_by_siren
    # ------------------------------------------------------

    @patch(f"{LOGGER_PATH}.InpiResponse")
    def test_get_data_by_name_and_siren(self, mock_inpi_resp):
        mock_inpi_resp.side_effect = lambda **kw: kw
        with patch.object(
            type(self.api_inpi),
            "_get_data",
            side_effect=[
                [{"siren": "111111111"}, {"siren": "222222222"}],
                {"siren": "111111111"},
            ],
        ) as mock_get_data:
            res_name = self.api_inpi.get_data_by_name(
                "LE FILAMENT", rows=10, zipCodes="31000"
            )
            self.assertEqual(len(res_name), 2)
            self.assertIn(
                "companyName=LE+FILAMENT", mock_get_data.call_args_list[0][0][0]
            )
            self.assertIn("pageSize=10", mock_get_data.call_args_list[0][0][0])
            self.assertIn("zipCodes=31000", mock_get_data.call_args_list[0][0][0])

            res_siren = self.api_inpi.get_data_by_siren("111111111")
            self.assertEqual(res_siren, {"siren": "111111111"})
            self.assertEqual(
                mock_get_data.call_args_list[1][0][0], "/companies/111111111"
            )

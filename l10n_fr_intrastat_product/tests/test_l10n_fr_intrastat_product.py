# Copyright 2026 Anthony Dusart
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestL10nFrIntrastatProduct(TransactionCase):
    def test_prepare_xml_data_company_identifier_uses_nic(self):
        """Verify XML partyId/PSIId use VAT + 5-digit NIC (not duplicated SIREN)."""
        fr = self.env.ref("base.fr")
        eur = self.env.ref("base.EUR")
        eur.active = True

        company = self.env["res.company"].create(
            {
                "name": "Test FR Company",
                "country_id": fr.id,
                "currency_id": eur.id,
                "fr_intrastat_accreditation": "A12B",
            }
        )
        company.partner_id.write(
            {
                "country_id": fr.id,
                "vat": "FR86792377731",
                "company_registry": "79237773100023",
            }
        )

        hs_code = self.env["hs.code"].create(
            {
                "local_code": "84715000",
                "description": "Test HS Code",
            }
        )
        decl = (
            self.env["intrastat.product.declaration"]
            .with_company(company)
            .create(
                {
                    "company_id": company.id,
                    "year": "2026",
                    "month": "11",
                    "declaration_type": "dispatches",
                    "reporting_level": "extended",
                    "action": "replace",
                    "revision": 1,
                }
            )
        )
        self.env["intrastat.product.declaration.line"].create(
            {
                "parent_id": decl.id,
                "line_number": 1,
                "hs_code_id": hs_code.id,
                "src_dest_country_code": "DE",
                "product_origin_country_code": "FR",
                "weight": 1,
                "amount_company_currency": 100,
                "vat": "QN999999999999",
                "fr_regime_id": self.env.ref(
                    "l10n_fr_intrastat_product.fr_regime_29"
                ).id,
                "transaction_id": self.env.ref(
                    "intrastat_product.intrastat_transaction_12"
                ).id,
                "transport_id": self.env.ref(
                    "intrastat_product.intrastat_transport_3"
                ).id,
                "region_code": "26",
            }
        )

        data = decl._prepare_xml_data()
        self.assertEqual(data["my_company_identifier"], "FR8679237773100023")

        xml_bytes = decl._generate_xml()
        self.assertIn(b"<partyId>FR8679237773100023</partyId>", xml_bytes)
        self.assertIn(b"<PSIId>FR8679237773100023</PSIId>", xml_bytes)

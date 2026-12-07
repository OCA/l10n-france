# Copyright 2026 Akretion France (https://www.akretion.com/)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install_l10n", "post_install", "-at_install")
class TestL10nFrAccountOca(AccountTestInvoicingCommon):
    @classmethod
    @AccountTestInvoicingCommon.setup_chart_template("fr_oca")
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        chart = cls.env["account.chart.template"].with_company(cls.company)
        cls.fpos_intraeub2b = chart.ref("fiscal_position_template_intraeub2b")
        cls.fpos_domestic = chart.ref("fiscal_position_template_domestic")
        cls.tva_sale_200 = chart.ref("tva_sale_200")
        cls.tva_sale_0_intracom = chart.ref("tva_sale_0_intracom")
        cls.tva_purchase_200 = chart.ref("tva_purchase_200")
        cls.tva_purchase_200_intracom = chart.ref("tva_purchase_200_intracom")
        cls.pcg_7071 = chart.ref("pcg_7071")
        cls.pcg_7072 = chart.ref("pcg_7072")

    def test_company_default_accounts(self):
        self.assertEqual(self.company.income_account_id, self.pcg_7071)
        chart = self.env["account.chart.template"].with_company(self.company)
        self.assertEqual(self.company.expense_account_id, chart.ref("pcg_607"))

    def test_fiscal_position_tax_mapping(self):
        self.assertEqual(
            self.fpos_intraeub2b.map_tax(self.tva_sale_200), self.tva_sale_0_intracom
        )
        self.assertEqual(
            self.fpos_intraeub2b.map_tax(self.tva_purchase_200),
            self.tva_purchase_200_intracom,
        )
        # Destination taxes are restricted to their fiscal position
        self.assertEqual(
            self.fpos_domestic.map_tax(self.tva_sale_200), self.tva_sale_200
        )
        self.assertFalse(self.fpos_domestic.map_tax(self.tva_sale_0_intracom))

    def test_ubl_cii_tax_category_code(self):
        self.assertEqual(self.tva_sale_200.ubl_cii_tax_category_code, "S")
        self.assertEqual(self.tva_sale_0_intracom.ubl_cii_tax_category_code, "K")

    def test_invoice_intraeub2b(self):
        product = self.env["product.product"].create(
            {
                "name": "Test product",
                "taxes_id": [Command.set(self.tva_sale_200.ids)],
            }
        )
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "company_id": self.company.id,
                "partner_id": self.partner_a.id,
                "fiscal_position_id": self.fpos_intraeub2b.id,
                "invoice_line_ids": [
                    Command.create({"product_id": product.id, "price_unit": 100.0})
                ],
            }
        )
        line = invoice.invoice_line_ids
        self.assertEqual(line.tax_ids, self.tva_sale_0_intracom)
        self.assertEqual(line.account_id, self.pcg_7072)
        self.assertEqual(invoice.amount_tax, 0.0)

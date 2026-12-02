# Copyright 2024 Akretion France (https://www.akretion.com/)
# @author: Alexis de Lattre <alexis.delattre@akretion.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import models
from odoo.exceptions import UserError


class ResPartnerBank(models.Model):
    _inherit = "res.partner.bank"

    def _fr_iban_validate(self):
        self.ensure_one()
        if self.account_type != "iban":
            raise UserError(
                self.env._(
                    "Bills of exchange can only use IBAN bank accounts. "
                    "Bank account '%(account_number)s' of partner '%(partner)s' "
                    "is not an IBAN.",
                    account_number=self.account_number,
                    partner=self.partner_id.display_name,
                )
            )
        if not self.sanitized_account_number.startswith("FR"):
            raise UserError(
                self.env._(
                    "Bills of exchange can only use French bank accounts. "
                    "The IBAN '%(account_number)s' of partner '%(partner)s' "
                    "is not a French IBAN.",
                    account_number=self.account_number,
                    partner=self.partner_id.display_name,
                )
            )
        assert len(self.sanitized_account_number) == 27, (
            "French IBANs must have 27 caracters"
        )

    def _fr_iban2rib(self):
        self._fr_iban_validate()
        account_number = self.sanitized_account_number
        return {
            "bank": account_number[4:9],  # code banque
            "branch": account_number[9:14],  # code guichet
            "account": account_number[14:25],  # numéro de compte
            "key": account_number[25:27],  # clé RIB
        }
